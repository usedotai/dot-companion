import asyncio
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.server import create_app
from companion.runtime import Runtime
from companion.store import Store
from test_runtime import ScriptModel


class ComputerIntegrationTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.config=Config(Path(self.tmp.name)/'state')
  self.store=Store(self.config.home/'companion.sqlite');self.runtime=Runtime(self.config,self.store,ScriptModel([]))
  async def native_fixture(request):
   return json.loads((await self.runtime.tools.process([], str(self.config.home), json.dumps(request)))["output"])
  self.runtime.tools.native_request = native_fixture
  self.root=self.config.home/'artifacts';self.root.mkdir(exist_ok=True)
 async def asyncTearDown(self):
  await self.runtime.close();self.store.close();self.tmp.cleanup()
 async def test_native_screenshot_reaches_model_without_breaking_tool_pairs(self):
  for name in ['a'*32+'.png','b'*32+'-'+'c'*12+'.png']:
   from tests.test_vision_pipeline import png, tool_pair
   image=png();(self.root/name).write_bytes(image)
   messages=tool_pair('a',result={'artifact':'/artifacts/'+name})
   messages[0]['tool_calls']+=tool_pair('b','status')[0]['tool_calls']
   messages.append({'role':'tool','tool_call_id':'b','content':'{}'})
   result=self.runtime.vision_context(messages)
   self.assertEqual(result[:3],messages)
   self.assertEqual(result[3]['content'][1]['image_url']['url'],'data:image/png;base64,'+base64.b64encode(image).decode())
 async def test_image_traversal_and_symlink_not_sent(self):
  outside=self.config.home/'secret.png';outside.write_bytes(b'private')
  name='a'*32+'.png';(self.root/name).symlink_to(outside)
  for path in [name,'../secret.png','x.png']:
   messages=[{'role':'tool','content':json.dumps({'artifact':'/artifacts/'+path})}]
   self.assertEqual(self.runtime.vision_context(messages),messages)
 async def test_native_actions_are_serialized_and_opt_in(self):
  room={'workspace':str(self.config.home)};task={'id':'a'*32};active=0;peak=0
  async def process(*args):
   nonlocal active,peak
   active+=1;peak=max(peak,active);await asyncio.sleep(.02);active-=1
   return {'exit_code':0,'output':'{"performed":"test"}'}
  self.runtime.tools.process=process
  with self.assertRaisesRegex(ValueError,'Connect This computer'):
   await self.runtime.tools.execute('computer',{'action':'status'},task,room)
  self.config.data['computer_enabled']=True
  await asyncio.gather(*(self.runtime.tools.execute('computer',{'action':'status'},task,room) for _ in range(3)))
  self.assertEqual(peak,1)
 async def test_disconnect_cancels_waiting_native_action(self):
  self.config.data['computer_enabled']=True
  self.runtime.tools.process=AsyncMock(return_value={'exit_code':0,'output':'{}'})
  async with self.runtime.tools.computer_lock:
   waiting=asyncio.create_task(self.runtime.tools.execute('computer',{'action':'status'},{'id':'a'*32},{'workspace':str(self.config.home)}))
   await asyncio.sleep(.01)
   self.config.data['computer_enabled']=False
  with self.assertRaisesRegex(ValueError,'disconnected'):await waiting
  self.runtime.tools.process.assert_not_awaited()
 async def test_unknown_computer_action_rejected_before_approval(self):
  room=self.store.room('Test', self.config.home)
  task={'id':'a'*32,'room':room}
  result=await self.runtime.call(task,room,{'id':'bad-action','function':{'name':'computer','arguments':json.dumps({'action':'inspect'})}})
  self.assertIn('Invalid choice',result['error'])
  self.assertEqual(self.store.rows('SELECT * FROM actions'),[])
 async def test_authenticated_image_and_permission_routes(self):
  app=create_app(self.config,model=ScriptModel([]));client=TestClient(TestServer(app));await client.start_server()
  try:
   token={'Authorization':'Bearer '+self.config.data['local_token']}
   mock=AsyncMock(return_value={'ready':False,'permissions':{'screen':False,'accessibility':False}})
   app['runtime'].tools.computer_status=mock
   self.assertEqual((await client.get('/api/computer/status')).status,401)
   self.assertEqual((await client.post('/api/computer/permissions',json={'permission':'screen'})).status,401)
   self.assertEqual((await client.get('/api/computer/status',headers=token)).status,200)
   mock.assert_awaited_once_with();self.assertFalse(self.config.data['computer_enabled'])
   name='a'*32+'-'+'b'*12+'.png';(self.root/name).write_bytes(b'png-fixture')
   self.assertEqual((await client.get('/artifacts/'+name)).status,401)
   response=await client.get('/artifacts/'+name,headers=token);self.assertEqual(response.status,200);self.assertEqual(await response.read(),b'png-fixture')
   self.assertEqual((await client.get('/artifacts/not-a-capture.png',headers=token)).status,404)
  finally:await client.close()

 async def test_disconnect_cancels_running_allow_once_action(self):
  app=create_app(self.config,model=ScriptModel([]));client=TestClient(TestServer(app));await client.start_server()
  running=None
  try:
   runtime=app['runtime'];store=app['store'];self.config.data['computer_enabled']=True
   room=store.room('One action',self.config.home);ident=store.task(room,'Use Calculator','test')
   store.set_status(ident,'running')
   action=store.action(ident,'once','computer',{'action':'click','parameters':{'expected_pid':123}},True)
   store.approve(action['id'],True,action['fingerprint'])
   store.run("UPDATE actions SET status='executing' WHERE id=?",(action['id'],))
   running=asyncio.create_task(asyncio.sleep(60));runtime.running[ident]=running
   self.assertFalse(runtime.computer_grants.grants)
   response=await client.post('/api/settings',headers={'Authorization':'Bearer '+self.config.data['local_token']},json={'computer_enabled':False})
   self.assertEqual(response.status,200)
   with self.assertRaises(asyncio.CancelledError):await running
   self.assertEqual(store.one('SELECT status FROM tasks WHERE id=?',(ident,))['status'],'cancelled')
  finally:
   if running and not running.done():running.cancel()
   await client.close()
