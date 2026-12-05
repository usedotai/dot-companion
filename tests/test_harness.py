import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from companion.harness import HarnessManager, HarnessError

CODEX_FIXTURE = r'''
import sys,json,time
thread='thread_fixture'
def send(x): print(json.dumps(x),flush=True)
for line in sys.stdin:
 r=json.loads(line);method=r.get('method');i=r.get('id')
 if method=='initialize':send({'id':i,'result':{}})
 elif method in ['thread/start','thread/resume']:
  send({'id':i,'result':{'thread':{'id':thread},'approvalPolicy':'untrusted','sandbox':{'type':'readOnly'}}})
 elif method=='turn/start':
  prompt=r['params']['input'][0]['text']
  if prompt=='broken': print('not-json',flush=True);continue
  send({'id':i,'result':{'turn':{'id':'turn_fixture'}}})
  if prompt=='wait': continue
  send({'method':'item/started','params':{'threadId':thread,'item':{'id':'edit','type':'fileChange','changes':[{'path':'hello.py','diff':'+hello'}]}}})
  send({'id':'approval','method':'item/fileChange/requestApproval','params':{'threadId':thread,'itemId':'edit','turnId':'turn_fixture'}})
 elif i=='approval':
  decision=r['result']['decision']
  send({'method':'item/agentMessage/delta','params':{'threadId':thread,'delta':'Done'}})
  send({'method':'item/completed','params':{'threadId':thread,'item':{'id':'message','type':'agentMessage','text':decision}}})
  send({'method':'turn/completed','params':{'threadId':thread,'turn':{'id':'turn_fixture','status':'completed'}}})
 elif method=='turn/steer':
  send({'id':i,'result':{'turnId':'turn_fixture'}})
 elif method=='turn/interrupt':break
'''
CLAUDE_FIXTURE = r'''
import sys,json
args=sys.argv
sid=args[args.index('--session-id')+1] if '--session-id' in args else args[args.index('--resume')+1]
def send(x):print(json.dumps(x),flush=True)
for line in sys.stdin:
 r=json.loads(line)
 if r.get('type')=='control_request':
  send({'type':'control_response','response':{'subtype':'success','request_id':r['request_id'],'response':{'hook_on_failure_supported':True,'hooks_applied':True}}})
 elif r.get('type')=='user':
  send({'type':'system','subtype':'init','session_id':sid})
  send({'type':'control_request','request_id':'approval','request':{'subtype':'hook_callback','callback_id':'dot_permission','tool_use_id':'edit','input':{'tool_name':'Write','tool_input':{'file_path':'hello.py','content':'hello'}}}})
 elif r.get('type')=='control_response':
  decision=r['response']['response']['hookSpecificOutput']['permissionDecision']
  send({'type':'stream_event','event':{'delta':{'type':'text_delta','text':'Hello'}}})
  send({'type':'result','subtype':'success','result':decision,'is_error':False})
'''


class HarnessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        commands = {}
        for name, code in [('codex', CODEX_FIXTURE), ('claude', CLAUDE_FIXTURE)]:
            script = self.root / (name + '.py')
            script.write_text(code)
            commands[name] = [sys.executable, str(script)]
        self.manager = HarnessManager(self.root / 'state', commands)
        self.addAsyncCleanup(self.manager.close)

    async def test_codex_approval_stream_and_resume(self):
        events, approvals = [], []
        async def emit(value): events.append(value)
        async def approve(value): approvals.append(value); return True
        result = await self.manager.run('codex','task','Build',self.root,emit=emit,approve=approve,owner='room')
        self.assertEqual(result['text'], 'accept')
        self.assertEqual(approvals[0]['changes'][0]['path'], 'hello.py')
        self.assertTrue(any(x.get('type') == 'text' for x in events))
        resumed = await self.manager.run('codex','task2','Continue',self.root,session_id=result['session_id'],owner='room')
        self.assertEqual(resumed['text'], 'decline')
        with self.assertRaisesRegex(HarnessError, 'belong'):
            await self.manager.run('codex','task3','Continue',self.root,session_id=result['session_id'],owner='different')

    async def test_claude_hooks_default_deny_and_allow(self):
        denied = await self.manager.run('claude','task','Build',self.root)
        self.assertEqual(denied['text'], 'deny')
        async def approve(value): return value['tool'] == 'Write'
        allowed = await self.manager.run('claude','task2','Build',self.root,approve=approve,session_id=denied['session_id'])
        self.assertEqual(allowed['text'], 'allow')

    async def test_claude_requires_fail_closed_capability(self):
        script = self.root / 'claude.py'
        script.write_text(CLAUDE_FIXTURE.replace("'hook_on_failure_supported':True", "'hook_on_failure_supported':False"))
        with self.assertRaisesRegex(HarnessError, 'cannot enforce'):
            await self.manager.run('claude','task','Build',self.root)
        self.assertEqual(self.manager.list()[0]['status'], 'interrupted')

    async def test_cancel_reaps_and_records(self):
        task = asyncio.create_task(self.manager.run('codex','task','wait',self.root))
        for _ in range(100):
            if self.manager.active.get('task', {}).get('turn_id'): break
            await asyncio.sleep(.01)
        process = self.manager.active['task']['process']
        self.assertTrue(await self.manager.cancel('task'))
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertIsNotNone(process.returncode)
        self.assertEqual(self.manager.list()[0]['status'], 'cancelled')

    async def test_steer_uses_expected_turn(self):
        task = asyncio.create_task(self.manager.run('codex','task','wait',self.root))
        for _ in range(100):
            if self.manager.active.get('task', {}).get('turn_id'): break
            await asyncio.sleep(.01)
        result = await self.manager.steer('task', 'Make it blue')
        self.assertEqual(result['turnId'], 'turn_fixture')
        await self.manager.cancel('task')
        await asyncio.gather(task, return_exceptions=True)

    async def test_malformed_stream_no_replay(self):
        with self.assertRaisesRegex(HarnessError, 'invalid protocol'):
            await self.manager.run('codex','task','broken',self.root)
        self.assertEqual(len(self.manager.list()),1)
        self.assertEqual(self.manager.list()[0]['status'], 'interrupted')
        self.assertFalse(self.manager.active)

    async def test_restart_marks_running_uncertain(self):
        self.manager.sessions['session']={'id':'session','status':'running'}
        self.manager._save()
        restored=HarnessManager(self.manager.home)
        self.assertEqual(restored.list()[0]['status'],'interrupted')

    async def test_timeout_and_unknown_session(self):
        with self.assertRaises(HarnessError):
            await self.manager.run('codex','task','Build',self.root,session_id='missing')
        with self.assertRaises(TimeoutError):
            await self.manager.run('codex','task','wait',self.root,timeout=1)
        self.assertFalse(self.manager.active)
