import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from companion.native_session import NativeSession


class NativeSessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.helper=self.root/'helper'
        self.helper.write_text('''#!/usr/bin/env python3
import os,sys,json,time
for line in sys.stdin:
 r=json.loads(line)
 if r['action']=='apps': time.sleep(20)
 elif r['action']=='scope': print('invalid',flush=True)
 else: print(json.dumps({'pid':os.getpid(),'action':r['action']}),flush=True)
''')
        self.helper.chmod(0o700)
        self.patch=patch('companion.native_session.build_macos_helper',return_value=self.helper);self.patch.start()
        self.session=NativeSession()
    async def asyncTearDown(self):
        await self.session.close();self.patch.stop();self.temp.cleanup()
    def req(self,action):return {'action':action,'parameters':{},'artifact_dir':str(self.root/'artifacts')}
    async def test_reuses_service_and_serializes_frames(self):
        results=await asyncio.gather(*(self.session.execute(self.req('capabilities')) for _ in range(4)))
        self.assertEqual(len({r['pid'] for r in results}),1)
        self.assertEqual([r['action'] for r in results],['capabilities']*4)
    async def test_bad_reply_terminates_without_replay(self):
        first=await self.session.execute(self.req('capabilities'));process=self.session.process
        with self.assertRaises(json.JSONDecodeError):await self.session.execute(self.req('scope'))
        self.assertIsNotNone(process.returncode);self.assertIsNone(self.session.process)
        second=await self.session.execute(self.req('status'))
        self.assertNotEqual(first['pid'],second['pid'])
    async def test_cancellation_reaps_process_and_does_not_consume_late_reply(self):
        await self.session.execute(self.req('capabilities'));process=self.session.process
        action=asyncio.create_task(self.session.execute(self.req('apps')))
        await asyncio.sleep(.05);action.cancel()
        with self.assertRaises(asyncio.CancelledError):await action
        self.assertIsNotNone(process.returncode)
        self.assertEqual((await self.session.execute(self.req('status')))['action'],'status')
    async def test_rejects_oversized_and_invalid_screenshot_before_spawn(self):
        for req in [self.req('shell'),{**self.req('screenshot'),'task_id':'../private'},{**self.req('type'),'parameters':{'text':'x'*1000001}}]:
            with self.assertRaises(ValueError):await self.session.execute(req)
        self.assertIsNone(self.session.process)
