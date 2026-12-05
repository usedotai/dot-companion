import asyncio
import copy
import json
from types import SimpleNamespace
import unittest
from aiohttp import web
from aiohttp.test_utils import TestServer
from companion.model import Model
from companion.native_protocols import anthropic_body, gemini_body, responses_body
from companion.reliability import ModelError

TOOL = {'type':'function','function':{'name':'read_file','description':'Read','parameters':{'type':'object','properties':{'path':{'type':'string'}},'required':['path']}}}
IMAGE = {'type':'image_url','image_url':{'url':'data:image/png;base64,YQ=='}}
CALL = {'id':'call_1','type':'function','function':{'name':'read_file','arguments':'{"path":"x"}'}}
HISTORY = [{'role':'system','content':'Be helpful'}, {'role':'user','content':[{'type':'text','text':'Read'},IMAGE]}, {'role':'assistant','content':None,'tool_calls':[CALL]}, {'role':'tool','tool_call_id':'call_1','content':'hello'}]


def client(protocol):
    return Model(SimpleNamespace(data={'base_url':'https://example.test/v1','api_protocol':protocol,'api_key':'fixture-only','model':'test','output_tokens':200}))


def anthropic_frames():
    return [{'type':'content_block_start','index':0,'content_block':{'type':'thinking','thinking':'','signature':''}},
            {'type':'content_block_delta','index':0,'delta':{'type':'thinking_delta','thinking':'Summary'}},
            {'type':'content_block_delta','index':0,'delta':{'type':'signature_delta','signature':'opaque'}},
            {'type':'content_block_start','index':1,'content_block':{'type':'text','text':''}},
            {'type':'content_block_delta','index':1,'delta':{'type':'text_delta','text':'Hello 🌿'}},
            {'type':'content_block_start','index':2,'content_block':{'type':'tool_use','id':'call_1','name':'read_file','input':{}}},
            {'type':'content_block_delta','index':2,'delta':{'type':'input_json_delta','partial_json':'{"path":'}},
            {'type':'content_block_delta','index':2,'delta':{'type':'input_json_delta','partial_json':'"x"}'}},
            {'type':'message_delta','delta':{'stop_reason':'tool_use'}}, {'type':'message_stop'}]


def gemini_frames():
    return [{'candidates':[{'content':{'parts':[{'text':'Summary','thought':True}]}}]},
            {'candidates':[{'content':{'parts':[{'text':'Hello 🌿'}]}}]},
            {'candidates':[{'content':{'parts':[{'functionCall':{'name':'read_file','args':{'path':'x'}},'thoughtSignature':'opaque'}]},'finishReason':'STOP'}]}]


def responses_frames():
    return [{'type':'response.reasoning_summary_text.delta','delta':'Summary'},
            {'type':'response.output_text.delta','delta':'Hello 🌿'},
            {'type':'response.completed','response':{'status':'completed','output':[
                {'type':'reasoning','id':'r1','summary':[{'type':'summary_text','text':'Summary'}],'encrypted_content':'opaque'},
                {'type':'message','id':'m1','role':'assistant','content':[{'type':'output_text','text':'Hello 🌿','annotations':[]}]},
                {'type':'function_call','id':'fc1','call_id':'call_1','name':'read_file','arguments':'{"path":"x"}'}]}}]


class ConversionTests(unittest.TestCase):
    def test_roundtrip_conversion_and_images(self):
        saved=copy.deepcopy(HISTORY)
        a=anthropic_body(client('anthropic'),HISTORY,'test',[TOOL])
        self.assertEqual(a['system'][0]['text'],'Be helpful')
        self.assertEqual(a['messages'][0]['content'][1]['source']['data'],'YQ==')
        self.assertEqual(a['messages'][-1]['content'][0]['tool_use_id'],'call_1')
        self.assertEqual(a['tools'][0]['input_schema'],TOOL['function']['parameters'])
        g=gemini_body(client('gemini'),HISTORY,'test',[TOOL])
        self.assertEqual(g['contents'][0]['parts'][1]['inlineData']['data'],'YQ==')
        self.assertEqual(g['contents'][-1]['parts'][0]['functionResponse']['name'],'read_file')
        r=responses_body(client('responses'),HISTORY,'test',[TOOL])
        self.assertFalse(r['store']);self.assertFalse(r['tools'][0]['strict'])
        self.assertEqual(r['input'][-1]['type'],'function_call_output')
        self.assertEqual(r['input'][1]['content'][1]['type'],'input_image')
        self.assertEqual(HISTORY,saved)
    def test_remote_gemini_image_rejected_without_fetch(self):
        messages=[{'role':'user','content':[{'type':'image_url','image_url':{'url':'https://example.test/image.png'}}]}]
        with self.assertRaises(ValueError):gemini_body(client('gemini'),messages,'test',None)
    def test_foreign_signature_never_replayed(self):
        c=client('anthropic');answer={'role':'assistant','content':'ok','_provider':{'protocol':'anthropic','model':'other','endpoint':c.base(),'content':[{'type':'thinking','thinking':'private','signature':'private'}]}}
        self.assertNotIn('private',json.dumps(anthropic_body(c,[answer],'test',None)))
        answer['_provider']['model']='test';answer['_provider']['endpoint']='https://different.test'
        self.assertNotIn('private',json.dumps(anthropic_body(c,[answer],'test',None)))


class NativeHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):self.servers=[];self.seen=[]
    async def asyncTearDown(self):
        for server in self.servers: await server.close()
    async def server(self,protocol,frames,status=200):
        async def handler(request):
            self.seen.append((dict(request.headers),await request.json(),request.path))
            if status!=200:return web.json_response({'error':{'message':'fixture secret detail'}},status=status)
            response=web.StreamResponse(headers={'Content-Type':'text/event-stream'});await response.prepare(request)
            wire=': ping\r\n\r\n'+''.join('event: test\r\ndata: '+json.dumps(x,ensure_ascii=False)+'\r\n\r\n' for x in frames)
            raw=wire.encode()
            for i in range(0,len(raw),7):await response.write(raw[i:i+7])
            await response.write_eof();return response
        app=web.Application();app.router.add_post('/{tail:.*}',handler)
        server=TestServer(app);await server.start_server();self.servers.append(server)
        model=client(protocol);model.config.data['base_url']=str(server.make_url('/')).rstrip('/')
        return model
    async def test_native_streams_and_followup_signatures(self):
        for protocol,frames,builder in [('anthropic',anthropic_frames(),anthropic_body),('gemini',gemini_frames(),gemini_body),('responses',responses_frames(),responses_body)]:
            with self.subTest(protocol=protocol):
                model=await self.server(protocol,frames);events=[]
                answer=await model.complete(HISTORY[:2],'test',[TOOL],lambda k,v:events.append((k,v)))
                self.assertEqual(answer['content'],'Hello 🌿');self.assertEqual(answer['reasoning_content'],'Summary')
                self.assertEqual(json.loads(answer['tool_calls'][0]['function']['arguments']),{'path':'x'})
                self.assertIn('assistant.delta',[x[0] for x in events]);self.assertIn('assistant.reasoning',[x[0] for x in events])
                follow=HISTORY[:2]+[answer,{'role':'tool','tool_call_id':answer['tool_calls'][0]['id'],'content':'contents'}]
                self.assertIn('opaque',json.dumps(builder(model,follow,'test',[TOOL])))
                await model.complete(follow,'test',[TOOL])
                self.assertNotIn('_provider',json.dumps(self.seen[-1][1]))
                headers=self.seen[-1][0]
                if protocol=='anthropic':self.assertEqual(headers['x-api-key'],'fixture-only');self.assertNotIn('Authorization',headers)
                if protocol=='gemini':self.assertEqual(headers['x-goog-api-key'],'fixture-only');self.assertNotIn('Authorization',headers)
    async def test_parallel_gemini_calls_keep_ids_and_signatures(self):
        parts=[{'functionCall':{'id':ident,'name':'read_file','args':{'path':ident}},'thoughtSignature':'sig-'+ident} for ident in ['a','b']]
        model=await self.server('gemini',[{'candidates':[{'content':{'parts':parts},'finishReason':'STOP'}]}])
        answer=await model.complete(HISTORY[:2],'test',[TOOL])
        messages=HISTORY[:2]+[answer]+[{'role':'tool','tool_call_id':ident,'content':'done'} for ident in ['a','b']]
        body=gemini_body(model,messages,'test',[TOOL])
        self.assertEqual(body['contents'][-2]['parts'],parts)
        self.assertEqual([p['functionResponse']['id'] for p in body['contents'][-1]['parts']],['a','b'])
    async def test_stream_error_cannot_trigger_rate_limit_retry(self):
        model=await self.server('anthropic',[{'type':'error','error':{'type':'rate_limit_error'}}])
        with self.assertRaises(ModelError) as error:await model.complete([],'test')
        self.assertEqual(error.exception.code,'stream');self.assertEqual(len(self.seen),1)
    async def test_foreign_metadata_removed_from_compatible_request(self):
        async def handler(request):
            body=await request.json();self.assertNotIn('_provider',json.dumps(body))
            return web.json_response({'choices':[{'message':{'role':'assistant','content':'ok'},'finish_reason':'stop'}]})
        app=web.Application();app.router.add_post('/chat/completions',handler);server=TestServer(app);await server.start_server();self.servers.append(server)
        model=client('chat_completions');model.config.data['base_url']=str(server.make_url('/')).rstrip('/')
        await model.complete([{'role':'assistant','content':'hi','_provider':{'content':['private-signature']}}],'test')
    async def test_interrupted_streams_do_not_replay(self):
        for protocol,frames in [('anthropic',anthropic_frames()[:-1]),('gemini',gemini_frames()[:-1]),('responses',responses_frames()[:-1])]:
            model=await self.server(protocol,frames);count=len(self.seen)
            with self.assertRaises(ModelError) as error:await model.complete(HISTORY[:2],'test')
            self.assertEqual(error.exception.code,'stream');self.assertEqual(len(self.seen),count+1)
    async def test_errors_are_classified_and_redacted(self):
        for status,code in [(401,'authentication'),(402,'credits'),(413,'context'),(500,'service')]:
            model=await self.server('anthropic',[],status)
            with self.assertRaises(ModelError) as error:await model.complete([],'test')
            self.assertEqual(error.exception.code,code);self.assertNotIn('fixture secret',str(error.exception))
    async def test_malformed_tool_not_executed(self):
        frames=responses_frames();frames[-1]['response']['output'][-1]['arguments']='{"broken":'
        model=await self.server('responses',frames)
        with self.assertRaises(ModelError):await model.complete([],'test')
    async def test_blocked_and_output_limit(self):
        for protocol,frames,code in [('gemini',[{'promptFeedback':{'blockReason':'SAFETY'}}],'blocked'),('gemini',[{'candidates':[{'finishReason':'MAX_TOKENS'}]}],'output_limit'),('responses',[{'type':'response.incomplete'}],'output_limit')]:
            model=await self.server(protocol,frames)
            with self.assertRaises(ModelError) as error:await model.complete([],'test')
            self.assertEqual(error.exception.code,code)
    async def test_discovery_uses_native_auth_and_context(self):
        async def catalog(request):
            self.assertEqual(request.headers.get('x-goog-api-key'),'fixture-only');self.assertNotIn('key',request.query)
            return web.json_response({'models':[{'name':'models/gemini-test','inputTokenLimit':32000,'supportedGenerationMethods':['generateContent']},{'name':'models/embed','supportedGenerationMethods':['embedContent']}]})
        app=web.Application();app.router.add_get('/models',catalog);server=TestServer(app);await server.start_server();self.servers.append(server)
        model=client('gemini');model.config.data['base_url']=str(server.make_url('/')).rstrip('/')
        self.assertEqual((await model.models())['data'][0]['id'],'gemini-test');self.assertEqual(model.context_limits['gemini-test'],32000)
    async def test_cancellation_not_replayed(self):
        from unittest.mock import patch
        async def wait(*args):await asyncio.sleep(10)
        model=client('gemini')
        with patch('companion.native_protocols.complete',side_effect=wait) as request:
            task=asyncio.create_task(model.complete([],'test'));await asyncio.sleep(.01);task.cancel()
            with self.assertRaises(asyncio.CancelledError):await task
            self.assertEqual(request.call_count,1)
