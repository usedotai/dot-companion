import asyncio
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from companion.processes import Processes
from companion.store import Store
from companion import file_guard, file_edits
import test_runtime as fixtures
from test_runtime import call


class EditTests(unittest.TestCase):
    def test_patch_undo_and_failed_write_preserve_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp)/'state.sqlite')
            path = Path(temp)/'example.txt'; path.write_text('first hello')
            file_guard.read(store,'task',path)
            file_edits.patch(store,'task',path,'hello','world')
            self.assertEqual(path.read_text(),'first world')
            path.write_text('human change')
            with self.assertRaises(ValueError): file_edits.write(store,'task',path,'bad')
            with self.assertRaises(ValueError): file_edits.undo(store,'task',path)
            with self.assertRaises(ValueError): file_edits.undo(store,'other',path)
            self.assertEqual(path.read_text(),'human change')
            file_guard.read(store,'task',path)
            file_edits.undo(store,'task',path)
            self.assertEqual(path.read_text(),'first hello')
            with self.assertRaises(ValueError): file_edits.undo(store,'task',path)
            with self.assertRaises(ValueError): file_edits.patch(store,'task',path,'missing','x')
            store.close()


class ProcessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.manager=Processes(); self.temp=tempfile.TemporaryDirectory()
    async def asyncTearDown(self):
        await self.manager.close(); self.temp.cleanup()
    async def start(self,code,**kw):
        result=await self.manager.start('room','task',[sys.executable,'-u','-c',code],self.temp.name,**kw)
        return result['id']
    async def test_paging_and_scope(self):
        ident=await self.start("print('x'*40000)")
        await asyncio.wait_for(self.manager.sessions[ident]['reader'],5)
        with self.assertRaises(ValueError): await self.manager.action('other',{'action':'read','id':ident})
        page=await self.manager.action('room',{'action':'read','id':ident})
        self.assertEqual(len(page['text']),16000); self.assertTrue(page['has_more'])
        tail=await self.manager.action('room',{'action':'read','id':ident,'offset':32000})
        self.assertFalse(tail['has_more']);self.assertEqual(tail['exit_code'],0)
    async def test_stdin_cancel_timeout(self):
        ident=await self.start("print(input().upper()); import time; time.sleep(20)")
        await self.manager.action('room',{'action':'write','id':ident,'text':'hello\n'})
        for _ in range(50):
            if b'HELLO' in self.manager.sessions[ident]['buffer']: break
            await asyncio.sleep(.02)
        self.assertIn(b'HELLO',self.manager.sessions[ident]['buffer'])
        await self.manager.cancel_task('task')
        self.assertIsNotNone(self.manager.sessions[ident]['process'].returncode)
        other=await self.start('import time; time.sleep(30)',lifetime=1)
        await asyncio.wait_for(self.manager.sessions[other]['timer'],5)
        self.assertIsNotNone(self.manager.sessions[other]['process'].returncode)
    async def test_bounded_output(self):
        ident=await self.start("print('x'*1200000)")
        await asyncio.wait_for(self.manager.sessions[ident]['reader'],5)
        entry=self.manager.sessions[ident]
        self.assertLessEqual(len(entry['buffer']),1048576)
        page=await self.manager.action('room',{'action':'read','id':ident,'offset':0})
        self.assertTrue(page['older_output_dropped'])

    async def test_concurrent_starts_respect_global_limit(self):
        results = await asyncio.gather(*(self.start('import time; time.sleep(20)') for _ in range(7)), return_exceptions=True)
        self.assertEqual(sum(isinstance(item, str) for item in results), 4)
        self.assertEqual(sum(isinstance(item, ValueError) for item in results), 3)
        self.assertEqual(len(self.manager.sessions), 4)

    async def test_cancel_during_spawn_does_not_orphan_process(self):
        created, release = asyncio.Event(), asyncio.Event()
        original = asyncio.create_subprocess_exec
        async def delayed(*args, **kwargs):
            process = await original(*args, **kwargs)
            created.set()
            await release.wait()
            return process
        with patch('companion.processes.asyncio.create_subprocess_exec', delayed):
            start = asyncio.create_task(self.start('import time; time.sleep(20)'))
            await asyncio.wait_for(created.wait(), 5)
            start.cancel()
            release.set()
            with self.assertRaises(asyncio.CancelledError): await start
        self.assertEqual(len(self.manager.sessions), 1)
        self.assertIsNotNone(next(iter(self.manager.sessions.values()))['process'].returncode)


class ProcessIntegrationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.RuntimeTests.asyncSetUp
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown
    wait = fixtures.RuntimeTests.wait

    async def test_start_requires_approval_and_runtime_cancel_stops_task_process(self):
        entered = asyncio.Event()
        async def remain_active(messages):
            entered.set()
            await asyncio.sleep(30)
        self.model.replies = [call('process', {'action': 'start', 'command': 'sleep 30'}), remain_active]
        task = self.runtime.submit(self.room, 'Run a background test')
        await self.wait(task, {'waiting'})
        self.assertFalse(self.runtime.tools.processes.sessions)
        action = self.store.one('SELECT * FROM actions WHERE task=?', (task,))
        self.store.approve(action['id'], True, action['fingerprint'])
        await asyncio.wait_for(entered.wait(), 5)
        entry = next(iter(self.runtime.tools.processes.sessions.values()))
        self.assertIsNone(entry['process'].returncode)
        self.runtime.cancel(task)
        for _ in range(100):
            if entry['process'].returncode is not None: break
            await asyncio.sleep(.02)
        self.assertIsNotNone(entry['process'].returncode)
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?', (task,))['status'], 'cancelled')

    async def test_denial_never_starts_and_read_is_scoped(self):
        self.model.replies = [call('process', {'action': 'start', 'command': 'echo should-not-run'}), {'role': 'assistant', 'content': 'Declined.'}]
        task = self.runtime.submit(self.room, 'Propose a command')
        await self.wait(task, {'waiting'})
        action = self.store.one('SELECT * FROM actions WHERE task=?', (task,))
        self.store.approve(action['id'], False, action['fingerprint'])
        await self.wait(task, {'done'})
        self.assertFalse(self.runtime.tools.processes.sessions)
        session = await self.runtime.tools.processes.start(self.room, task, [sys.executable, '-c', 'print(7)'], self.workspace)
        other = self.store.room('Other', self.workspace)
        t = self.store.task(other, 'Read session', 'fixture')
        result = await self.runtime.call(self.store.one('SELECT * FROM tasks WHERE id=?', (t,)), self.store.one('SELECT * FROM rooms WHERE id=?', (other,)), call('process', {'action': 'read', 'id': session['id']}, 'foreign')['tool_calls'][0])
        self.assertIn('not available in this conversation', result['error'])
        self.assertFalse(self.store.rows("SELECT * FROM actions WHERE task=? AND status='pending'", (t,)))
