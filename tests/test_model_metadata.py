import asyncio
import unittest
from aiohttp import web
from aiohttp.test_utils import TestServer
from types import SimpleNamespace
from companion.model_metadata import MetadataCache
from companion import ollama


class CacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_coalesces_and_returns_independent_values(self):
        cache = MetadataCache(); calls = []
        async def load():
            calls.append(1); await asyncio.sleep(.01); return {'capabilities':['tools']}
        key = cache.key('https://host.test', 'ollama', 'secret', 'a')
        results = await asyncio.gather(*(cache.get(key, load) for _ in range(10)))
        self.assertEqual(len(calls), 1)
        results[0]['capabilities'].clear()
        self.assertEqual((await cache.get(key, load))['capabilities'], ['tools'])
        self.assertNotIn('secret', repr(cache.entries))

    async def test_scope_ttl_and_capacity(self):
        now = [0]; cache = MetadataCache(ttl=10,capacity=2,clock=lambda:now[0]); calls=[]
        async def load(): calls.append(1); return {'context':100}
        keys = [cache.key(base,proto,key,model) for base,proto,key,model in [
            ('https://one','ollama','a','m'), ('https://two','ollama','a','m'),
            ('https://one','ollama','b','m'), ('https://one','other','a','m'),
            ('https://one','ollama','a','n')]]
        self.assertEqual(len(set(keys)), 5)
        for key in keys: await cache.get(key, load)
        self.assertEqual(len(cache.entries), 2)
        now[0] = 11
        await cache.get(keys[-1], load)
        self.assertEqual(len(calls), 6)

    async def test_cancelled_waiter_and_invalidated_inflight(self):
        cache=MetadataCache(); gate=asyncio.Event(); calls=[]
        key=cache.key('http://localhost','ollama','','m')
        async def load(): calls.append(1); await gate.wait(); return {'value':len(calls)}
        first=asyncio.create_task(cache.get(key,load)); await asyncio.sleep(0)
        second=asyncio.create_task(cache.get(key,load)); await asyncio.sleep(0)
        first.cancel()
        with self.assertRaises(asyncio.CancelledError): await first
        cache.invalidate(key[0]); gate.set()
        self.assertEqual(await second, {'value':1})
        self.assertNotIn(key,cache.entries)
        await cache.get(key,load); self.assertEqual(len(calls),2)

    async def test_errors_not_cached_and_pending_bounded(self):
        cache=MetadataCache(capacity=1); gate=asyncio.Event()
        async def wait(): await gate.wait(); return {}
        pending=asyncio.create_task(cache.get(('route','a'),wait)); await asyncio.sleep(0)
        with self.assertRaisesRegex(ValueError,'busy'): await cache.get(('route','b'),wait)
        gate.set(); await pending
        async def fail(): raise ValueError('failed')
        for _ in range(2):
            with self.assertRaisesRegex(ValueError,'failed'): await cache.get(('route','b'),fail)
        self.assertNotIn(('route','b'),cache.entries)


class MetadataHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_show_cached_refresh_on_discovery_and_credential_isolation(self):
        calls=[]
        async def show(request):
            calls.append((await request.json(),request.headers.get('Authorization')))
            return web.json_response({'capabilities':['tools'],'model_info':{'llama.context_length':32768,'secret':'do not cache'},'template':'private template'})
        async def tags(request): return web.json_response({'models':[{'name':'m'}]})
        app=web.Application();app.router.add_post('/api/show',show);app.router.add_get('/api/tags',tags)
        server=TestServer(app);await server.start_server()
        key=['Bearer a']; client=SimpleNamespace(base=lambda:str(server.make_url('')).rstrip('/'),headers=lambda:{'Authorization':key[0]})
        try:
            first=await ollama.metadata(client,'m'); await ollama.metadata(client,'m')
            self.assertEqual(len(calls),1)
            self.assertNotIn('template',first);self.assertNotIn('secret',first['model_info'])
            key[0]='Bearer b';await ollama.metadata(client,'m');self.assertEqual(len(calls),2)
            await ollama.models(client);await ollama.metadata(client,'m');self.assertEqual(len(calls),3)
        finally: await server.close()

class ReasoningTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_advertised_levels_reach_request_and_persist(self):
        import tempfile
        import json
        from companion.config import Config
        from companion.model import Model
        from companion.provider_profiles import save_current, activate
        received=[]; calls=[]
        async def catalog(request):
            calls.append(1)
            return web.json_response({'data':[{'id':'m','supported_reasoning_efforts':['low','high'],'supported_parameters':['reasoning']}]})
        async def completion(request):
            received.append(await request.json())
            data={'choices':[{'delta':{'content':'Hello'},'finish_reason':None}]}
            finish={'choices':[{'delta':{},'finish_reason':'stop'}]}
            return web.Response(text='data: '+json.dumps(data)+'\n\ndata: '+json.dumps(finish)+'\n\ndata: [DONE]\n\n',content_type='text/event-stream')
        app=web.Application();app.router.add_get('/models',catalog);app.router.add_post('/chat/completions',completion)
        server=TestServer(app);await server.start_server()
        try:
            with tempfile.TemporaryDirectory() as temp:
                config=Config(temp)
                config.update({'base_url':str(server.make_url('')).rstrip('/'),'model':'m','reasoning_effort':'high'})
                ident=save_current(config,'Test reasoning')
                config.update({'reasoning_effort':'default'});activate(config,ident)
                self.assertEqual(Config(temp).data['reasoning_effort'],'high')
                model=Model(config)
                await model.complete([{'role':'user','content':'Hi'}],'m')
                await model.complete([{'role':'user','content':'Hi'}],'m')
                self.assertEqual(len(calls),1)
                self.assertEqual(received[0]['reasoning'],{'effort':'high'})
                self.assertNotIn('reasoning_effort',received[0])
                config.update({'reasoning_effort':'medium'})
                with self.assertRaisesRegex(ValueError,'not advertised'): await model.complete([],'m')
                self.assertEqual(len(received),2)
                config.update({'model':'other'})
                self.assertEqual(config.data['reasoning_effort'],'default')
                with self.assertRaisesRegex(ValueError,'API format'):
                    config.update({'api_protocol':'ollama','model':'m','reasoning_effort':'high'})
        finally: await server.close()

    async def test_defaults_do_not_invent_metadata_capabilities(self):
        from companion.reasoning import advertised, parameters
        self.assertEqual(advertised({'supported_parameters':['reasoning']}),[])
        self.assertEqual(advertised({'reasoning_efforts':['low','imaginary','high']}),['low','high'])
        with self.assertRaises(ValueError): parameters({'reasoning_efforts':['low']},'ultra')
        self.assertEqual(parameters({'reasoning_efforts':['low']},'low'),{'reasoning_effort':'low'})
