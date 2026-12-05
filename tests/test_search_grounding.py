import json
import tempfile
import unittest
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestServer
from companion.config import Config
from companion.model import Model, session_messages
from companion.runtime import Runtime
from companion.store import Store


class SearchGroundingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.temp.name))
        self.config.data['api_key'] = 'fixture'
        self.requests = []
        self.citations = [{'index': 1, 'title': 'Official menu', 'url': 'https://example.com/menu'}]
        async def handler(request):
            body = await request.json(); self.requests.append(body)
            if body.get('stream'):
                events = [{'choices': [{'delta': {'content': 'Done'}, 'finish_reason': 'stop'}]}]
                return web.Response(text=''.join('data: '+json.dumps(x)+'\n\n' for x in events)+'data: [DONE]\n\n',content_type='text/event-stream')
            return web.json_response({'choices':[{'message':{'content':'Summary [1]'}}], 'dot_parameters':{'web_search_citations':self.citations}})
        app = web.Application(); app.router.add_post('/chat/completions',handler)
        self.server = TestServer(app); await self.server.start_server()
        self.model = Model(self.config); self.model.base = lambda: str(self.server.make_url('')).rstrip('/')

    async def asyncTearDown(self):
        await self.server.close(); self.temp.cleanup()

    async def test_agent_pass_disables_hidden_search(self):
        result = await self.model.complete([{'role':'user','content':'hello'}], 'fixture')
        self.assertEqual(result['content'],'Done')
        self.assertEqual(self.requests[0]['dot_parameters'], {'enable_web_search':'off','enable_web_scraping':False})

    async def test_session_preferences_survive_route_without_claiming_system_authority(self):
        messages=[{'role':'system','content':'Be concise.'},{'role':'user','content':'Hello'}]
        await self.model.complete(messages,'fixture')
        sent=self.requests[0]['messages']
        self.assertEqual(sent[0]['role'],'user')
        self.assertIn('user-level preferences',sent[0]['content'])
        self.assertIn('Be concise.',sent[0]['content'])
        self.assertEqual(sent[1],messages[1])
        self.assertEqual(messages[0]['role'],'system')

    async def test_session_settings_stay_near_current_turn_without_splitting_tools(self):
        transcript=[{'role':'system','content':'Today is current.'},{'role':'user','content':'Old task'},
                    {'role':'assistant','tool_calls':[{'id':'one'}],'content':None},
                    {'role':'tool','tool_call_id':'one','content':'old result'},
                    {'role':'user','content':'Current task'},{'role':'assistant','content':'Progress'}]
        sent=session_messages(transcript)
        self.assertEqual(sent[2]['role'],'tool')
        self.assertIn('Today is current.',sent[3]['content'])
        self.assertEqual(sent[4]['content'],'Current task')
        self.assertEqual(sent[-1]['content'],'Progress')

    async def test_other_endpoints_do_not_receive_dot_extensions(self):
        self.config.data['base_url']='https://example.com/v1'
        await self.model.complete([{'role':'user','content':'hello'}],'fixture',tools=[{'type':'function','function':{'name':'computer'}}])
        self.assertNotIn('dot_parameters', self.requests[0])

    async def test_dot_tools_request_real_agent_stream(self):
        await self.model.complete([{'role':'user','content':'hello'}],'fixture',
                                  tools=[{'type':'function','function':{'name':'computer'}}])
        self.assertEqual(self.requests[0]['dot_parameters']['desktop_agent_stream'],'v1')
        self.assertTrue(self.requests[0]['stream'])

    async def test_search_retains_verified_metadata_not_numbered_text_alone(self):
        result = await self.model.search('Where to eat?', 'chosen-model')
        self.assertEqual(result['untrusted_results'][0]['url'],'https://example.com/menu')
        self.assertEqual(result['untrusted_summary'],'Summary [1]')
        body = self.requests[0]
        self.assertEqual(body['model'],'chosen-model')
        self.assertFalse(body['stream'])
        self.assertEqual(body['dot_parameters']['enable_web_search'],'on')
        self.assertNotIn('tools',body)

    async def test_missing_sources_is_not_presented_as_success(self):
        self.citations=[]
        with self.assertRaisesRegex(ValueError,'no search sources'):
            await self.model.search('test','fixture')

    async def test_unsafe_source_links_filtered(self):
        self.citations += [{'url':'javascript:alert(1)'},{'url':'https://user:secret@example.com/'},{'url':None},'bad']
        result = await self.model.search('test','fixture')
        self.assertEqual(len(result['untrusted_results']),1)

    async def test_connected_dot_exposes_search_without_external_key(self):
        store=Store(Path(self.temp.name)/'state.sqlite')
        runtime=Runtime(self.config,store)
        try:
            self.assertIn('web_search',{t['function']['name'] for t in runtime.available_tools()})
            self.config.data['api_key']=''
            self.assertNotIn('web_search',{t['function']['name'] for t in runtime.available_tools()})
        finally:
            store.close()
