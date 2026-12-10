import asyncio
import json
from pathlib import Path
import tempfile
import unittest
import uuid
from types import SimpleNamespace
from aiohttp import web
from companion.config import Config
from companion.desktop_entry import DesktopConfig, host_config
from companion.desktop_host import DesktopHost
from companion.runtime import Runtime
from companion.store import Store


class DesktopTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.config = Config(self.temp.name)
        self.store = Store(Path(self.temp.name)/'state.sqlite');self.addCleanup(self.store.close)
        self.runtime = Runtime(self.config,self.store)
        self.host = DesktopHost(self.runtime);self.runtime.desktop = self.host
        self.room = self.store.room('Test',Path(self.temp.name)/'project')
        self.task = {'id':'fixture-task','room':self.room}
        self.events=[];self.runtime.emit=lambda *args:self.events.append(args)
        self.addAsyncCleanup(self.runtime.close)

    async def queued(self, session=None):
        task=asyncio.create_task(self.host.run({'task':'Build a timer', **({'session_id':session} if session else {})},self.task,{'id':self.room}))
        await asyncio.sleep(.01)
        return task,self.host.jobs()[0]

    async def test_complete_real_handoff_and_reject_wrong_host(self):
        task,job=await self.queued();self.host.claim(job['id'],'host1')
        with self.assertRaises(web.HTTPConflict):self.host.claim(job['id'],'host2')
        with self.assertRaises(web.HTTPForbidden):self.host.update(job['id'],{'owner':'host2','status':'done'})
        session=str(uuid.uuid4());self.host.update(job['id'],{'owner':'host1','conversation':session,'status':'done','result':'Timer tested'})
        result=await task;self.assertEqual(result['session_id'],session);self.assertEqual(result['text'],'Timer tested')
        self.host.update(job['id'],{'owner':'host1','status':'running'})
        self.assertEqual(self.host.jobs()[0]['status'],'done')

    async def test_review_is_preserved_and_poll_excludes_large_results(self):
        task, job = await self.queued(); self.host.claim(job['id'],'host')
        self.host.update(job['id'],{'owner':'host','status':'review','result':'Created the file. Browser verification unavailable.'})
        result = await task
        self.assertEqual(result['status'],'review')
        self.assertEqual(result['title'],'Build a timer')
        self.assertNotIn('result',self.host.jobs()[0])
        self.assertEqual(self.host.jobs()[0]['prompt'],'')

    async def test_output_render_is_authenticated_and_opaque(self):
        import base64
        from aiohttp.test_utils import TestClient, TestServer
        from companion.server import create_app
        app=create_app(Config(Path(self.temp.name)/'output-state'),desktop_secret='host-fixture-secret')
        runtime=app['runtime']; store=runtime.store
        root=runtime.config.home/'artifacts';root.mkdir()
        path=root/'fixture';path.write_text('<button>Start</button><script>window.test=1</script>')
        store.run('INSERT INTO outputs VALUES(?,?,?,?,?,?,?)',('a'*32,'room','task','timer.html',str(path),path.stat().st_size,0))
        client=TestClient(TestServer(app));await client.start_server()
        headers={'Authorization':'Bearer '+runtime.config.data['local_token'],'X-Dot-Desktop':'host-fixture-secret'}
        try:
            url='/api/desktop/outputs/'+'a'*32
            self.assertNotEqual((await client.get(url+'/render')).status,200)
            response=await client.get(url+'/render',headers=headers)
            self.assertEqual(response.status,200)
            self.assertIn('sandbox allow-scripts;',response.headers['Content-Security-Policy'])
            self.assertNotIn('allow-same-origin',response.headers['Content-Security-Policy'])
            self.assertIn("connect-src 'none'",response.headers['Content-Security-Policy'])
            self.assertIn('window.test=1',await response.text())
            metadata=await (await client.get(url,headers=headers)).json()
            self.assertEqual(base64.b64decode(metadata['content']),path.read_bytes())
            store.run('UPDATE outputs SET name=?',('notes.txt',))
            response=await client.get(url+'/render',headers=headers)
            self.assertIn('&lt;script&gt;',await response.text())
            path.unlink();path.symlink_to(runtime.config.path)
            self.assertEqual((await client.get(url,headers=headers)).status,404)
        finally:await client.close()

    async def test_output_delivery_is_bounded_and_idempotent(self):
        import base64
        task, job = await self.queued(); self.host.claim(job['id'], 'host')
        with self.assertRaisesRegex(ValueError, 'Invalid output'):
            self.host.update(job['id'], {'owner':'host','outputs':[{'name':'../secret','content':'YQ=='}]})
        with self.assertRaisesRegex(ValueError, 'limit'):
            self.host.update(job['id'], {'owner':'host','outputs':[{'name':'large.txt','content':base64.b64encode(b'a'*512001).decode()}]})
        data = {'owner':'host','status':'done','result':'Timer ready','outputs':[{'name':'timer.html','content':base64.b64encode(b'<h1>Timer</h1>').decode()}]}
        self.host.update(job['id'],data); self.host.update(job['id'],data)
        result = await task
        self.assertEqual(len(result['outputs']),1)
        output = self.store.one('SELECT * FROM outputs')
        self.assertEqual(Path(output['path']).read_bytes(),b'<h1>Timer</h1>')
        self.assertEqual(self.store.one('SELECT count(*) AS n FROM outputs')['n'],1)

    async def test_steering_receipts_preserve_user_messages(self):
        task, job = await self.queued(); self.host.claim(job['id'],'host')
        self.store.run('INSERT INTO steering(task,body) VALUES(?,?)',(self.task['id'],'Use five minutes'))
        pending = self.host.jobs()[0]['steering']
        self.assertEqual(pending[0]['body'],'Use five minutes')
        self.host.update(job['id'],{'owner':'host','status':'done','applied_steering':[pending[0]['id']]})
        result = await task
        self.assertEqual(result['applied_steering'],['Use five minutes'])
        self.assertEqual(self.store.one('SELECT body FROM steering')['body'],'Use five minutes')

    async def test_host_routes_need_both_local_and_host_credentials(self):
        from aiohttp.test_utils import TestClient, TestServer
        from companion.server import create_app
        app = create_app(Config(Path(self.temp.name)/'route-state'),desktop_secret='host-fixture-secret')
        client = TestClient(TestServer(app)); await client.start_server()
        try:
            response = await client.get('/api/desktop/jobs')
            self.assertNotEqual(response.status,200)
            token = app['runtime'].config.data['local_token']
            response = await client.get('/api/desktop/jobs', headers={'Authorization':'Bearer '+token})
            self.assertEqual(response.status,403)
            response = await client.get('/api/desktop/jobs', headers={'Authorization':'Bearer '+token,'X-Dot-Desktop':'host-fixture-secret'})
            self.assertEqual(response.status,200)
            self.assertEqual((await response.json())['jobs'],[])
        finally: await client.close()

    async def test_cancel_before_claim_does_not_execute(self):
        task,job=await self.queued();task.cancel()
        with self.assertRaises(asyncio.CancelledError):await task
        self.assertEqual(self.host.jobs()[0]['status'],'cancelled')
        with self.assertRaises(web.HTTPConflict):self.host.claim(job['id'],'host1')

    async def test_restart_marks_uncertain_and_never_replays(self):
        task,job=await self.queued();self.host.claim(job['id'],'host1');DesktopHost(self.runtime)
        with self.assertRaisesRegex(ValueError,'restarted'):await task
        self.assertEqual(self.host.jobs()[0]['status'],'interrupted')

    async def test_cross_room_session_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'belong'):await self.host.run({'task':'Continue','session_id':str(uuid.uuid4())},self.task,{'id':self.room})

    async def test_tool_available_without_external_cli(self):
        names={x['function']['name'] for x in self.runtime.available_tools()}
        self.assertIn('harness',names)
        self.runtime.desktop=None
        self.assertNotIn('harness',{x['function']['name'] for x in self.runtime.available_tools()})

    async def test_desktop_key_never_written_to_config(self):
        cfg=DesktopConfig(Path(self.temp.name)/'private')
        cfg.inherited_key='private-fixture-key';cfg.data['api_key']=cfg.inherited_key;cfg.save()
        self.assertEqual(cfg.data['api_key'],cfg.inherited_key)
        self.assertNotIn(cfg.inherited_key,cfg.path.read_text())

    async def test_desktop_restart_preserves_personal_model_choice(self):
        home=Path(self.temp.name)/'model-choice'
        cfg=host_config({'home':str(home),'key':'fixture-key','model':'desktop-model'})
        self.assertEqual(cfg.data['model'],'desktop-model')
        cfg.data['model']='personal-model';cfg.save()
        restarted=host_config({'home':str(home),'key':'fixture-key','model':'different-desktop-model'})
        self.assertEqual(restarted.data['model'],'personal-model')
        self.assertNotIn('fixture-key',restarted.path.read_text())

    async def test_upgrade_v2_preserves_search_index(self):
        path=Path(self.temp.name)/'v2.sqlite';db=Store(path)
        db.db.execute('PRAGMA user_version=2');db.close()
        db=Store(path);self.assertEqual(db.one('PRAGMA user_version')['user_version'],3);db.close()
        self.assertTrue((Path(self.temp.name)/'backups/before-schema-3-from-2.sqlite').is_file())
