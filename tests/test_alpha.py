import asyncio
import hashlib
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from aiohttp import web
from aiohttp.test_utils import TestServer
from companion.config import Config
from companion.connections import Connections
from companion.doctor import inspect
from companion.model import Model
from companion.reliability import RepeatGuard, ModelError, model_error
from companion.runtime import Runtime
from companion.store import Store
from companion.telegram import Telegram, DeliveryRejected
from companion.bridge import Bridge
import test_runtime as fixtures
from test_runtime import call


class StateTests(unittest.TestCase):
    def test_existing_database_backup_and_idempotent_migration(self):
        with tempfile.TemporaryDirectory() as home:
            path=Path(home)/'state.sqlite'
            with sqlite3.connect(path) as old:
                old.execute('CREATE TABLE legacy(value TEXT)');old.execute("INSERT INTO legacy VALUES('preserved')")
            store=Store(path)
            self.assertEqual(store.one('SELECT value FROM legacy')['value'],'preserved')
            backup=Path(home)/'backups/before-schema-3-from-0.sqlite'
            self.assertTrue(backup.exists())
            with sqlite3.connect(backup) as old:
                self.assertEqual(old.execute('PRAGMA user_version').fetchone()[0],0)
                self.assertEqual(old.execute('SELECT value FROM legacy').fetchone()[0],'preserved')
            digest=hashlib.sha256(backup.read_bytes()).hexdigest();store.close()
            store=Store(path);store.close()
            self.assertEqual(hashlib.sha256(backup.read_bytes()).hexdigest(),digest)

    def test_future_database_refused(self):
        with tempfile.TemporaryDirectory() as home:
            path=Path(home)/'state.sqlite'
            with sqlite3.connect(path) as db:db.execute('PRAGMA user_version=999')
            with self.assertRaisesRegex(ValueError,'newer'):Store(path)

    def test_doctor_does_not_create_home_or_leak_config(self):
        with tempfile.TemporaryDirectory() as home:
            root=Path(home)/'state'
            self.assertTrue(inspect(root));self.assertFalse(root.exists())
            cfg=Config(root);cfg.data['api_key']='fixture-private-key';cfg.save()
            before={p.name:p.read_bytes() for p in root.iterdir()}
            report=json.dumps(inspect(root));self.assertNotIn('fixture-private-key',report)
            self.assertEqual(before,{p.name:p.read_bytes() for p in root.iterdir()})

    def test_repeat_guard_and_observation_exemptions(self):
        guard=RepeatGuard()
        for i in range(5):guard.check('read_file',{'path':'x'})
        with self.assertRaisesRegex(ValueError,'repeated'):guard.check('read_file',{'path':'x'})
        guard.reset()
        for i in range(30):guard.check('computer',{'action':'observe'})
        guard.check('read_file',{'path':'y'})

    def test_error_classification_and_retry_after(self):
        for status,code in [(401,'authentication'),(402,'credits'),(413,'context'),(500,'service'),(400,'request')]:
            self.assertEqual(model_error(status).code,code)
        self.assertEqual(model_error(429,retry_after='4').retry_after,4)
        self.assertEqual(model_error(400,'context_length exceeded').code,'context')

    def test_repeat_guard_ignores_changing_observation_tokens(self):
        guard=RepeatGuard()
        for i in range(5):
            guard.check('computer',{'action':'click','parameters':{'x':10,'y':20,'expected_pid':123,'observation_id':str(i)}})
            guard.check('computer',{'action':'observe','parameters':{'expected_pid':123}})
        with self.assertRaises(ModelError):
            guard.check('computer',{'action':'click','parameters':{'x':10,'y':20,'expected_pid':123,'observation_id':'new'}})


class AlphaTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=fixtures.RuntimeTests.asyncSetUp
    asyncTearDown=fixtures.RuntimeTests.asyncTearDown
    wait=fixtures.RuntimeTests.wait

    async def test_forget_tombstone_and_explicit_restore(self):
        self.store.remember('user','food','vegetarian','user')
        row=self.store.one('SELECT * FROM memories')
        self.store.forget_memory(row['id'])
        self.assertFalse(self.store.search_memory(self.room,'vegetarian'))
        with self.assertRaisesRegex(ValueError,'forgotten'):self.store.remember('user','food','vegetarian','old-task')
        self.store.remember('user','food','vegan','user')
        self.assertTrue(self.store.search_memory(self.room,'vegan'))
        self.assertEqual(len(self.store.rows('SELECT * FROM memory_audit')),3)

    async def test_relevant_memory_precedes_recent_unrelated(self):
        self.store.remember('user','diet','vegetarian','user')
        for i in range(35):self.store.remember('user',str(i),'unrelated','user')
        self.model.replies=[{'role':'assistant','content':'Vegetarian options'}]
        ident=self.runtime.submit(self.room,'vegetarian meal');await self.wait(ident,{'done'})
        self.assertIn('vegetarian',self.model.seen[0][0]['content'])
        self.assertNotIn('"value":"unrelated"',self.model.seen[0][0]['content'])

    async def test_steer_skips_unstarted_batch_tail(self):
        (self.workspace/'one').write_text('one');(self.workspace/'two').write_text('two')
        batch=call('read_file',{'path':'one'});batch['tool_calls']+=call('read_file',{'path':'two'},'c2')['tool_calls']
        self.model.replies=[batch,{'role':'assistant','content':'Changed direction'}]
        original=self.runtime.tools.execute
        async def execute(name,args,task,room):
            result=await original(name,args,task,room)
            self.runtime.steer(task['id'],'Stop reading and answer now')
            return result
        self.runtime.tools.execute=execute
        ident=self.runtime.submit(self.room,'Read files');await self.wait(ident,{'done','failed'})
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?',(ident,))['status'],'done')
        self.assertEqual(len(self.store.rows('SELECT * FROM actions WHERE task=?',(ident,))),1)
        transcript=self.model.seen[-1]
        self.assertTrue(any(m.get('tool_call_id')=='c2' and 'Not executed' in m['content'] for m in transcript))

    async def test_disabled_tool_cannot_be_enabled_midtask(self):
        ident=self.runtime.submit(self.room,'Do nothing');self.runtime.cancel(ident)
        self.config.data['browser_enabled']=True
        task=self.store.one('SELECT * FROM tasks WHERE id=?',(ident,));room=self.store.one('SELECT * FROM rooms WHERE id=?',(self.room,))
        result=await self.runtime.call(task,room,call('browser',{'action':'inspect'})['tool_calls'][0])
        self.assertIn('not enabled',result['error'])

    async def test_child_inherits_restricted_tools(self):
        parent=self.runtime.submit(self.room,'Parent')
        self.config.data['browser_enabled']=True
        child=self.runtime.submit(self.room,'Child',parent=parent)
        self.assertNotIn('browser',json.loads(self.store.one('SELECT tools FROM task_policies WHERE task=?',(child,))['tools']))
        self.runtime.cancel(parent)
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?',(child,))['status'],'cancelled')

    async def test_model_context_limit_triggers_compaction(self):
        self.model.context_limits={self.config.data['model']:10000}
        for i in range(6):self.store.message(self.room,None,{'role':'user','content':'x'*1000})
        self.model.replies=[{'role':'assistant','content':'Preserved summary'}]
        await self.runtime.compact_if_needed(self.room)
        self.assertGreater(self.store.one('SELECT summary_until FROM rooms')['summary_until'],0)
        self.assertEqual(len(self.store.rows('SELECT * FROM messages')),6)

    async def test_connection_saved_is_not_tested_and_changes_invalidate(self):
        self.config.data['api_key']='fixture-key'
        manager=Connections(self.runtime,Telegram(self.runtime))
        self.assertEqual(manager.states()['model']['status'],'not_connected')
        self.assertEqual(len(self.model.seen),0)
        self.model.replies=[{'role':'assistant','content':'OK'}]
        self.assertEqual((await manager.check('model'))['status'],'connected')
        self.config.data['api_key']='different'
        self.assertEqual(manager.states()['model']['status'],'not_connected')

    async def test_connection_failure_is_redacted(self):
        self.config.data['api_key']='fixture-key'
        self.model.replies=[ValueError('bad fixture-key')]
        manager=Connections(self.runtime,Telegram(self.runtime))
        result=await manager.check('model')
        self.assertEqual(result['status'],'needs_attention');self.assertNotIn('fixture-key',result['error'])

    def channel(self):
        tg=Telegram(self.runtime);tg.api=AsyncMock(return_value={'message_id':17})
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)',('telegram:7','7',self.room,time.time()))
        return tg

    async def test_unknown_telegram_delivery_never_replayed(self):
        tg=self.channel();tg.api.side_effect=asyncio.TimeoutError()
        seq=self.store.event(self.room,None,'assistant.final',{'text':'Hello'})
        await tg.outbox();self.assertEqual(self.store.one('SELECT status FROM deliveries WHERE event=?',(seq,))['status'],'unknown')
        await tg.outbox();self.assertEqual(tg.api.call_count,1)
        restored=Telegram(self.runtime);restored.api=AsyncMock();await restored.outbox();restored.api.assert_not_awaited()

    async def test_confirmed_telegram_rejection_is_failed(self):
        tg=self.channel();tg.api.side_effect=DeliveryRejected('rejected')
        self.store.event(self.room,None,'assistant.final',{'text':'Hello'})
        await tg.outbox();self.assertEqual(self.store.one('SELECT status FROM deliveries')['status'],'failed')

    async def test_telegram_crash_receipt_becomes_unknown(self):
        tg=self.channel();seq=self.store.event(self.room,None,'assistant.final',{'text':'Hello'})
        self.store.run("INSERT INTO deliveries VALUES(?,?,'sending',NULL,NULL,?)",('7',seq,time.time()))
        tg=Telegram(self.runtime);tg.api=AsyncMock();await tg.outbox();tg.api.assert_not_awaited()
        self.assertEqual(self.store.one('SELECT status FROM deliveries')['status'],'unknown')

    async def test_per_destination_receipts_prevent_partial_duplicates(self):
        tg=self.channel();self.store.run('INSERT INTO channels VALUES(?,?,?,?)',('telegram:8','8',self.room,time.time()))
        tg.api.side_effect=[{'message_id':1},asyncio.TimeoutError()]
        self.store.event(self.room,None,'assistant.final',{'text':'Hello'})
        await tg.outbox();await tg.outbox()
        self.assertEqual(tg.api.call_count,2)
        self.assertEqual({r['status'] for r in self.store.rows('SELECT * FROM deliveries')},{'sent','unknown'})

    async def test_question_inline_choices_and_owner_check(self):
        tg=self.channel();ident=self.store.task(self.room,'Question','test');self.store.set_status(ident,'waiting')
        action=self.store.action(ident,'q','ask_user',{'question':'Format?','options':['Short','Long']},True)
        self.store.event(self.room,ident,'question',{**action,'args':{'question':'Format?','options':['Short','Long']}})
        await tg.outbox();payload=tg.api.call_args.args[1]
        callback=payload['reply_markup']['inline_keyboard'][0][0]['callback_data']
        def update(user):return {'callback_query':{'id':'x','from':{'id':user},'data':callback,'message':{'message_id':17,'chat':{'id':7,'type':'private'}}}}
        await tg.handle(update(8));self.assertEqual(self.store.one('SELECT status FROM actions')['status'],'pending')
        await tg.handle(update(7));self.assertEqual(json.loads(self.store.one('SELECT result FROM actions')['result'])['answer'],'Short')

    async def test_search_cache_isolated_by_model_and_key(self):
        self.config.data['api_key']='fixture'
        self.model.search=AsyncMock(return_value={'untrusted_results':[{'url':'https://example.com','title':'Example'}]})
        search=self.runtime.tools.search
        self.assertFalse((await search.query('cats','one'))['cached'])
        self.assertTrue((await search.query('cats','one'))['cached'])
        self.config.data['api_key']='other';await search.query('cats','one');await search.query('cats','two')
        self.assertEqual(self.model.search.await_count,3)

    async def test_search_public_remote_requires_tls(self):
        self.config.data['search_url']='http://example.com'
        with self.assertRaisesRegex(ValueError,'HTTPS'):await self.runtime.tools.search.query('cats','one')

    async def test_bridge_invalid_payloads_do_not_call_runtime(self):
        bridge=Bridge(self.config.home,8734);bridge.api=AsyncMock()
        self.assertEqual((await bridge.request([]))['error']['code'],-32600)
        self.assertEqual((await bridge.request({'id':1,'method':'tools/list','params':[]}))['error']['code'],-32602)
        result=await bridge.request({'id':2,'method':'tools/call','params':{'name':'companion_task','arguments':{'room':self.room,'prompt':None}}})
        self.assertTrue(result['result']['isError']);bridge.api.assert_not_awaited()

    async def test_rate_limit_retries_but_credit_errors_do_not(self):
        model=Model(self.config)
        model._complete_once=AsyncMock(side_effect=[model_error(429,retry_after='0'),{'content':'OK'}])
        with patch('companion.model.asyncio.sleep',new=AsyncMock()):result=await model.complete([], 'test')
        self.assertEqual(result['content'],'OK');self.assertEqual(model._complete_once.await_count,2)
        model._complete_once=AsyncMock(side_effect=model_error(402))
        with self.assertRaises(ModelError):await model.complete([],'test')
        self.assertEqual(model._complete_once.await_count,1)

    async def test_ambiguous_transport_is_not_retried(self):
        model=Model(self.config);model._complete_once=AsyncMock(side_effect=asyncio.TimeoutError())
        with self.assertRaisesRegex(ValueError,'too long'):await model.complete([],'test')
        self.assertEqual(model._complete_once.await_count,1)

    async def test_browser_handoff_pauses_before_next_action(self):
        self.config.data['browser_enabled']=True
        batch=call('browser',{'action':'handoff'})
        batch['tool_calls']+=call('read_file',{'path':'never'},'tail')['tool_calls']
        self.model.replies=[batch]
        self.runtime.tools.execute=AsyncMock(return_value={'needs_user':True})
        ident=self.runtime.submit(self.room,'Log in')
        await self.wait(ident,{'waiting'})
        action=self.store.one("SELECT * FROM actions WHERE task=?",(ident,))
        self.store.approve(action['id'],True,action['fingerprint'])
        await self.wait(ident,{'paused'})
        self.assertEqual(self.runtime.tools.execute.await_count,1)
        self.assertEqual(len(self.store.rows('SELECT * FROM actions WHERE task=?',(ident,))),1)

    async def test_search_provider_payload_validation_and_cancellation(self):
        async def handler(request):
            if request.query['q']=='invalid':return web.json_response({'results':{}})
            if request.query['q']=='large':return web.Response(body=b'x'*1000001)
            return web.json_response({'results':[{'url':'https://example.com','title':'Example','content':'Description'}, {'url':'javascript:alert(1)'}]})
        app=web.Application();app.router.add_get('/search',handler)
        async with TestServer(app) as server:
            self.config.data['search_url']=str(server.make_url('/')).rstrip('/')
            result=await self.runtime.tools.search.query('valid','test')
            self.assertEqual(result['untrusted_results'],[{'url':'https://example.com','title':'Example','snippet':'Description'}])
            for query in ['invalid','large']:
                with self.assertRaises(ValueError):await self.runtime.tools.search.query(query,'test')
        self.config.data['search_url']=''
        self.model.search=AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):await self.runtime.tools.search.query('cancel','test')

    async def test_failed_restore_does_not_remove_forget_tombstone(self):
        self.store.remember('user','diet','old','user')
        self.store.forget_memory(self.store.one('SELECT id FROM memories')['id'])
        with self.assertRaises(ValueError):self.store.remember('user','diet','x'*5000,'user')
        with self.assertRaisesRegex(ValueError,'forgotten'):self.store.remember('user','diet','old','task')

    async def test_send_accepted_but_receipt_write_fails_is_not_replayed(self):
        tg=self.channel();seq=self.store.event(self.room,None,'assistant.final',{'text':'Hello'})
        original=self.store.run
        def fail_receipt(sql,args=()):
            if "SET status='sent'" in sql:raise sqlite3.OperationalError('fixture disk failure')
            return original(sql,args)
        self.store.run=fail_receipt
        with self.assertRaises(sqlite3.OperationalError):await tg.outbox()
        self.store.run=original
        restored=Telegram(self.runtime);restored.api=AsyncMock();await restored.outbox()
        restored.api.assert_not_awaited()
        self.assertEqual(self.store.one('SELECT status FROM deliveries WHERE event=?',(seq,))['status'],'unknown')

    async def test_permission_lifecycle_keeps_stale_distinct_from_denied(self):
        tools=self.runtime.tools
        async def native_fixture(request):
            return json.loads((await tools.process([], str(self.config.home), json.dumps(request)))["output"])
        tools.native_request = native_fixture
        def response(state):return {'exit_code':0,'output':json.dumps({'ready':False,'permission_states':{'screen':state,'accessibility':'granted'}})}
        tools.process=AsyncMock(return_value=response('not_determined'))
        self.assertEqual((await tools.computer_status())['permission_states']['screen'],'not_determined')
        self.assertEqual((await tools.computer_status('screen'))['permission_states']['screen'],'denied')
        tools.process.return_value=response('stale_grant')
        self.assertEqual((await tools.computer_status())['permission_states']['screen'],'stale_grant')
        tools.process.return_value=response('restart_required')
        self.assertEqual((await tools.computer_status())['permission_states']['screen'],'restart_required')

    async def test_browser_missing_dependency_check_is_clear(self):
        self.config.data['browser_enabled']=True
        self.runtime.tools.browser_status=lambda:{'available':False,'message':'Install Google Chrome'}
        manager=Connections(self.runtime,Telegram(self.runtime))
        result=await manager.check('browser')
        self.assertEqual(result['status'],'needs_attention');self.assertEqual(result['error'],'Install Google Chrome')

    async def test_search_reads_fragmented_json_to_completion(self):
        async def handler(request):
            response=web.StreamResponse(headers={'Content-Type':'application/json'})
            await response.prepare(request)
            await response.write(b'{"results":[')
            await asyncio.sleep(.02)
            await response.write(b'{"url":"https://example.com","title":"Example"},{"url":"http://[invalid"}]}')
            await response.write_eof();return response
        app=web.Application();app.router.add_get('/search',handler)
        async with TestServer(app) as server:
            self.config.data['search_url']=str(server.make_url('/')).rstrip('/')
            result=await self.runtime.tools.search.query('fragmented','test')
            self.assertEqual(len(result['untrusted_results']),1)
