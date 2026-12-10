import tempfile
import unittest
from unittest.mock import AsyncMock
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.server import create_app


class CustomizeTests(unittest.IsolatedAsyncioTestCase):
    async def test_skill_catalog_details_auth_and_changed_content(self):
        with tempfile.TemporaryDirectory() as home:
            config = Config(home)
            root = Path(home) / 'skills'
            skill = root / 'check-list' / 'SKILL.md'
            skill.parent.mkdir(parents=True)
            skill.write_text('---\nname: check-list\ndescription: Check a small task\n---\nVerify the result.\n')
            config.update({'skills_dirs': [str(root)]})
            client = TestClient(TestServer(create_app(config)))
            await client.start_server()
            headers = {'Authorization': 'Bearer ' + config.data['local_token']}
            try:
                self.assertEqual((await client.get('/api/skills')).status, 401)
                self.assertEqual((await client.get('/api/skills', headers={**headers, 'Origin':'https://example.com'})).status,403)
                response = await client.get('/api/skills', headers=headers)
                catalog = await response.json()
                self.assertEqual(len(catalog['skills']), 1)
                item = catalog['skills'][0]
                self.assertNotIn('path', item)
                response = await client.get('/api/skills/' + item['id'], headers=headers)
                detail = await response.json()
                self.assertIn('Verify the result.', detail['text'])
                skill.write_text(skill.read_text()+'Changed after catalog.\n')
                self.assertEqual((await client.get('/api/skills/' + item['id'], headers=headers)).status, 400)
                self.assertEqual((await client.get('/api/skills/unknown', headers=headers)).status, 400)
                await client.get('/api/skills', headers=headers)
                self.assertEqual((await client.get('/api/skills/' + item['id'], headers=headers)).status, 200)
                for name in ['customize.js', 'customize.css', 'connector-backdrop.png']:
                    self.assertEqual((await client.get('/static/'+name)).status, 200)
            finally:
                await client.close()

    async def test_pairing_link_auth_validation_and_no_secret_echo(self):
        with tempfile.TemporaryDirectory() as home:
            config = Config(home)
            app = create_app(config)
            client = TestClient(TestServer(app))
            await client.start_server()
            headers = {'Authorization': 'Bearer ' + config.data['local_token']}
            try:
                self.assertEqual((await client.post('/api/telegram/pair', json={})).status, 401)
                self.assertEqual((await client.post('/api/telegram/pair', headers=headers, json={})).status, 400)
                config.data['telegram_token'] = 'fixture-secret-never-return'
                app['telegram'].api = AsyncMock(return_value={'username':'DotFixtureBot','first_name':'Dot fixture','is_bot':True})
                result = await client.post('/api/telegram/pair', headers=headers, json={})
                self.assertEqual(result.status, 200)
                data = await result.json()
                self.assertTrue(data['url'].startswith('https://t.me/DotFixtureBot?start='))
                self.assertEqual(data['url'].split('=')[1], data['command'].split(' ')[1])
                self.assertNotIn(config.data['telegram_token'], str(data))
                self.assertLessEqual(data['expires_in'], 300)
                app['telegram'].api = AsyncMock(return_value={'username':'bad/path','is_bot':True})
                result = await client.post('/api/telegram/pair', headers=headers, json={})
                self.assertEqual(result.status, 400)
                app['telegram'].api = AsyncMock(side_effect=RuntimeError('sensitive backend details'))
                result = await client.post('/api/telegram/pair', headers=headers, json={})
                self.assertEqual(result.status, 400)
                self.assertNotIn('sensitive', await result.text())
                self.assertNotIn('google_client_secret', config.public())
                config.data['google_client_id']='client'
                config.data['google_client_secret']='secret'
                self.assertTrue(config.public()['google_oauth_configured'])
            finally:
                config.data['telegram_token']=''
                await client.close()
