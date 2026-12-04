import json
import tempfile
import unittest
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.server import create_app
from companion.store import Store
from test_runtime import ScriptModel


class PersistentTimelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'state.sqlite'
        self.store = Store(self.path)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_primary_survives_restart_and_new_projects(self):
        primary = self.store.companion_room(self.tmp.name)
        self.store.message(primary, None, {'role': 'user', 'content': 'Remember the walk'})
        self.store.room('Coding project', self.tmp.name)
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(self.store.companion_room(self.tmp.name), primary)
        self.assertEqual(self.store.history(primary)[0]['content'], 'Remember the walk')
        self.assertEqual(len(self.store.rows('SELECT id FROM rooms')), 2)

    def test_adoption_preserves_legacy_and_channel_history(self):
        old = self.store.room('New conversation', self.tmp.name)
        self.store.message(old, None, {'role': 'user', 'content': 'Existing personal history'})
        channel = self.store.room('New conversation', self.tmp.name)
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)', ('telegram:1', '1', channel, 0))
        self.store.message(channel, None, {'role': 'user', 'content': 'Private channel history'})
        before = self.store.rows('SELECT * FROM messages')
        self.assertEqual(self.store.companion_room(self.tmp.name), old)
        self.assertEqual(self.store.rows('SELECT * FROM messages'), before)
        self.assertEqual(self.store.one('SELECT room FROM channels')['room'], channel)

    def test_paging_keeps_compacted_history_without_gaps_or_duplicates(self):
        room = self.store.companion_room(self.tmp.name)
        for i in range(243):
            self.store.message(room, None, {'role': 'user', 'content': str(i)})
        self.store.run('UPDATE rooms SET summary=?,summary_until=? WHERE id=?', ('Summary', 200, room))
        pages, cursor = [], None
        while True:
            page = self.store.timeline(room, 80, cursor)
            self.assertLessEqual(len(page['messages']), 80)
            pages = page['messages'] + pages
            cursor = page['before']
            if cursor is None:
                break
        self.assertEqual([json.loads(m['body'])['content'] for m in pages], [str(i) for i in range(243)])
        self.assertEqual(len({m['id'] for m in pages}), 243)
        self.assertEqual(len(self.store.history(room)), 44)
        self.assertEqual(len(self.store.timeline(room, 999)['messages']), 200)


class PersistentTimelineAPITests(unittest.IsolatedAsyncioTestCase):
    async def test_clients_reuse_one_room(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(Path(root))
            client = TestClient(TestServer(create_app(config, model=ScriptModel([]))))
            await client.start_server()
            try:
                headers = {'Authorization': 'Bearer ' + config.data['local_token']}
                self.assertEqual((await client.post('/api/companion', json={})).status, 401)
                one = await (await client.post('/api/companion', headers=headers, json={})).json()
                two = await (await client.post('/api/companion', headers=headers, json={})).json()
                self.assertEqual(one, two)
                state = await (await client.get('/api/state', headers=headers)).json()
                self.assertEqual(state['companion_room'], one['id'])
                self.assertEqual(len(state['rooms']), 1)
                history = await (await client.get('/api/rooms/' + one['id'] + '/history?limit=80', headers=headers)).json()
                self.assertEqual(history, {'messages': [], 'before': None})
                store = client.server.app['store']
                store.message(one['id'], None, {'role': 'user', 'content': 'Existing timeline'})
                folder = str((Path(root) / 'new-project').resolve())
                changed = await client.post('/api/companion/workspace', headers=headers, json={'workspace': folder})
                self.assertEqual(changed.status, 200)
                self.assertEqual((await changed.json())['id'], one['id'])
                self.assertTrue(Path(folder).is_dir())
                self.assertEqual(store.history(one['id'])[0]['content'], 'Existing timeline')
                task = store.task(one['id'], 'Paused work', 'test-model')
                store.set_status(task, 'paused')
                blocked = await client.post('/api/companion/workspace', headers=headers, json={'workspace': root})
                self.assertEqual(blocked.status, 400)
                self.assertEqual(store.one('SELECT workspace FROM rooms WHERE id=?', (one['id'],))['workspace'], folder)
            finally:
                await client.close()
