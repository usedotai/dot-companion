import json
from pathlib import Path
import tempfile
import unittest
from companion.library import catalog, visible_links
from companion.store import Store


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / 'state.sqlite')
        self.addCleanup(self.store.close)
        self.room = self.store.room('Test', Path(self.temp.name))

    def test_only_visible_links_no_code_images_or_credentials(self):
        links = visible_links('[Docs](https://example.com/a) ![Image](https://example.com/i) ```\n[Private](https://example.com/code)\n``` [Credential](https://me:secret@example.com) [No](javascript:alert)')
        self.assertEqual(links, {'https://example.com/a': 'Docs'})

    def test_catalog_retains_provenance_and_deduplicates_latest_links(self):
        for role, name, created in [('assistant', 'Old', 1), ('tool', 'Tool secret', 2), ('user', 'User secret', 3), ('assistant', 'New', 4)]:
            self.store.run('INSERT INTO messages(room,task,body,created) VALUES(?,?,?,?)', (self.room, 'task', json.dumps({'role': role, 'content': '['+name+'](https://example.com/a)'}), created))
        self.store.run('INSERT INTO outputs VALUES(?,?,?,?,?,?,?)', ('a'*32,self.room,'task','weekend.txt','/private/location',8,5))
        items = catalog(self.store)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['name'], 'weekend.txt')
        self.assertNotIn('path', items[0])
        self.assertEqual(items[1]['name'], 'New')
        self.assertEqual(items[1]['room'], self.room)
        self.assertEqual(items[1]['message'], 4)

    def test_more_than_state_window_remains_accessible(self):
        for n in range(220):
            self.store.run('INSERT INTO outputs VALUES(?,?,?,?,?,?,?)', (str(n),self.room,'task',f'{n}.txt','hidden',1,n))
        self.assertEqual(len(catalog(self.store)),220)

    def test_image_metadata_and_malformed_links(self):
        self.store.run('INSERT INTO images VALUES(?,?,?,?,?,?,?,?,?,?,?)', ('i'*32,self.room,None,'Artwork','https://example.com/source','https://example.com/image','Artist','/private/image.png','image/png',100,1))
        item = catalog(self.store)[0]
        self.assertEqual(item['thumbnail'], '/api/images/'+'i'*32)
        self.assertEqual(item['source_url'], 'https://example.com/source')
        self.assertNotIn('path',item)
        self.assertNotIn('remote_url',item)
        self.assertEqual(visible_links('[bad](https://[bad)'),{})


class LibraryAccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_library_requires_local_authorization_and_origin(self):
        from aiohttp.test_utils import TestClient, TestServer
        from companion.config import Config
        from companion.server import create_app
        with tempfile.TemporaryDirectory() as home:
            config = Config(home)
            client = TestClient(TestServer(create_app(config)))
            await client.start_server()
            try:
                self.assertEqual((await client.get('/api/library')).status,401)
                headers={'Authorization':'Bearer '+config.data['local_token']}
                result=await client.get('/api/library',headers=headers)
                self.assertEqual(result.status,200)
                self.assertEqual((await result.json())['items'],[])
                headers['Origin']='https://example.com'
                self.assertEqual((await client.get('/api/library',headers=headers)).status,403)
                for name in ['collections.js','collections.css']:
                    response=await client.get('/static/'+name)
                    self.assertEqual(response.status,200)
                    self.assertGreater(len(await response.read()),100)
            finally:
                await client.close()
