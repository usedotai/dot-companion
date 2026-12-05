import asyncio
import json
import tempfile
import unittest
from aiohttp import web
from aiohttp.test_utils import TestServer
from companion.config import Config
from companion.model import Model


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config(self.tmp.name)
        self.config.data['api_key'] = 'fixture'
        self.servers = []

    async def asyncTearDown(self):
        for server in self.servers: await server.close()
        self.tmp.cleanup()

    async def client(self, handler):
        app = web.Application(); app.router.add_post('/chat/completions', handler)
        server = TestServer(app); await server.start_server(); self.servers.append(server)
        model = Model(self.config); model.base = lambda: str(server.make_url('')).rstrip('/')
        return model

    async def test_delta_delivered_before_response_finishes(self):
        seen = asyncio.Event()
        async def handler(request):
            body = await request.json()
            self.assertEqual(body['dot_parameters']['desktop_agent_stream'], 'v1')
            r = web.StreamResponse(headers={'Content-Type':'text/event-stream'})
            await r.prepare(request)
            await r.write(b'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n')
            await asyncio.wait_for(seen.wait(), 2)
            await r.write(b'data: {"choices":[{"delta":{"content":"there"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
            return r
        model = await self.client(handler); deltas = []
        def emit(kind, value):
            deltas.append(value['text']); seen.set()
        answer = await model.complete([], 'fixture', [{'type':'function','function':{'name':'computer'}}], emit)
        self.assertEqual(deltas, ['Hello ', 'there'])
        self.assertEqual(answer['content'], 'Hello there')

    async def test_tool_fragments_require_stream_completion_before_execution(self):
        async def handler(request):
            frames = [
                {'choices':[{'delta':{'tool_calls':[{'index':0,'id':'call-one','function':{'name':'computer','arguments':'{"action":'}}]}}]},
                {'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'arguments':'"screenshot"}'}}]},'finish_reason':'tool_calls'}]},
            ]
            wire = ''.join('data: '+json.dumps(f)+'\n\n' for f in frames)
            if self.done: wire += 'data: [DONE]\n\n'
            return web.Response(text=wire, content_type='text/event-stream')
        model = await self.client(handler); self.done = False
        with self.assertRaisesRegex(ValueError, 'completion marker'): await model.complete([], 'fixture')
        self.done = True
        answer = await model.complete([], 'fixture')
        self.assertEqual(answer['tool_calls'][0]['function'], {'name':'computer','arguments':'{"action":"screenshot"}'})
