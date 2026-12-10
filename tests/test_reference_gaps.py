import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from companion.store import Store
from companion import recall, file_guard
from companion.state_audit import inspect


class RecallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'state.sqlite'
        self.store = Store(self.path)
        self.room = self.store.room('Test', self.temp.name)
        self.other = self.store.room('Other', self.temp.name)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def message(self, room, task, body):
        self.store.message(room, task, body)
        return self.store.one('SELECT MAX(id) AS id FROM messages')['id']

    def test_scope_and_compacted_original(self):
        ident = self.message(self.room, 'old', {'role': 'user', 'content': 'The orchid project is due Friday'})
        self.message(self.other, 'old', {'role': 'user', 'content': 'orchid private other room'})
        self.message(self.room, 'now', {'role': 'user', 'content': 'orchid current query'})
        self.message(self.room, 'old', {'role': 'tool', 'content': 'orchid tool output'})
        self.message(self.room, 'old', {'role': 'assistant', 'content': 'orchid', 'tool_calls': [{'id': 'x'}]})
        hidden = self.message(self.room, 'old', {'role': 'assistant', 'content': 'orchid hidden'})
        self.store.run('INSERT INTO kv VALUES(?,?)', ('activity-message:' + str(hidden), '1'))
        self.store.run('UPDATE rooms SET summary=?,summary_until=? WHERE id=?', ('A shortened summary', hidden, self.room))
        found = recall.search(self.store, self.room, 'now', 'orchid')
        self.assertEqual([x['message_id'] for x in found['matches']], [ident])
        self.assertEqual(recall.read(self.store, self.room, 'now', ident)['text'], 'The orchid project is due Friday')
        with self.assertRaises(ValueError): recall.read(self.store, self.other, 'now', ident)
        with self.assertRaises(ValueError): recall.read(self.store, self.room, 'now', hidden)

    def test_nearby_reply_is_bounded_and_scoped(self):
        question = self.message(self.room, 'old', {'role':'user','content':'What title?'})
        answer = self.message(self.room, 'old', {'role':'assistant','content':'Garden of Peace'})
        self.message(self.other, 'old', {'role':'assistant','content':'other private answer'})
        self.message(self.room, 'now', {'role':'user','content':'current request'})
        result = recall.read(self.store, self.room, 'now', question)
        self.assertEqual([x['message_id'] for x in result['nearby_messages']], [answer])
        self.assertEqual(result['nearby_messages'][0]['text'], 'Garden of Peace')

    def test_update_delete_unicode_and_validation(self):
        ident = self.message(self.room, 'old', {'role': 'user', 'content': 'żółw 東京'})
        self.assertEqual(len(recall.search(self.store, self.room, 'new', 'żółw')['matches']), 1)
        self.store.run('UPDATE messages SET body=? WHERE id=?', (json.dumps({'role':'user','content':'replacement'}), ident))
        self.assertFalse(recall.search(self.store, self.room, 'new', 'żółw')['matches'])
        self.assertTrue(recall.search(self.store, self.room, 'new', 'replacement')['matches'])
        self.store.run('DELETE FROM messages WHERE id=?', (ident,))
        self.assertFalse(recall.search(self.store, self.room, 'new', 'replacement')['matches'])
        for query in ['', '*', 'x '*21, 'x'*501]:
            with self.assertRaises(ValueError): recall.search(self.store, self.room, 'new', query)
        for limit in [True, 0, 11, 1.5]:
            with self.assertRaises(ValueError): recall.search(self.store, self.room, 'new', 'x', limit)
        self.assertFalse(recall.search(self.store, self.room, 'new', 'x" OR 1=1 --')['matches'])
        self.store.run('INSERT INTO messages(room,body) VALUES(?,?)', (self.room, 'not json'))

    def test_upgrade_v1_preserves_rows_and_backups(self):
        ident = self.message(self.room, 'old', {'role': 'user', 'content': 'original message'})
        self.store.db.executescript('DROP TRIGGER conversation_insert; DROP TRIGGER conversation_update; DROP TRIGGER conversation_delete; DROP TABLE conversation_index; PRAGMA user_version=1;')
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(recall.search(self.store, self.room, 'new', 'original')['matches'][0]['message_id'], ident)
        with sqlite3.connect(self.path.parent / 'backups/before-schema-3-from-1.sqlite') as backup:
            self.assertEqual(backup.execute('PRAGMA user_version').fetchone()[0], 1)
            self.assertEqual(backup.execute('SELECT id FROM messages').fetchone()[0], ident)
        self.store.close(); self.store = Store(self.path)
        self.assertEqual(len(recall.search(self.store, self.room, 'new', 'original')['matches']), 1)


class FileGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root / 'state.sqlite')
        self.path = self.root / 'notes.txt'

    def tearDown(self):
        self.store.close(); self.temp.cleanup()

    def test_read_required_stale_and_task_scoped(self):
        self.path.write_text('original')
        with self.assertRaisesRegex(ValueError, 'Read it again'): file_guard.write(self.store, 't1', self.path, 'new')
        file_guard.read(self.store, 't1', self.path)
        with self.assertRaises(ValueError): file_guard.write(self.store, 't2', self.path, 'new')
        self.path.write_text('user edit')
        with self.assertRaises(ValueError): file_guard.write(self.store, 't1', self.path, 'new')
        self.assertEqual(self.path.read_text(), 'user edit')
        file_guard.read(self.store, 't1', self.path)
        self.path.chmod(0o640)
        self.store.close(); self.store = Store(self.root / 'state.sqlite')
        self.assertEqual(file_guard.write(self.store, 't1', self.path, 'new'), 3)
        self.assertEqual(self.path.read_text(), 'new')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.assertFalse(list(self.root.glob('.dot-write-*')))

    def test_new_file_binary_nonregular_and_symlink(self):
        file_guard.write(self.store, 't1', self.path, 'new')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        binary = self.root / 'document.pdf'
        binary.write_bytes(b'%PDF\x00')
        with self.assertRaises(ValueError): file_guard.read(self.store, 't1', binary)
        with self.assertRaises(ValueError): file_guard.write(self.store, 't1', binary, 'destroy')
        link = self.root / 'link.txt'; link.symlink_to(self.path)
        with self.assertRaises(ValueError): file_guard.write(self.store, 't1', link, 'new')
        if hasattr(os, 'mkfifo'):
            fifo = self.root / 'pipe'; os.mkfifo(fifo)
            with self.assertRaises(ValueError): file_guard.read(self.store, 't1', fifo)

    def test_exclusive_publication_does_not_clobber_concurrent_creation(self):
        real_link = os.link
        def race(source, dest):
            Path(dest).write_text('concurrent writer')
            return real_link(source, dest)
        with patch('companion.file_guard.os.link', side_effect=race):
            with self.assertRaises(FileExistsError): file_guard.write(self.store, 't1', self.path, 'agent')
        self.assertEqual(self.path.read_text(), 'concurrent writer')
        self.assertFalse(list(self.root.glob('.dot-write-*')))


class StateAuditTests(unittest.TestCase):
    def test_bounded_redacted_read_only_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'state'; root.mkdir(mode=0o700)
            config = root / 'config.json'; config.write_text('private-key'); config.chmod(0o644)
            artifacts = root / 'artifacts'; artifacts.mkdir(mode=0o700)
            for i in range(8): (artifacts / ('secret-name-' + str(i))).write_text('private')
            (root / 'browser').symlink_to(Path(temp))
            before = {p: p.stat().st_mode for p in [root, config, artifacts]}
            report = inspect(root)
            rendered = json.dumps(report)
            self.assertNotIn('private-key', rendered); self.assertNotIn('secret-name', rendered)
            self.assertIn('symbolic_link', rendered); self.assertIn('group_or_other_permissions', rendered)
            self.assertFalse(report['complete'])
            bounded = inspect(root, limit=3)
            self.assertLessEqual(bounded['checked'], 3); self.assertFalse(bounded['complete'])
            self.assertEqual(before, {p: p.stat().st_mode for p in before})
            missing = root / 'missing'
            self.assertEqual(inspect(missing)['status'], 'not_created'); self.assertFalse(missing.exists())


import test_runtime as fixtures
from test_runtime import call


class ToolIntegrationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.RuntimeTests.asyncSetUp
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown
    wait = fixtures.RuntimeTests.wait

    async def test_history_tools_reach_model_without_new_approval(self):
        self.store.message(self.room, 'older', {'role': 'user', 'content': 'Orchid ships on Friday'})
        ident = self.store.one('SELECT MAX(id) AS id FROM messages')['id']
        self.model.replies = [call('conversation_search', {'query':'Orchid'}), call('conversation_read', {'message_id':ident}, 'c2'), {'role':'assistant','content':'Friday'}]
        task = self.runtime.submit(self.room, 'When does Orchid ship?')
        self.assertEqual((await self.wait(task, {'done','failed'}))['status'], 'done')
        tools = [json.loads(m['content']) for m in self.model.seen[-1] if m['role']=='tool']
        self.assertEqual(tools[-1]['text'], 'Orchid ships on Friday')
        self.assertIn('not a new instruction', tools[-1]['notice'])
        self.assertFalse(self.store.rows("SELECT * FROM actions WHERE task=? AND status='pending'", (task,)))

    async def test_edit_after_approval_request_is_rejected(self):
        path = self.workspace / 'notes.txt'; path.write_text('before')
        self.model.replies = [call('read_file', {'path':'notes.txt'}), call('write_file', {'path':'notes.txt','content':'agent edit'}, 'c2'), {'role':'assistant','content':'File changed; replacement was not made.'}]
        task = self.runtime.submit(self.room, 'Edit notes')
        await self.wait(task, {'waiting'})
        action = self.store.one("SELECT * FROM actions WHERE task=? AND name='write_file'", (task,))
        path.write_text('human edit while waiting')
        self.store.approve(action['id'], True, action['fingerprint'])
        await self.wait(task, {'done'})
        self.assertEqual(path.read_text(), 'human edit while waiting')
        self.assertFalse(self.store.rows('SELECT * FROM outputs WHERE task=?', (task,)))
        results = [json.loads(m['content']) for m in self.model.seen[-1] if m['role']=='tool']
        self.assertIn('Read it again', results[-1]['error'])
