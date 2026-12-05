import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path
from companion.config import Config
from companion.store import Store
from companion.runtime import Runtime
from companion.telegram import Telegram


def call(name, args, ident='c1'):
    return {'role': 'assistant', 'content': None, 'tool_calls': [{'id': ident, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}]}


class ScriptModel:
    def __init__(self, replies): self.replies = list(replies); self.seen = []
    async def complete(self, messages, model, tools=None, emit=None):
        self.seen.append(messages.copy())
        result = self.replies.pop(0)
        if callable(result): result = await result(messages)
        if isinstance(result, Exception): raise result
        return result
    async def models(self): return {'data': [{'id': 'test-model'}]}


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.temp.name) / 'state')
        self.store = Store(self.config.home / 'state.sqlite')
        self.workspace = Path(self.temp.name) / 'project'; self.workspace.mkdir()
        self.room = self.store.room('Test', self.workspace)
        self.model = ScriptModel([])
        self.runtime = Runtime(self.config, self.store, self.model)
        self.runtime.start()

    async def asyncTearDown(self):
        await self.runtime.close(); self.store.close(); self.temp.cleanup()

    async def wait(self, ident, statuses={'done', 'failed', 'waiting', 'paused', 'cancelled'}):
        for _ in range(300):
            t = self.store.one('SELECT * FROM tasks WHERE id=?', (ident,))
            if t['status'] in statuses: return t
            await asyncio.sleep(.02)
        self.fail('Task did not reach expected state')

    async def test_queue_and_history(self):
        self.model.replies = [{'role': 'assistant', 'content': 'One'}, {'role': 'assistant', 'content': 'Two'}]
        a = self.runtime.submit(self.room, 'first'); b = self.runtime.submit(self.room, 'second')
        self.assertEqual((await self.wait(b, {'done', 'failed'}))['status'], 'done')
        self.assertEqual([x['content'] for x in self.store.history(self.room)], ['first', 'One', 'second', 'Two'])

    async def test_delivery_idempotency(self):
        a = self.runtime.submit(self.room, 'first', source='same')
        b = self.runtime.submit(self.room, 'first', source='same')
        self.assertEqual(a, b)

    async def test_approval_then_file_write(self):
        self.model.replies = [call('write_file', {'path': 'hello.txt', 'content': 'hello'}), {'role': 'assistant', 'content': 'Saved'}]
        t = self.runtime.submit(self.room, 'write')
        await self.wait(t, {'waiting'})
        self.assertFalse((self.workspace / 'hello.txt').exists())
        a = self.store.one('SELECT * FROM actions WHERE task=?', (t,))
        with self.assertRaises(ValueError): self.store.approve(a['id'], True, 'wrong')
        self.store.approve(a['id'], True, a['fingerprint'])
        self.assertEqual((await self.wait(t, {'done', 'failed'}))['status'], 'done')
        self.assertEqual((self.workspace / 'hello.txt').read_text(), 'hello')
        with self.assertRaises(ValueError): self.store.approve(a['id'], True, a['fingerprint'])

    async def test_denial_has_no_effect(self):
        self.model.replies = [call('write_file', {'path': 'x', 'content': 'no'}), {'role': 'assistant', 'content': 'Declined'}]
        t = self.runtime.submit(self.room, 'write'); await self.wait(t, {'waiting'})
        a = self.store.one('SELECT * FROM actions WHERE task=?', (t,)); self.store.approve(a['id'], False, a['fingerprint'])
        await self.wait(t, {'done'}); self.assertFalse((self.workspace / 'x').exists())
        tool = next(m for m in self.model.seen[-1] if m.get('role') == 'tool')
        result = json.loads(tool['content'])
        self.assertEqual(result['status'], 'declined')
        self.assertNotIn('expired', result['error'])

    async def test_expired_approval(self):
        t = self.store.task(self.room, 'test', 'test'); self.store.set_status(t, 'waiting')
        a = self.store.action(t, 'x', 'write_file', {}, True)
        self.store.run('UPDATE actions SET expires=0 WHERE id=?', (a['id'],))
        with self.assertRaises(ValueError): self.store.approve(a['id'], True, a['fingerprint'])

    async def test_question_response(self):
        self.model.replies = [call('ask_user', {'question': 'Which color?', 'options': ['Red', 'Blue']}), {'role': 'assistant', 'content': 'Red it is'}]
        t = self.runtime.submit(self.room, 'design'); await self.wait(t, {'waiting'})
        a = self.store.one('SELECT * FROM actions WHERE task=?', (t,)); self.runtime.answer(a['id'], 'Red', a['fingerprint'])
        await self.wait(t, {'done'})
        self.assertIn('Red', self.model.seen[-1][-1]['content'])

    async def test_cancel_pending_approval(self):
        self.model.replies = [call('write_file', {'path': 'x', 'content': 'no'})]
        t = self.runtime.submit(self.room, 'write'); await self.wait(t, {'waiting'}); self.runtime.cancel(t)
        a = self.store.one('SELECT * FROM actions WHERE task=?', (t,))
        with self.assertRaises(ValueError): self.store.approve(a['id'], True, a['fingerprint'])
        self.assertFalse((self.workspace / 'x').exists())

    async def test_steer_before_final(self):
        gate = asyncio.Event()
        async def slow(messages):
            await gate.wait(); return {'role': 'assistant', 'content': 'First answer'}
        self.model.replies = [slow, {'role': 'assistant', 'content': 'Changed direction'}]
        t = self.runtime.submit(self.room, 'start'); await self.wait(t, {'running'})
        self.runtime.steer(t, 'Use blue'); gate.set(); await self.wait(t, {'done'})
        self.assertEqual(self.model.seen[-1][-1]['content'], 'Use blue')

    async def test_restart_unknown_action_not_replayed(self):
        t = self.store.task(self.room, 'write', 'test'); self.store.set_status(t, 'running')
        a = self.store.action(t, 'x', 'run_command', {'command': 'echo test'}, False)
        self.store.run("UPDATE actions SET status='executing' WHERE id=?", (a['id'],))
        self.store.recover()
        with self.assertRaises(ValueError): self.runtime.resume(t)

    async def test_resume_completed_effect_not_repeated(self):
        messages = [{'role': 'user', 'content': 'write'}, call('write_file', {'path': 'x', 'content': 'once'})]
        t = self.store.task(self.room, 'write', 'test'); self.store.checkpoint(t, messages)
        a = self.store.action(t, 'c1', 'write_file', {'path': 'x', 'content': 'once'}, False)
        self.store.run("UPDATE actions SET status='done',result=? WHERE id=?", ('{"written":"x"}', a['id']))
        self.store.set_status(t, 'paused'); self.model.replies = [{'role': 'assistant', 'content': 'Done'}]
        self.runtime.resume(t); await self.wait(t, {'done'})
        self.assertFalse((self.workspace / 'x').exists())

    async def test_compaction_preserves_raw_history(self):
        for i in range(5):
            self.store.message(self.room, None, {'role': 'user', 'content': f'User {i}'})
            self.store.message(self.room, None, {'role': 'assistant', 'content': f'Answer {i}'})
        self.model.replies = [{'role': 'assistant', 'content': 'Earlier decisions and remaining work.'}]
        result = await self.runtime.compact(self.room)
        self.assertTrue(result['compacted']); self.assertEqual(len(self.store.rows('SELECT * FROM messages')), 10)
        self.assertEqual(len(self.store.history(self.room)), 5)
        self.assertEqual(self.store.history(self.room)[-1]['content'], 'Answer 4')

    async def test_compaction_failure_keeps_context(self):
        for i in range(5): self.store.message(self.room, None, {'role': 'user', 'content': str(i)})
        self.model.replies = [ValueError('offline')]
        with self.assertRaises(ValueError): await self.runtime.compact(self.room)
        self.assertEqual(self.store.one('SELECT summary_until FROM rooms')['summary_until'], 0)

    async def test_memory_revision(self):
        self.store.remember('user', 'color', 'red', 'user', 0)
        with self.assertRaises(ValueError): self.store.remember('user', 'color', 'blue', 'user', 0)
        self.store.remember('user', 'color', 'blue', 'user', 1)
        self.assertEqual(self.store.one('SELECT revision FROM memories')['revision'], 2)

    async def test_path_escape_and_symlink(self):
        room = self.store.one('SELECT * FROM rooms WHERE id=?', (self.room,))
        for value in ['../secret', '.env', '.git/config']:
            with self.assertRaises(ValueError): self.runtime.tools.path(room, value)
        (self.workspace / 'outside').symlink_to(self.config.home, target_is_directory=True)
        with self.assertRaises(ValueError): self.runtime.tools.path(room, 'outside/config.json')

    async def test_changed_action_fingerprint(self):
        t = self.store.task(self.room, 'x', 'test')
        self.store.action(t, '1', 'run_command', {'command': 'a'}, True)
        with self.assertRaises(ValueError): self.store.action(t, '1', 'run_command', {'command': 'b'}, True)

    async def test_telegram_pairing_and_allowlist(self):
        tg = Telegram(self.runtime); sent=[]
        async def api(method, data): sent.append((method, data)); return {}
        tg.api = api
        code = tg.pairing()['command']
        def update(text, user=7): return {'update_id': 1, 'message': {'chat': {'id': 7, 'type': 'private'}, 'from': {'id': user}, 'text': text}}
        await tg.handle(update('/start wrong')); self.assertFalse(self.store.rows('SELECT * FROM channels'))
        await tg.handle(update(code)); self.assertEqual(len(self.store.rows('SELECT * FROM channels')), 1)
        await tg.handle(update('Do something', user=8)); self.assertFalse(self.store.rows('SELECT * FROM tasks'))
        await tg.handle(update('/project My project')); self.assertTrue(self.store.one("SELECT id FROM rooms WHERE title='My project'"))
        with self.assertRaises(ValueError): await tg.handle(update('/project ../outside'))

    async def test_memory_natural_query_and_scope(self):
        self.store.remember('user', 'project_plan_preference', 'short checklists', 'user')
        self.store.remember('other-room', 'project_plan', 'private preference', 'user')
        result = self.store.search_memory(self.room, 'project plans format preference')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['value'], 'short checklists')
        self.store.run('DELETE FROM memories WHERE scope=?', ('user',))
        self.assertEqual(self.store.search_memory(self.room, 'project plans'), [])

    async def test_gmail_state_guard(self):
        self.config.data['google_client_id'] = 'fixture'
        url = self.runtime.gmail.start('http://127.0.0.1:8734/oauth/gmail')
        self.assertIn('code_challenge_method=S256', url)
        with self.assertRaises(ValueError): await self.runtime.gmail.callback('unknown', 'code')


if __name__ == '__main__': unittest.main()
