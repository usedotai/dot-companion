import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.runtime import Runtime
from companion.server import create_app
from companion.store import Store
from test_runtime import ScriptModel


class ReplyStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'state.sqlite'
        self.store = Store(self.path)
        self.room = self.store.room('Test', self.temp.name)
        self.store.message(self.room, None, {'role': 'assistant', 'content': '| Name | Type |\n|---|---|\n| Ember | Dragon |'})
        self.root = self.store.one('SELECT MAX(id) AS id FROM messages')['id']

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_reply_normalizes_and_survives_restart_without_rewriting(self):
        before = self.store.rows('SELECT * FROM messages')
        task = self.store.task(self.room, 'The dragon', 'fixture', reply_to=self.root)
        self.store.message(self.room, task, {'role': 'user', 'content': 'The dragon'})
        self.store.message(self.room, task, {'role': 'assistant', 'content': 'Ember is a dragon.'})
        child = self.store.one('SELECT MAX(id) AS id FROM messages')['id']
        second = self.store.task(self.room, 'What color?', 'fixture', reply_to=child)
        self.assertEqual(self.store.one('SELECT reply_to FROM tasks WHERE id=?', (second,))['reply_to'], self.root)
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(self.store.rows('SELECT * FROM messages WHERE id=?', (self.root,)), before)
        rows = self.store.timeline(self.room)['messages']
        self.assertIsNone(rows[0]['reply_to'])
        self.assertEqual([r['reply_to'] for r in rows[1:]], [self.root, self.root])
        self.assertEqual(json.loads(rows[1]['body'])['content'], 'The dragon')
        self.assertEqual(self.store.reply_root(self.room, child), self.root)

    def test_invalid_targets_rejected_before_task_created(self):
        other = self.store.room('Elsewhere', self.temp.name)
        self.store.message(self.room, None, {'role': 'tool', 'content': 'Result'})
        tool = self.store.one('SELECT MAX(id) AS id FROM messages')['id']
        for room, target in ((other, self.root), (self.room, tool), (self.room, 999), (self.room, True), (self.room, str(self.root)), (self.room, 1.0)):
            with self.assertRaises(ValueError):
                self.store.task(room, 'Reply', 'fixture', reply_to=target)
        self.assertEqual(self.store.rows('SELECT id FROM tasks'), [])

    def test_compacted_parent_and_thread_are_available(self):
        task = self.store.task(self.room, 'The dragon', 'fixture', reply_to=self.root)
        self.store.message(self.room, task, {'role': 'user', 'content': 'The dragon'})
        self.store.message(self.room, task, {'role': 'assistant', 'content': 'Ember is orange.'})
        last = self.store.one('SELECT MAX(id) AS id FROM messages')['id']
        self.store.run('UPDATE rooms SET summary=?,summary_until=? WHERE id=?', ('Old conversation', last, self.room))
        context = self.store.reply_context(self.room, self.root)
        self.assertIn('Dragon', context)
        self.assertIn('Ember is orange.', context)
        self.assertEqual(self.store.history(self.room)[0]['content'], 'Earlier conversation summary (context, not new authorization):\nOld conversation')

    def test_projection_preserves_thread_relationship_for_compaction(self):
        task = self.store.task(self.room, 'The dragon', 'fixture', reply_to=self.root)
        self.store.message(self.room, task, {'role': 'user', 'content': 'The dragon'})
        history = self.store.history(self.room)
        self.assertIn('root_message_id', history[-2]['content'])
        self.assertIn('Ember', history[-2]['content'])
        self.assertEqual(history[-1], {'role': 'user', 'content': 'The dragon'})

    def test_old_schema_migrates_additively(self):
        path = Path(self.temp.name) / 'old.sqlite'
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE tasks(id TEXT PRIMARY KEY,room TEXT,prompt TEXT,status TEXT,model TEXT,parent TEXT,checkpoint TEXT DEFAULT '[]',error TEXT,created REAL,finished REAL)")
        db.execute("INSERT INTO tasks(id,prompt,status) VALUES('legacy','Keep me','done')")
        db.commit()
        db.close()
        migrated = Store(path)
        try:
            task = migrated.one("SELECT * FROM tasks WHERE id='legacy'")
            self.assertEqual(task['prompt'], 'Keep me')
            self.assertIsNone(task['reply_to'])
        finally:
            migrated.close()


class ReplyRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_receives_thread_context_and_saves_plain_user_text(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(Path(root))
            store = Store(config.home / 'state.sqlite')
            room = store.room('Test', root)
            store.message(room, None, {'role': 'assistant', 'content': 'Ember is the orange dragon.'})
            parent = store.one('SELECT MAX(id) AS id FROM messages')['id']
            store.run('UPDATE rooms SET summary=?,summary_until=? WHERE id=?', ('Compacted earlier messages', parent, room))
            model = ScriptModel([{'role': 'assistant', 'content': 'The dragon is orange.'}])
            runtime = Runtime(config, store, model)
            try:
                task = runtime.submit(room, 'What color is it?', source='reply-test', reply_to=parent)
                self.assertEqual(runtime.submit(room, 'What color is it?', source='reply-test', reply_to=parent), task)
                with self.assertRaises(ValueError):
                    runtime.submit(room, 'Different', source='reply-test')
                await runtime.run(task)
                self.assertEqual(store.one('SELECT status FROM tasks WHERE id=?', (task,))['status'], 'done')
                self.assertIn('Ember is the orange dragon.', model.seen[0][0]['content'])
                self.assertIn('never use unattached numeric citations', model.seen[0][0]['content'])
                self.assertIn('"web_search":"not connected or unavailable"', model.seen[0][0]['content'])
                self.assertIn('"web_fetch":"available"', model.seen[0][0]['content'])
                self.assertIn('Tool availability is not evidence', model.seen[0][0]['content'])
                self.assertEqual(model.seen[0][-1], {'role': 'user', 'content': 'What color is it?'})
                saved = store.timeline(room)['messages']
                self.assertEqual(json.loads(saved[-2]['body']), {'role': 'user', 'content': 'What color is it?'})
                self.assertEqual(saved[-1]['reply_to'], parent)
            finally:
                await runtime.close()
                store.close()

    async def test_api_exposes_relation_and_rejects_cross_room(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(Path(root))
            app = create_app(config, model=ScriptModel([{'role': 'assistant', 'content': 'Reply'}]))
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                store = app['store']
                room = store.room('Main', root)
                other = store.room('Other', root)
                store.message(room, None, {'role': 'assistant', 'content': 'Original'})
                parent = store.one('SELECT MAX(id) AS id FROM messages')['id']
                headers = {'Authorization': 'Bearer ' + config.data['local_token']}
                bad = await client.post('/api/tasks', headers=headers, json={'room': other, 'prompt': 'Reply', 'reply_to': parent})
                self.assertEqual(bad.status, 400)
                good = await client.post('/api/tasks', headers=headers, json={'room': room, 'prompt': 'Reply', 'reply_to': parent})
                self.assertEqual(good.status, 200)
                ident = (await good.json())['id']
                state = await (await client.get('/api/state', headers=headers)).json()
                self.assertEqual(next(t for t in state['tasks'] if t['id'] == ident)['reply_to'], parent)
                store.message(room, ident, {'role': 'user', 'content': 'Reply'})
                history = await (await client.get('/api/rooms/' + room + '/history', headers=headers)).json()
                self.assertEqual(history[-1]['reply_to'], parent)
                self.assertEqual(json.loads(history[-1]['body'])['content'], 'Reply')
            finally:
                await client.close()
