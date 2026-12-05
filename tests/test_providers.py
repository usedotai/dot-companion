import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient
from companion.config import Config
from companion.model import Model
from companion.ollama import messages_for_ollama
from companion.providers import model_configured
from companion.server import create_app
from companion.doctor import inspect


class ProviderConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_dot_default_is_optional_and_key_never_crosses_endpoint(self):
        self.config.update({'api_key':'dot-test-secret'})
        self.config.update({'base_url':'http://127.0.0.1:11434','api_protocol':'ollama','model':'local-model'})
        self.assertEqual(self.config.data['api_key'],'')
        self.assertTrue(self.config.public()['connected'])
        self.assertFalse(self.config.public()['api_key_saved'])
        self.assertEqual(Model(self.config).headers(),{})
        self.assertEqual(next(x for x in inspect(self.tmp.name)['checks'] if x['name']=='Model')['status'],'configured')
    def test_same_endpoint_keeps_key_and_new_endpoint_can_use_new_key(self):
        self.config.update({'api_key':'original'})
        self.config.update({'api_key':'','model':'another-model'})
        self.assertEqual(self.config.data['api_key'],'original')
        self.config.update({'base_url':'https://example.test/v1','model':'other','api_key':'new-key'})
        self.assertEqual(self.config.data['api_key'],'new-key')
    def test_remote_requires_key_and_tls(self):
        self.config.update({'base_url':'https://example.test/v1','model':'test'})
        self.assertFalse(self.config.public()['connected'])
        with self.assertRaisesRegex(ValueError,'HTTPS'):
            self.config.update({'base_url':'http://example.test/v1','model':'test'})
    def test_ipv6_local_and_url_validation(self):
        self.assertTrue(model_configured({'base_url':'http://[::1]:11434','model':'test'}))
        for url in ['https://key@example.test/v1','https://example.test/v1?key=secret','https://example.test/v1#secret']:
            with self.assertRaises(ValueError): self.config.update({'base_url':url,'model':'test'})
    def test_route_requires_model_and_draft_does_not_save(self):
        before=self.config.path.read_bytes()
        with self.assertRaises(ValueError): self.config.update({'base_url':'http://localhost:1234/v1'})
        self.config.proposed({'base_url':'http://localhost:1234/v1','model':'local'})
        self.assertEqual(self.config.path.read_bytes(),before)
    def test_tool_history_and_vision_conversion(self):
        messages=[{'role':'user','content':[{'type':'text','text':'Read this'},{'type':'image_url','image_url':{'url':'data:image/png;base64,YQ=='}}]},
                  {'role':'assistant','content':None,'reasoning_content':'thinking','tool_calls':[{'id':'one','type':'function','function':{'name':'read_file','arguments':'{"path":"x"}'}}]},
                  {'role':'tool','tool_call_id':'one','content':'hello'}]
        native=messages_for_ollama(messages)
        self.assertEqual(native[0]['images'],['YQ=='])
        self.assertEqual(native[1]['tool_calls'][0]['function']['arguments'],{'path':'x'})
        self.assertEqual(native[2]['tool_name'],'read_file')
        self.assertNotIn('images',messages[0])


class ProviderHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.config=Config(self.tmp.name);self.resources=[];self.seen=[]
    async def asyncTearDown(self):
        for resource in reversed(self.resources): await resource.close()
        self.tmp.cleanup()
    async def native(self, frames, capabilities=None):
        async def tags(request):
            self.assertNotIn('Authorization',request.headers)
            return web.json_response({'models':[{'name':'local-model'}]})
        async def show(request):
            return web.json_response({'capabilities':capabilities or ['tools','vision'],'model_info':{'test.context_length':32768}})
        async def chat(request):
            self.assertNotIn('Authorization',request.headers)
            self.seen.append(await request.json())
            response=web.StreamResponse(headers={'Content-Type':'application/x-ndjson'});await response.prepare(request)
            wire=''.join(json.dumps(f)+'\n' for f in frames).encode()
            for i in range(0,len(wire),11): await response.write(wire[i:i+11])
            await response.write_eof();return response
        app=web.Application();app.router.add_get('/api/tags',tags);app.router.add_post('/api/show',show);app.router.add_post('/api/chat',chat)
        server=TestServer(app);await server.start_server();self.resources.append(server)
        self.config.update({'base_url':str(server.make_url('/')).rstrip('/'),'api_protocol':'ollama','model':'local-model'})
        return Model(self.config)
    async def test_native_stream_tools_followup_and_images(self):
        model=await self.native([{'message':{'thinking':'Plan','content':'Hi '}}, {'message':{'content':'there','tool_calls':[{'function':{'index':0,'name':'read_file','arguments':{'path':'x'}}}]}},{'done':True,'done_reason':'stop'}])
        self.assertEqual((await model.models())['data'][0]['id'],'local-model')
        events=[];answer=await model.complete([{'role':'user','content':'Read x'}],'local-model',tools=[{'type':'function','function':{'name':'read_file'}}],emit=lambda k,v:events.append(k))
        self.assertEqual(answer['content'],'Hi there');self.assertEqual(answer['reasoning_content'],'Plan')
        self.assertIn('assistant.delta',events);self.assertEqual(len(answer['tool_calls']),1)
        call=answer['tool_calls'][0]
        await model.complete([answer,{'role':'tool','tool_call_id':call['id'],'content':'contents'}],'local-model')
        self.assertEqual(self.seen[-1]['messages'][-1]['tool_name'],'read_file')
        self.assertNotIn('dot_parameters',self.seen[-1])
        self.assertGreater(self.seen[-1]['options']['num_ctx'],0)
    async def test_truncation_not_retried(self):
        model=await self.native([{'message':{'content':'partial'}}])
        with self.assertRaisesRegex(ValueError,'completion marker'): await model.complete([],'local-model')
        self.assertEqual(len(self.seen),1)
    async def test_capability_failure_does_not_generate(self):
        model=await self.native([{'done':True}],['completion'])
        with self.assertRaisesRegex(ValueError,'cannot use tools'): await model.complete([],'local-model',tools=[{}])
        with self.assertRaisesRegex(ValueError,'cannot see images'):
            await model.complete([{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/png;base64,YQ=='}}]}],'local-model')
        self.assertEqual(self.seen,[])
    async def test_cancelled_native_stream_does_not_replay(self):
        model=await self.native([{'done':True}])
        from unittest.mock import patch
        async def wait(*args): await asyncio.sleep(10)
        with patch('companion.ollama.complete',side_effect=wait) as request:
            task=asyncio.create_task(model.complete([],'local-model'));await asyncio.sleep(.01);task.cancel()
            with self.assertRaises(asyncio.CancelledError):await task
            self.assertEqual(request.call_count,1)
    async def test_discovery_authenticated_and_draft_not_persisted(self):
        await self.native([{'done':True}]);target=self.config.data['base_url']
        self.config.update({'base_url':'https://api.usedot.xyz/agent/v1','api_protocol':'chat_completions','model':'dot-kimi-k2-6','api_key':'secret-fixture'})
        before=self.config.path.read_bytes()
        client=TestClient(TestServer(create_app(self.config)));await client.start_server();self.resources.append(client)
        headers={'Authorization':'Bearer '+self.config.data['local_token']}
        draft={'base_url':target,'api_protocol':'ollama','model':'discover','reasoning_effort':'default'}
        self.assertEqual((await client.post('/api/models/discover',json=draft)).status,401)
        response=await client.post('/api/models/discover',json=draft,headers=headers)
        self.assertEqual(response.status,200);self.assertEqual((await response.json())['data'][0]['id'],'local-model')
        self.assertEqual(self.config.path.read_bytes(),before)
        runtime=client.server.app['runtime'];room=runtime.store.room('test',str(Path(self.tmp.name)/'workspace'));task=runtime.store.task(room,'task','dot-kimi-k2-6')
        runtime.store.set_status(task,'paused')
        response=await client.post('/api/settings',json=draft,headers=headers)
        self.assertEqual(response.status,400);self.assertIn('pending tasks',(await response.json())['error'])
