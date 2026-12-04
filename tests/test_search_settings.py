import json
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer

from companion.config import Config
from companion.connections import Connections
from companion.server import create_app


class SearchSettingsTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.config = Config(self.home.name)
        self.config.update({'search_key': 'fixture-search-key', 'api_key': 'fixture-model-key'})

    def tearDown(self):
        self.home.cleanup()

    def test_blank_preserves_key_but_explicit_removal_does_not(self):
        self.config.update({'search_key': '', 'search_url': 'https://search.example.test'})
        self.assertEqual(self.config.data['search_key'], 'fixture-search-key')
        self.assertTrue(self.config.public()['search_key_saved'])
        self.assertNotIn('search_key', self.config.public())
        self.config.update({'clear_search_key': True})
        self.assertFalse(self.config.public()['search_key_saved'])
        self.assertEqual(self.config.data['search_key'], '')
        self.assertEqual(self.config.data['search_url'], 'https://search.example.test')
        self.assertEqual(self.config.data['api_key'], 'fixture-model-key')
        self.assertNotIn('clear_search_key', json.loads(self.config.path.read_text()))
        self.assertEqual(Config(self.home.name).data['search_key'], '')

    def test_invalid_operation_leaves_configuration_unchanged(self):
        before = self.config.path.read_bytes()
        for value in (None, '', 'true', 1, [], {}):
            with self.assertRaises(ValueError):
                self.config.update({'clear_search_key': value})
        with self.assertRaises(ValueError):
            self.config.update({'clear_search_key': True, 'search_key': 'replacement'})
        self.assertEqual(self.config.path.read_bytes(), before)
        self.config.update({'clear_search_key': False})
        self.assertEqual(self.config.data['search_key'], 'fixture-search-key')


class SearchSettingsHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_authenticated_removal_invalidates_previous_connection_check(self):
        with tempfile.TemporaryDirectory() as home:
            config = Config(home)
            config.update({'search_key': 'fixture-search-key'})
            app = create_app(config)
            connections = Connections(app['runtime'], app['telegram'])
            app['store'].run('INSERT INTO connection_checks VALUES(?,?,?,?,?)',
                             ('search', connections.fingerprint('search'), 'connected', 1, None))
            self.assertEqual(connections.states()['search']['status'], 'connected')
            async with TestClient(TestServer(app)) as client:
                response = await client.post('/api/settings', json={'clear_search_key': True})
                self.assertEqual(response.status, 401)
                self.assertEqual(config.data['search_key'], 'fixture-search-key')
                headers = {'Authorization': 'Bearer ' + config.data['local_token']}
                response = await client.post('/api/settings', headers=headers,
                                             json={'clear_search_key': True, 'search_url': 'https://search.example.test'})
                self.assertEqual(response.status, 200)
                public = await response.json()
                self.assertFalse(public['search_key_saved'])
                self.assertNotIn('search_key', public)
                self.assertEqual(config.data['search_key'], '')
                state = await (await client.get('/api/state', headers=headers)).json()
                self.assertEqual(state['connections']['search']['status'], 'not_connected')
                self.assertIsNone(state['connections']['search']['checked'])


if __name__ == '__main__':
    unittest.main()
