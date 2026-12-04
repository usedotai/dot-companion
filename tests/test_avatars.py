import json
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.server import create_app
from test_runtime import ScriptModel


class AvatarTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_entrypoint_script_is_served(self):
        class Scripts(HTMLParser):
            def __init__(self):
                super().__init__(); self.sources = []
            def handle_starttag(self, tag, attrs):
                if tag == 'script' and (src := dict(attrs).get('src')):
                    self.sources.append(src)
        with tempfile.TemporaryDirectory() as home:
            client = TestClient(TestServer(create_app(Config(home), model=ScriptModel([]))))
            await client.start_server()
            try:
                page = await client.get('/')
                parser = Scripts(); parser.feed(await page.text())
                self.assertIn('/static/character-gaze.js', parser.sources)
                for src in parser.sources:
                    with self.subTest(script=src):
                        response = await client.get(src)
                        self.assertEqual(response.status, 200)
                        self.assertIn(response.content_type, {'text/javascript', 'application/javascript'})
                        self.assertGreater(len(await response.read()), 0)
            finally:
                await client.close()

    async def test_saved_selection_and_atomic_invalid_update(self):
        with tempfile.TemporaryDirectory() as home:
            config = Config(home)
            config.update({'avatar': 'moss', 'name': 'Fern'})
            restored = Config(home)
            self.assertEqual(restored.public()['avatar'], 'moss')
            for value in ['../config', 'https://example.com/image.png', 'unknown', '']:
                with self.assertRaises(ValueError):
                    restored.update({'name': 'Changed', 'avatar': value})
                self.assertEqual(Config(home).public()['name'], 'Fern')
                self.assertEqual(restored.public()['avatar'], 'moss')

    async def test_packaged_catalog_and_images(self):
        with tempfile.TemporaryDirectory() as home:
            config = Config(home)
            client = TestClient(TestServer(create_app(config, model=ScriptModel([]))))
            await client.start_server()
            try:
                response = await client.get('/static/avatars/catalog.json')
                self.assertEqual(response.status, 200)
                catalog = await response.json()
                self.assertEqual(len(catalog), 20)
                self.assertEqual(len({x['id'] for x in catalog}), 20)
                for item in catalog:
                    response = await client.get(item['src'])
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.content_type, 'image/png')
                    self.assertTrue((await response.read()).startswith(b'\x89PNG\r\n\x1a\n'))
                response = await client.get('/static/reference-local/character.html')
                self.assertEqual(response.status, 404)
                response = await client.get('/static/character.js')
                self.assertNotIn('wasm-unsafe-eval', response.headers['Content-Security-Policy'])
            finally:
                await client.close()
