import json
import tempfile
import unittest
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient
from companion.config import Config
from companion.model import Model
from companion.server import create_app
from companion.runtime import Runtime
from test_runtime import ScriptModel, call

class ProtocolTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.config=Config(Path(self.tmp.name)/'state');self.resources=[]
 async def asyncTearDown(self):
  for x in reversed(self.resources): await x.close()
  self.tmp.cleanup()
 async def stream(self, chunks):
  async def handler(request):
   response=web.StreamResponse(headers={'Content-Type':'text/event-stream'});await response.prepare(request)
   for chunk in chunks: await response.write(chunk.encode())
   await response.write_eof();return response
  app=web.Application();app.router.add_post('/chat/completions',handler)
  s=TestServer(app);await s.start_server();self.resources.append(s)
  self.config.data['base_url']=str(s.make_url('/')).rstrip('/')
  return Model(self.config)
 async def test_fragmented_tool_stream(self):
  def event(d,finish=None):return 'data: '+json.dumps({'choices':[{'delta':d,'finish_reason':finish}]})+'\n\n'
  text=event({'content':'Héllo '})+event({'content':'world'})+event({'tool_calls':[{'index':0,'id':'c1','function':{'name':'read_file','arguments':'{"pa'}}]})+event({'tool_calls':[{'index':0,'function':{'arguments':'th":"x"}'}}]},'tool_calls')+'data: [DONE]\n\n'
  model=await self.stream([text[:13],text[13:54],text[54:]])
  events=[];r=await model.complete([], 'test',emit=lambda k,v:events.append((k,v)))
  self.assertEqual(r['content'],'Héllo world');self.assertEqual(json.loads(r['tool_calls'][0]['function']['arguments']),{'path':'x'})
  self.assertEqual(len(events),2)
 async def test_truncated_stream_rejected(self):
  model=await self.stream(['data: {"choices":[{"delta":{"content":"partial"}}]}\n\n'])
  with self.assertRaisesRegex(ValueError,'completion marker'):await model.complete([],'test')
 async def test_limit_rejected(self):
  model=await self.stream(['data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n'])
  with self.assertRaisesRegex(ValueError,'output limit'):await model.complete([],'test')
 async def test_server_auth_origin_and_redaction(self):
  self.config.data['api_key']='fixture-secret-do-not-return'
  app=create_app(self.config,model=ScriptModel([]));client=TestClient(TestServer(app));await client.start_server();self.resources.append(client)
  self.assertEqual((await client.get('/api/state')).status,401)
  headers={'Authorization':'Bearer '+self.config.data['local_token']}
  self.assertEqual((await client.get('/api/state',headers={**headers,'Origin':'https://evil.example'})).status,403)
  self.assertEqual((await client.get('/api/state',headers={**headers,'Host':'evil.example'})).status,403)
  r=await client.get('/api/state',headers=headers);self.assertEqual(r.status,200)
  body=await r.text();self.assertNotIn('fixture-secret',body);self.assertNotIn(self.config.data['local_token'],body)
  self.assertEqual((await client.delete('/api/settings',headers=headers)).status,405)
 async def test_invalid_settings_atomic(self):
  before=self.config.data.copy()
  with self.assertRaises(ValueError):self.config.update({'name':'changed','bad':1})
  self.assertEqual(self.config.data,before)
 async def test_abandoned_calls_are_not_replayed(self):
  history=[{'role':'user','content':'write'},call('write_file',{'path':'x','content':'x'}),{'role':'user','content':'New task'}]
  fixed=Runtime.complete_history(history)
  self.assertEqual(fixed[2]['role'],'tool');self.assertIn('unconfirmed',fixed[2]['content']);self.assertEqual(fixed[3]['content'],'New task')
 async def test_complete_tool_history_preserved(self):
  history=[call('read_file',{'path':'x'}),{'role':'tool','tool_call_id':'c1','content':'ok'}]
  self.assertEqual(Runtime.complete_history(history),history)

 async def test_identity_validation_and_persistence(self):
  self.config.update({'name':'  Milo  ','appearance':'sage','onboarding_complete':True})
  restored=Config(self.config.home)
  self.assertEqual(restored.public()['name'],'Milo')
  self.assertEqual(restored.public()['appearance'],'sage')
  self.assertTrue(restored.public()['onboarding_complete'])
  for invalid in ['', 'x'*41, 'a\nb']:
   with self.assertRaises(ValueError):restored.update({'name':invalid})
  with self.assertRaises(ValueError):restored.update({'appearance':'unknown'})
  self.assertEqual(restored.public()['name'],'Milo')
 async def test_onboarding_assets_and_settings(self):
  app=create_app(self.config,model=ScriptModel([]));client=TestClient(TestServer(app));await client.start_server();self.resources.append(client)
  headers={'Authorization':'Bearer '+self.config.data['local_token']}
  for asset in ('character.js','onboarding.js'):
   response=await client.get('/static/'+asset)
   self.assertEqual(response.status,200)
   self.assertIn("script-src 'self'",response.headers['Content-Security-Policy'])
  response=await client.post('/api/settings',headers=headers,json={'name':'Milo','appearance':'lilac','onboarding_complete':True})
  self.assertEqual(response.status,200)
  self.assertEqual((await response.json())['name'],'Milo')
 async def test_introduction_is_durable_and_not_a_user_message(self):
  app=create_app(self.config,model=ScriptModel([{'role':'assistant','content':'Hello, I am Milo.'}]))
  client=TestClient(TestServer(app));await client.start_server();self.resources.append(client)
  headers={'Authorization':'Bearer '+self.config.data['local_token']}
  body={'request_id':'12345678-1234-1234-1234-123456789012'}
  one=await (await client.post('/api/introduction',headers=headers,json=body)).json()
  two=await (await client.post('/api/introduction',headers=headers,json=body)).json()
  self.assertEqual(one,two)
  import asyncio
  for _ in range(100):
   if app['store'].one('SELECT status FROM tasks WHERE id=?',(one['id'],))['status']=='done':break
   await asyncio.sleep(.02)
  history=await (await client.get('/api/rooms/'+one['room']+'/history',headers=headers)).json()
  self.assertTrue(history[0]['introduction'])
  state=await (await client.get('/api/state',headers=headers)).json()
  self.assertTrue(next(t for t in state['tasks'] if t['id']==one['id'])['introduction'])
  self.assertEqual(json.loads(history[-1]['body'])['content'],'Hello, I am Milo.')

 async def test_character_runtime_isolation_and_static_boundaries(self):
  app=create_app(self.config,model=ScriptModel([]));client=TestClient(TestServer(app));await client.start_server();self.resources.append(client)
  root=await client.get('/')
  policy=root.headers['Content-Security-Policy']
  self.assertIn("frame-ancestors 'none'",policy)
  self.assertNotIn('wasm-unsafe-eval',policy)
  self.assertEqual(root.headers['Cross-Origin-Embedder-Policy'],'require-corp')
  self.assertEqual((await client.get('/static/companion-ui.css')).status,200)
  self.assertEqual((await client.get('/static/server.py')).status,404)
  self.assertEqual((await client.get('/static/reference-local/../../server.py')).status,404)
  from companion.server import STATIC
  frames=list((STATIC/'reference-local').glob('orbit-character-*/**/frame.html'))
  if frames:
   frame=await client.get('/static/'+frames[0].relative_to(STATIC).as_posix())
   self.assertEqual(frame.status,404)

 async def test_no_channel_receipt_does_not_claim_delivered(self):
  import time
  app=create_app(self.config,model=ScriptModel([]));client=TestClient(TestServer(app));await client.start_server();self.resources.append(client)
  headers={'Authorization':'Bearer '+self.config.data['local_token']}
  runtime=app['runtime'];store=app['store']
  room=store.room('Reminder',self.config.home/'projects')
  job=runtime.schedule(room,'Stretch',time.time()+3600,kind='reminder')
  runtime.dispatch_schedule(store.one('SELECT * FROM schedules WHERE id=?',(job['id'],)),time.time(),manual=True)
  state=await (await client.get('/api/state',headers=headers)).json()
  self.assertIsNone(state['schedule_runs'][0]['delivery'])
  for path in ['/api/connections/model/test','/api/deliveries/1/retry']:
   self.assertEqual((await client.post(path,json={})).status,401)

 async def test_unknown_delivery_requires_explicit_received_confirmation(self):
  import time
  app=create_app(self.config,model=ScriptModel([]));client=TestClient(TestServer(app));await client.start_server();self.resources.append(client)
  headers={'Authorization':'Bearer '+self.config.data['local_token']};store=app['store']
  store.run("INSERT INTO deliveries VALUES('7',987,'unknown',NULL,'Timeout',?)",(time.time(),))
  path='/api/deliveries/987/confirm'
  self.assertEqual((await client.post(path,json={'destination':'7','received':True})).status,401)
  self.assertEqual((await client.post(path,headers=headers,json={'destination':'7','received':False})).status,400)
  self.assertEqual((await client.post('/api/deliveries/987/retry',headers=headers,json={'destination':'7'})).status,400)
  result=await client.post(path,headers=headers,json={'destination':'7','received':True})
  self.assertEqual(result.status,200)
  self.assertEqual(store.one('SELECT status FROM deliveries WHERE event=987')['status'],'confirmed')
  self.assertEqual((await client.post(path,headers=headers,json={'destination':'7','received':True})).status,400)
