import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.provider_profiles import save_current, activate, delete, summaries
from companion.server import create_app


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.config=Config(self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def test_explicit_profiles_restore_exact_route_and_never_expose_keys(self):
        self.config.update({'api_key':'secret-fixture-original'})
        dot=save_current(self.config,'Dot')
        self.config.update({'base_url':'http://127.0.0.1:11434','api_protocol':'ollama','model':'local'})
        local=save_current(self.config,'Local')
        activate(self.config,dot)
        self.assertEqual(self.config.data['api_key'],'secret-fixture-original')
        activate(self.config,local)
        self.assertEqual(self.config.data['api_key'],'')
        self.assertEqual(self.config.data['api_protocol'],'ollama')
        self.assertNotIn('secret-fixture',json.dumps(self.config.public()))
        self.assertNotIn('provider_profiles',self.config.public())
        self.assertTrue(next(p for p in summaries(self.config) if p['id']==local)['active'])
        delete(self.config,local)
        self.assertEqual(self.config.data['api_protocol'],'ollama')
        self.assertEqual(len(Config(self.temp.name).data['provider_profiles']),1)

    def test_empty_profile_key_clears_same_endpoint_active_key(self):
        self.config.update({'base_url':'http://127.0.0.1:1234/v1','model':'local'})
        empty=save_current(self.config,'No key')
        self.config.update({'api_key':'secret-fixture'})
        activate(self.config,empty);self.assertEqual(self.config.data['api_key'],'')

    def test_direct_settings_cannot_replace_secret_profiles(self):
        with self.assertRaisesRegex(ValueError,'Unknown setting'):self.config.update({'provider_profiles':{'bad':{}}})

    def test_names_bounded_replacement_is_explicit_and_no_partial_save(self):
        first=save_current(self.config,'Home')
        self.config.update({'model':'another'})
        self.assertEqual(save_current(self.config,'home'),first)
        self.assertEqual(self.config.data['provider_profiles'][first]['model'],'another')
        for i in range(11):save_current(self.config,'Other '+str(i))
        with self.assertRaisesRegex(ValueError,'12 model connections'):save_current(self.config,'Overflow')
        with self.assertRaises(ValueError):save_current(self.config,'Bad\nname')
        before=self.config.path.read_bytes()
        with patch.object(self.config,'save',side_effect=ValueError('locked')):
            with self.assertRaises(ValueError):delete(self.config,first)
        self.assertIn(first,self.config.data['provider_profiles'])
        self.assertEqual(self.config.path.read_bytes(),before)

    def test_os_credentials_include_profiles_without_plaintext_regression(self):
        values={}
        def write(home,revision,body):values[revision]=json.loads(json.dumps(body))
        def read(home,revision):return dict(values[revision])
        with patch('companion.credentials.write',side_effect=write),patch('companion.credentials.read',side_effect=read):
            self.config.update({'api_key':'secret-fixture-original'})
            ident=save_current(self.config,'Dot')
            self.config.secure_credentials()
            self.assertNotIn('secret-fixture-original',self.config.path.read_text())
            self.assertNotIn('provider_profiles',json.loads(self.config.path.read_text()))
            loaded=Config(self.temp.name)
            self.assertEqual(loaded.data['provider_profiles'][ident]['api_key'],'secret-fixture-original')
            # Older credential snapshots omitted the new field; they still unlock.
            revision=loaded.data['_credential_revision'];values[revision].pop('provider_profiles')
            older=Config(self.temp.name);self.assertEqual(older.data['provider_profiles'],{})


class ProfileHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.config=Config(self.temp.name)
        self.app=create_app(self.config);self.client=TestClient(TestServer(self.app));await self.client.start_server()
        self.auth={'Authorization':'Bearer '+self.config.data['local_token']}
    async def asyncTearDown(self):await self.client.close();self.temp.cleanup()
    async def test_authenticated_actions_and_active_work_guard(self):
        path='/api/providers/profiles'
        self.assertEqual((await self.client.get(path)).status,401)
        self.assertEqual((await self.client.post(path,json={'action':'save','name':'Original'},headers=self.auth)).status,200)
        ident=(await (await self.client.get(path,headers=self.auth)).json())['profiles'][0]['id']
        store=self.app['store'];room=store.room('Test',Path(self.temp.name))
        task=store.task(room,'Waiting','model')
        for status in ('queued','running','waiting','paused'):
            store.set_status(task,status)
            response=await self.client.post(path,json={'action':'activate','id':ident},headers=self.auth)
            self.assertEqual(response.status,400)
            self.assertIn('cancel pending',await response.text())
        store.set_status(task,'cancelled')
        self.assertEqual((await self.client.post(path,json={'action':'activate','id':ident},headers=self.auth)).status,200)
        self.assertEqual((await self.client.post(path,json={'action':'delete','id':ident},headers=self.auth)).status,200)

    async def test_active_task_keeps_its_reasoning_preference(self):
        store=self.app['store'];room=store.room('Test',Path(self.temp.name))
        task=store.task(room,'Waiting','model')
        store.set_status(task,'paused')
        response=await self.client.post('/api/settings',json={'reasoning_effort':'high'},headers=self.auth)
        self.assertEqual(response.status,400)
        self.assertEqual(self.config.data['reasoning_effort'],'default')
        store.set_status(task,'cancelled')
        response=await self.client.post('/api/settings',json={'reasoning_effort':'high'},headers=self.auth)
        self.assertEqual(response.status,200)
        self.assertEqual(self.config.data['reasoning_effort'],'high')

    async def test_state_scoped_cookie_and_cross_origin_guard(self):
        import hashlib
        response=await self.client.post('/login',json={'token':self.config.data['local_token']})
        self.assertEqual(response.status,200)
        expected='companion_session_'+hashlib.sha256(str(self.config.home).encode()).hexdigest()[:12]
        self.assertIn(expected,response.cookies)
        self.assertTrue(response.cookies[expected]['httponly'])
        self.assertEqual(response.cookies[expected]['samesite'],'Strict')
        valid={'Cookie':expected+'='+self.config.data['local_token']}
        self.assertEqual((await self.client.get('/api/state',headers=valid)).status,200)
        self.client.session.cookie_jar.clear()
        wrong={'Cookie':'companion_session_other='+self.config.data['local_token']}
        self.assertEqual((await self.client.get('/api/state',headers=wrong)).status,401)
        valid['Origin']='http://untrusted.invalid'
        self.assertEqual((await self.client.get('/api/state',headers=valid)).status,403)
