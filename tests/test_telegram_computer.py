import asyncio
import json
import struct
import time
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace
import unittest
import test_runtime as fixtures
from test_runtime import call
from companion.telegram import Telegram


class TelegramComputerTests(unittest.IsolatedAsyncioTestCase):
    wait = fixtures.RuntimeTests.wait
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown

    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.tg = Telegram(self.runtime)
        self.tg.api = AsyncMock(return_value={'message_id': 9})
        self.tg.upload = AsyncMock(return_value={'message_id': 10})
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)', ('telegram:7', '7', self.room, time.time()))

    def message(self, text, callback=False, user=7):
        msg = {'chat': {'id':7, 'type':'private'}, 'from':{'id':user}, 'text':text, 'message_id':9}
        return {'update_id':123, **({'callback_query':{'id':'q','from':{'id':user},'message':msg,'data':text}} if callback else {'message':msg})}

    def png(self, task):
        root = self.config.home / 'artifacts'; root.mkdir(exist_ok=True)
        p = root / (task + '-123456789abc.png')
        p.write_bytes(b'\x89PNG\r\n\x1a\n'+b'\0\0\0\rIHDR'+struct.pack('>II',100,100))
        return p

    async def test_disabled_computer_status_and_honest_context(self):
        tool = next(t for t in self.runtime.available_tools() if t['function']['name']=='computer')
        self.assertEqual(tool['function']['parameters']['properties']['action']['enum'], ['status','capabilities'])
        self.model.replies = [call('computer',{'action':'status'}), {'role':'assistant','content':'Connect your computer with /computer.'}]
        ident = self.runtime.submit(self.room, 'Send a screenshot')
        await self.wait(ident, {'done'})
        self.assertIn('not_connected', self.store.one('SELECT result FROM actions')['result'])
        self.assertIn('Computer connection: not connected', self.model.seen[0][0]['content'])
        self.assertIn('Telegram', self.model.seen[0][0]['content'])
        self.assertFalse(self.store.one("SELECT seq FROM events WHERE kind='approval'"))

    async def test_disabled_tool_cannot_capture(self):
        self.runtime.tools.native_request = AsyncMock()
        self.model.replies = [call('computer',{'action':'screenshot','share':True}), {'role':'assistant','content':'Connect first.'}]
        ident = self.runtime.submit(self.room, 'Send a screenshot'); await self.wait(ident, {'done'})
        self.runtime.tools.native_request.assert_not_awaited()
        self.assertFalse(self.store.one('SELECT id FROM outputs'))

    async def test_remote_connect_requires_explicit_owner_choice_and_ready_os(self):
        self.runtime.tools.computer_status = AsyncMock(return_value={'ready':True})
        await self.tg.handle(self.message('/computer'))
        self.assertFalse(self.config.data['computer_enabled'])
        self.assertIn('Connect computer', str(self.tg.api.call_args))
        await self.tg.handle(self.message('computer:connect', True, user=8))
        self.assertFalse(self.config.data['computer_enabled'])
        self.runtime.tools.computer_status.return_value = {'ready':False}
        with self.assertRaisesRegex(ValueError,'macOS setup'): await self.tg.handle(self.message('computer:connect', True))
        self.assertFalse(self.config.data['computer_enabled'])
        self.runtime.tools.computer_status.return_value = {'ready':True}
        await self.tg.handle(self.message('computer:connect', True))
        self.assertTrue(self.config.data['computer_enabled'])

    async def test_shared_screenshot_needs_approval_and_delivers_photo_once(self):
        self.config.data['computer_enabled'] = True
        # Exercise the mocked macOS contract on every CI host. Identity validation
        # and approval checks stay real; only native capability availability is simulated.
        self.enterContext(patch.object(self.runtime.computer_grants, 'enabled', return_value=True))
        async def capture(request):
            p = self.png(request['task_id'])
            return {'artifact':'/artifacts/'+p.name}
        self.runtime.tools.computer_observations.execute = AsyncMock(side_effect=lambda request,*a: capture(request))
        # AsyncMock side_effect must await the native-style function itself.
        async def execute(request,*args): return await capture(request)
        self.runtime.tools.computer_observations.execute.side_effect = execute
        self.runtime.tools.native_request = AsyncMock(return_value={'bundle_id':'com.google.Chrome','pid':123,'launch_time':1})
        self.model.replies = [call('computer', {'action':'screenshot','share':True,'parameters':{'expected_pid':123}}), {'role':'assistant','content':'Here is the screenshot.'}]
        ident=self.runtime.submit(self.room,'Send a screenshot');await self.wait(ident,{'waiting'})
        self.runtime.tools.computer_observations.execute.assert_not_awaited()
        await self.tg.outbox()
        payload=self.tg.api.call_args.args[1]
        self.assertIn('send the screenshot to this Telegram chat',payload['text'])
        callback=payload['reply_markup']['inline_keyboard'][0][0]['callback_data']
        await self.tg.handle(self.message(callback,True));await self.wait(ident,{'done'})
        await self.tg.outbox();await self.tg.outbox()
        self.tg.upload.assert_awaited_once()
        self.assertEqual(self.tg.upload.call_args.kwargs,{'photo':True,'artifact_photo':True})
        self.assertTrue(self.store.one('SELECT id FROM outputs'))

    async def test_routine_observation_not_exported(self):
        ident=self.store.task(self.room,'observe','test')
        p=self.png(ident)
        self.store.event(self.room,ident,'tool.result',{'name':'computer','result':{'artifact':'/artifacts/'+p.name}})
        await self.tg.outbox();self.tg.upload.assert_not_awaited()

    async def test_shared_capture_without_target_is_rejected_before_approval(self):
        self.config.data['computer_enabled'] = True
        self.runtime.tools.native_request = AsyncMock()
        self.model.replies = [call('computer', {'action':'screenshot','share':True}), {'role':'assistant','content':'I need to select the app.'}]
        ident = self.runtime.submit(self.room, 'Send the app window')
        await self.wait(ident, {'done'})
        self.runtime.tools.native_request.assert_not_awaited()
        self.assertFalse(self.store.one("SELECT seq FROM events WHERE kind='approval'"))
        self.assertFalse(self.store.one('SELECT id FROM outputs'))

    async def test_one_time_targeted_capture_pins_app_without_granting_input(self):
        self.config.data['computer_enabled'] = True
        # Exercise the mocked macOS contract on every CI host. Identity validation
        # and approval checks stay real; only native capability availability is simulated.
        self.enterContext(patch.object(self.runtime.computer_grants, 'enabled', return_value=True))
        ident = self.store.task(self.room, 'capture Chrome', 'test')
        room = self.store.one('SELECT * FROM rooms WHERE id=?', (self.room,))
        identity = {'bundle_id':'com.google.Chrome', 'pid':123, 'launch_time':1}
        self.runtime.tools.native_request = AsyncMock(return_value=identity)
        self.runtime.tools.computer_observations.execute = AsyncMock(return_value={'capture_scope':'app'})
        args = {'action':'screenshot', 'parameters':{'expected_pid':123}}
        await asyncio.wait_for(self.runtime.tools.execute('computer', args, {'id':ident}, room), 1)
        scope = self.runtime.tools.computer_observations.execute.call_args.args[0]['app_scope']
        self.assertEqual({key:scope[key] for key in identity}, identity)
        self.assertIsNone(self.runtime.computer_grants.grant_for(ident, args))
        self.runtime.tools.native_request.return_value = None
        with self.assertRaisesRegex(ValueError, 'could not be verified'):
            await self.runtime.tools.execute('computer', args, {'id':ident}, room)

    async def test_native_scope_stays_unavailable_on_unsupported_platform(self):
        self.config.data['computer_enabled'] = True
        self.runtime.tools.native_request = AsyncMock()
        with patch('companion.computer_scope.sys', SimpleNamespace(platform='linux')):
            self.assertFalse(self.runtime.computer_grants.enabled())
            identity = await self.runtime.computer_grants.identity({'action':'screenshot','parameters':{'expected_pid':123}})
        self.assertIsNone(identity)
        self.runtime.tools.native_request.assert_not_awaited()

    async def test_capture_path_is_bound_to_task_and_not_symlink(self):
        ident=self.store.task(self.room,'capture','test');room=self.store.one('SELECT * FROM rooms WHERE id=?',(self.room,));task={'id':ident}
        p=self.png(ident)
        for path in ['/artifacts/../config.json','/artifacts/'+('a'*32)+'.png']:
            with self.assertRaises(ValueError):self.runtime.tools.screenshot_output({'artifact':path},task,room)
        p.unlink();p.symlink_to(self.config.home/'config.json')
        with self.assertRaises(ValueError):self.runtime.tools.screenshot_output({'artifact':'/artifacts/'+p.name},task,room)

    async def test_scope_callback_uses_shared_approval_authority(self):
        ident=self.store.task(self.room,'test','test');action=self.store.action(ident,'c','computer',{'action':'open_app','parameters':{'bundle_id':'com.apple.calculator'}},True)
        self.runtime.computer_grants.approve=AsyncMock()
        self.tg.put('approval:r',{'id':action['id'],'fingerprint':action['fingerprint'],'task_scope':True})
        await self.tg.handle(self.message('decision:r:task',True))
        self.runtime.computer_grants.approve.assert_awaited_once_with(action['id'],True,action['fingerprint'],'task_app')
        self.tg.put('approval:r',{'id':action['id'],'fingerprint':action['fingerprint'],'task_scope':False})
        with self.assertRaisesRegex(ValueError,'not offered'):await self.tg.handle(self.message('decision:r:task',True))

    async def test_attachment_cannot_cross_tasks(self):
        one=self.store.task(self.room,'first','test');two=self.store.task(self.room,'second','test');p=self.png(one)
        output=self.runtime.tools.screenshot_output({'artifact':'/artifacts/'+p.name},{'id':one},{'id':self.room})
        await self.tg.deliver('7',{'kind':'tool.result','room':self.room,'task':two},{'name':'computer','result':{'output':output}})
        self.tg.upload.assert_not_awaited()

    async def test_uncertain_screenshot_delivery_not_replayed(self):
        ident=self.store.task(self.room,'capture','test');p=self.png(ident)
        output=self.runtime.tools.screenshot_output({'artifact':'/artifacts/'+p.name},{'id':ident},{'id':self.room})
        self.store.event(self.room,ident,'tool.result',{'name':'computer','result':{'output':output}})
        self.tg.upload.side_effect=asyncio.TimeoutError()
        await self.tg.outbox();await self.tg.outbox()
        self.tg.upload.assert_awaited_once()
        self.assertEqual(self.store.one('SELECT status FROM deliveries')['status'],'unknown')
