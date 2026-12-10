import tempfile
import unittest
from pathlib import Path
from aiohttp.test_utils import TestClient,TestServer
from companion.desktop_entry import host_config
from companion.config import Config
from companion.model import Model
from companion.server import create_app

class SubscriptionTests(unittest.IsolatedAsyncioTestCase):
    async def test_transient_auth_and_provider_isolation(self):
        with tempfile.TemporaryDirectory() as home:
            cfg=host_config({'home':home,'key':'dot_live_fixture','model':'test-model','subscription_token':'dot_sub_fixture.signature'})
            model=Model(cfg)
            self.assertEqual(model.completion_headers(),{'X-Dot-Subscription':'dot_sub_fixture.signature'})
            self.assertIn('/dotpay/subscriptions/',model.completion_url())
            self.assertNotIn('dot_sub_',str(cfg.public()))
            cfg.save();self.assertNotIn('dot_sub_',cfg.path.read_text())
            cfg.data['base_url']='https://example.com/v1';cfg.data['api_key']=''
            self.assertEqual(model.subscription(),'')
            self.assertFalse(cfg.public()['connected'])
            cfg.data['base_url']='https://api.usedot.xyz/agent/v1';cfg.data['api_protocol']='responses'
            self.assertEqual(model.subscription(),'')
    async def test_host_auth_busy_validation_and_source_switch(self):
        with tempfile.TemporaryDirectory() as home:
            app=create_app(Config(home),desktop_secret='host-fixture')
            runtime=app['runtime'];client=TestClient(TestServer(app));await client.start_server()
            headers={'Authorization':'Bearer '+runtime.config.data['local_token'],'X-Dot-Desktop':'host-fixture'}
            path='/api/desktop/usage-source'
            try:
                self.assertNotEqual((await client.post(path,json={'subscription_token':'dot_sub_fixture'})).status,200)
                self.assertEqual((await client.post(path,headers={'Authorization':headers['Authorization']},json={})).status,403)
                for token in ['bad','dot_sub_bad\n',5]:
                    self.assertEqual((await client.post(path,headers=headers,json={'subscription_token':token})).status,400)
                runtime.running['fixture']=object()
                self.assertEqual((await client.post(path,headers=headers,json={'subscription_token':'dot_sub_fixture'})).status,409)
                runtime.running.clear()
                self.assertEqual((await client.post(path,headers=headers,json={'subscription_token':'dot_sub_fixture'})).status,200)
                self.assertEqual(Model(runtime.config).subscription(),'dot_sub_fixture')
                self.assertEqual((await client.post(path,headers=headers,json={'subscription_token':''})).status,200)
                self.assertEqual(Model(runtime.config).subscription(),'')
            finally:runtime.running.clear();await client.close()

class SubscriptionStreamingTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_stream_and_rejection_never_use_api_key(self):
        from aiohttp import web
        from companion.reliability import ModelError
        with tempfile.TemporaryDirectory() as home:
            config=host_config({'home':home,'key':'dot_live_should_not_be_sent','model':'fixture','subscription_token':'dot_sub_fixture.signature'})
            mode={'status':200};requests=[]
            async def handle(request):
                requests.append(request)
                self.assertEqual(request.headers.get('X-Dot-Subscription'),'dot_sub_fixture.signature')
                self.assertIsNone(request.headers.get('Authorization'))
                body=await request.json();self.assertEqual(body['model'],'fixture');self.assertTrue(body['stream'])
                if mode['status']!=200:return web.json_response({'error':{'type':'subscription_usage_exhausted'}},status=mode['status'])
                return web.Response(text='data: {"choices":[{"delta":{"content":"Plan reply"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',content_type='text/event-stream')
            app=web.Application();app.router.add_post('/complete',handle);server=TestServer(app);await server.start_server()
            try:
                model=Model(config);model.completion_url=lambda:str(server.make_url('/complete'))
                deltas=[]
                answer=await model.complete([{'role':'user','content':'Say hello'}],'fixture',emit=lambda kind,value:deltas.append(value))
                self.assertEqual(answer['content'],'Plan reply');self.assertTrue(deltas)
                for status in (401,402,403):
                    mode['status']=status;before=len(requests)
                    with self.assertRaises(ModelError) as failure:await model.complete([],'fixture')
                    self.assertTrue(failure.exception.code.startswith('subscription_'));self.assertEqual(len(requests),before+1)
                self.assertEqual(config.data['api_key'],'dot_live_should_not_be_sent')
            finally:await server.close()

if __name__=='__main__':unittest.main()
