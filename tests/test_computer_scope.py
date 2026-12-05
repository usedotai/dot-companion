import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from companion.config import Config
from companion.store import Store
from companion.runtime import Runtime
from companion.computer_scope import ComputerGrants

class ComputerScopeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.temp.name)/'state')
        self.config.data.update(computer_enabled=True, computer_command=[])
        self.store = Store(self.config.home/'state.sqlite')
        self.runtime = Runtime(self.config, self.store, None)
        async def native_fixture(request):
         return json.loads((await self.runtime.tools.process([], str(self.config.home), json.dumps(request)))["output"])
        self.runtime.tools.native_request = native_fixture
        self.scope = self.runtime.computer_grants
        self.room_id = self.store.room('Test', self.temp.name)
        self.room = self.store.one('SELECT * FROM rooms WHERE id=?',(self.room_id,))
        ident = self.store.task(self.room_id,'test','test')
        self.store.set_status(ident,'waiting')
        self.task = self.store.one('SELECT * FROM tasks WHERE id=?',(ident,))
        self.native = {'name':'Calculator','bundle_id':'com.apple.calculator','pid':123,'launch_time':456.0}
        self.runtime.tools.computer_identity = AsyncMock(side_effect=lambda p:dict(self.native))
        self.platform = patch('companion.computer_scope.sys.platform','darwin');self.platform.start()
    async def asyncTearDown(self):
        await self.runtime.close();self.store.close();self.platform.stop();self.temp.cleanup()
    async def approve(self,args=None,ident='one'):
        args=args or {'action':'open_app','parameters':{'bundle_id':'com.apple.calculator'}}
        a=self.store.action(self.task['id'],ident,'computer',args,True)
        await self.scope.offer(a,args)
        await self.scope.approve(a['id'],True,a['fingerprint'],'task_app')
        return a,args
    async def test_offer_uses_native_identity_not_model_label(self):
        a,args=await self.approve()
        self.assertEqual(self.scope.enrich(a)['computer_scope']['label'],'Calculator')
        self.assertEqual(self.scope.enrich(a)['computer_scope']['kind'],'task_app')
        self.assertEqual(self.scope.grant_for(self.task['id'],args)['pid'],123)
    async def test_stale_input_is_rejected_before_permission_prompt(self):
        self.runtime.tools.execute = AsyncMock()
        call = {'id':'stale','function':{'name':'computer','arguments':json.dumps({
            'action':'click','parameters':{'expected_pid':123,'observation_id':'old','x':10,'y':20}})}}
        result = await self.runtime.call(self.task,self.room,call)
        self.assertEqual(result['code'],'observation_required')
        self.assertIs(result['performed'],False)
        self.assertFalse(self.store.rows("SELECT * FROM events WHERE kind='approval'"))
        self.runtime.tools.execute.assert_not_awaited()
        self.assertFalse(self.scope.offers)

    async def test_incomplete_app_observation_never_prompts_or_runs(self):
        self.runtime.tools.execute = AsyncMock()
        for action in ('observe', 'screenshot', 'accessibility'):
            call={'id':action,'function':{'name':'computer','arguments':json.dumps({
                'action':action,'parameters':{'bundle_id':'com.apple.calculator'}})}}
            result=await self.runtime.call(self.task,self.room,call)
            self.assertEqual(result['code'],'observation_required')
        self.assertFalse(self.store.rows("SELECT * FROM events WHERE kind='approval'"))
        self.runtime.tools.execute.assert_not_awaited()

    async def test_changed_installation_rejected_when_pinning(self):
        self.native['app_path']='/Applications/Calculator.app'
        _,args=await self.approve()
        with self.assertRaisesRegex(ValueError,'path changed'):
            self.scope.pin_opened(self.task['id'],args,{'opened':{**self.native,'app_path':'/tmp/Calculator.app'}})
        self.assertFalse(self.scope.grants)
    async def test_completed_input_is_not_replayed_when_observation_expired(self):
        args={'action':'click','parameters':{'expected_pid':123,'observation_id':'old','x':10,'y':20}}
        action=self.store.action(self.task['id'],'completed','computer',args,False)
        self.store.run("UPDATE actions SET status='done',result=? WHERE id=?",(json.dumps({'performed':'click'}),action['id']))
        self.runtime.tools.execute=AsyncMock()
        result=await self.runtime.call(self.task,self.room,{'id':'completed','function':{'name':'computer','arguments':json.dumps(args)}})
        self.assertEqual(result,{'performed':'click'})
        self.runtime.tools.execute.assert_not_awaited()
    async def test_other_task_app_and_inventory_never_inherit_grant(self):
        a,args=await self.approve()
        for task,args in [('other',args),(self.task['id'],{'action':'open_app','parameters':{'bundle_id':'other'}}),(self.task['id'],{'action':'apps'}),(self.task['id'],{'action':'click','parameters':{'expected_pid':124}}),(self.task['id'],{'action':'click','parameters':{'expected_pid':True}})]:
            self.assertIsNone(self.scope.grant_for(task,args))
        self.assertIsNotNone(self.scope.grant_for(self.task['id'],{'action':'click','parameters':{'expected_pid':123}}))
    async def test_restart_between_offer_and_accept_rejected(self):
        args={'action':'screenshot','parameters':{'expected_pid':123}}
        a=self.store.action(self.task['id'],'x','computer',args,True)
        await self.scope.offer(a,args);self.native['launch_time']=999
        with self.assertRaisesRegex(ValueError,'restarted'):await self.scope.approve(a['id'],True,a['fingerprint'],'task_app')
        self.assertFalse(self.scope.grants)
    async def test_custom_executor_has_no_scope_offer(self):
        self.config.data['computer_command']=['custom']
        args={'action':'open_app','parameters':{'bundle_id':'com.apple.calculator'}}
        a=self.store.action(self.task['id'],'x','computer',args,True)
        offered=await self.scope.offer(a,args)
        self.assertNotIn('computer_scope',offered)
        self.runtime.tools.computer_identity.assert_not_awaited()
        with self.assertRaises(ValueError):await self.scope.approve(a['id'],True,a['fingerprint'],'task_app')
    async def test_fingerprint_mismatch_cannot_create_grant(self):
        args={'action':'open_app','parameters':{'bundle_id':'com.apple.calculator'}}
        a=self.store.action(self.task['id'],'x','computer',args,True)
        await self.scope.offer(a,args)
        with self.assertRaises(ValueError):await self.scope.approve(a['id'],True,'bad','task_app')
        self.assertFalse(self.scope.grants)
    async def test_open_app_pins_started_process(self):
        self.native.update(pid=None,launch_time=None)
        a,args=await self.approve()
        self.scope.pin_opened(self.task['id'],args,{'opened':{'bundle_id':'com.apple.calculator','pid':456,'launch_time':789}})
        self.assertEqual(self.scope.grant_for(self.task['id'],args)['pid'],456)
        with self.assertRaises(ValueError):self.scope.pin_opened(self.task['id'],args,{'opened':{'bundle_id':'com.apple.calculator','pid':456,'launch_time':999}})
        self.assertFalse(self.scope.grants)
    async def test_cancel_and_restart_clear_grants(self):
        a,args=await self.approve()
        self.assertFalse(ComputerGrants(self.runtime).grants)
        self.runtime.cancel(self.task['id']);self.assertFalse(self.scope.grants);self.assertFalse(self.scope.offers)
    async def test_decline_clears_previous_task_scope(self):
        await self.approve()
        args={'action':'open_app','parameters':{'bundle_id':'other'}}
        a=self.store.action(self.task['id'],'two','computer',args,True)
        await self.scope.approve(a['id'],False,a['fingerprint'])
        self.assertFalse(self.scope.grants)
    async def test_trusted_scope_injected_and_native_error_revokes(self):
        await self.approve()
        args={'action':'screenshot','parameters':{'expected_pid':123,'restore_target':True,'_app_scope':{'bundle_id':'evil'}}}
        async def fake_process(command,cwd,payload):
            sent=json.loads(payload)
            self.assertEqual(sent['app_scope']['bundle_id'],'com.apple.calculator')
            return {'exit_code':0,'output':'{"error":"restarted"}'}
        self.runtime.tools.process=AsyncMock(side_effect=fake_process)
        result=await self.runtime.tools.execute('computer',args,self.task,self.room)
        self.assertIn('error',result);self.assertFalse(self.scope.grants)
    async def test_grant_revoked_while_waiting_for_executor_lock(self):
        await self.approve()
        self.runtime.tools.process=AsyncMock()
        await self.runtime.tools.computer_lock.acquire()
        pending=asyncio.create_task(self.runtime.tools.execute('computer',{'action':'click','parameters':{'expected_pid':123}},self.task,self.room))
        await asyncio.sleep(.01);self.scope.revoke_all();self.runtime.tools.computer_lock.release()
        with self.assertRaisesRegex(ValueError,'access ended'):await pending
        self.runtime.tools.process.assert_not_awaited()
    async def test_status_does_not_create_approval(self):
        self.runtime.tools.process=AsyncMock(return_value={'exit_code':0,'output':'{"ready":true}'})
        result=await self.runtime.call(self.task,self.room,{'id':'status','function':{'name':'computer','arguments':'{"action":"status"}'}})
        self.assertTrue(result['ready'])
        self.assertFalse(self.store.rows("SELECT * FROM actions WHERE status='pending'"))
    async def test_restart_autoapproved_action_needs_new_approval(self):
        a,args=await self.approve()
        self.scope.revoke_all()
        self.runtime.tools.execute=AsyncMock()
        call={'id':'one','function':{'name':'computer','arguments':json.dumps(args)}}
        pending=asyncio.create_task(self.runtime.call(self.task,self.room,call))
        await asyncio.sleep(.02)
        action=self.store.one('SELECT * FROM actions WHERE id=?',(a['id'],))
        self.assertEqual(action['status'],'pending')
        self.runtime.tools.execute.assert_not_awaited()
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):await pending

    async def test_blocked_shortcuts_preserve_grant_without_native_execution(self):
        await self.approve()
        original=self.scope.grant_for(self.task['id'],{'action':'key','parameters':{'expected_pid':123}})
        self.runtime.tools.process=AsyncMock(return_value={'exit_code':0,'output':'{"performed":"key"}'})
        for index,keys in enumerate((['cmd','tab'],['command','shift','5'],['ctrl','right'],['option','space'])):
            args={'action':'key','parameters':{'expected_pid':123,'restore_target':True,'keys':keys}}
            result=await self.runtime.call(self.task,self.room,{'id':'blocked'+str(index),'function':{'name':'computer','arguments':json.dumps(args)}})
            self.assertFalse(result['performed']);self.assertTrue(result['app_access_preserved'])
            self.assertIs(self.scope.grant_for(self.task['id'],args),original)
        self.runtime.tools.process.assert_not_awaited()
        self.assertFalse(self.store.rows("SELECT * FROM actions WHERE status='pending'"))
        args={'action':'key','parameters':{'expected_pid':123,'restore_target':True,'keys':['7']}}
        result=await self.runtime.call(self.task,self.room,{'id':'needs-observation','function':{'name':'computer','arguments':json.dumps(args)}})
        self.assertFalse(result['performed']);self.assertEqual(result['code'],'observation_required')
        self.assertIs(self.scope.grant_for(self.task['id'],args),original)
        async def observed_process(command,cwd,payload):
            action=json.loads(payload)['action']
            if action=='screenshot':result={'artifact':'/artifacts/'+self.task['id']+'-bbbbbbbbbbbb.png','expected_pid':123}
            elif action=='accessibility':result={'expected_pid':123,'window_roots':1,'elements':[{'role':'AXButton','label':'7','bounds':[0,0,10,10]}]}
            else:result={'performed':action}
            return {'exit_code':0,'output':json.dumps(result)}
        self.runtime.tools.process=AsyncMock(side_effect=observed_process)
        observation=await self.runtime.tools.execute('computer',{'action':'observe','parameters':{'expected_pid':123}},self.task,self.room)
        args['parameters']['observation_id']=observation['observation']['observation_id']
        self.runtime.tools.process.reset_mock()
        result=await self.runtime.call(self.task,self.room,{'id':'allowed','function':{'name':'computer','arguments':json.dumps(args)}})
        self.assertEqual(result['performed'],'key')
        self.assertEqual(self.runtime.tools.process.await_count,3)
        self.assertFalse(self.store.rows("SELECT * FROM actions WHERE status='pending'"))
        sent=json.loads(self.runtime.tools.process.call_args_list[0].args[2])
        self.assertEqual(sent['app_scope']['pid'],123)

    async def test_transient_capture_preserves_scope_only_after_identity_recheck(self):
        await self.approve()
        original=self.scope.grant_for(self.task['id'],{'action':'screenshot','parameters':{'expected_pid':123}})
        self.runtime.tools.process=AsyncMock(return_value={'exit_code':0,'output':json.dumps({'error':'Capture engine unavailable','code':'capture_unavailable','performed':False})})
        result=await self.runtime.tools.execute('computer',{'action':'screenshot','parameters':{'expected_pid':123}},self.task,self.room)
        self.assertTrue(result['app_access_preserved']);self.assertNotIn('artifact',result)
        self.assertIs(self.scope.grant_for(self.task['id'],{'action':'click','parameters':{'expected_pid':123}}),original)
        self.native['launch_time']=999
        result=await self.runtime.tools.execute('computer',{'action':'screenshot','parameters':{'expected_pid':123}},self.task,self.room)
        self.assertNotIn('app_access_preserved',result);self.assertFalse(self.scope.grants)

    async def test_permission_and_other_native_errors_still_revoke_scope(self):
        for index,result in enumerate(({'error':'permission denied','code':'permission_denied','performed':False}, {'error':'focus changed'}, {'error':'capture failed','code':'capture_unavailable'})):
            await self.approve(ident='fresh'+str(index))
            self.runtime.tools.process=AsyncMock(return_value={'exit_code':0,'output':json.dumps(result)})
            actual=await self.runtime.tools.execute('computer',{'action':'screenshot','parameters':{'expected_pid':123}},self.task,self.room)
            self.assertNotIn('app_access_preserved',actual);self.assertFalse(self.scope.grants)

    async def test_preinput_geometry_rejection_preserves_same_identity_grant_only(self):
        for index,(action,code) in enumerate((('click','point_outside_app'),('click','observation_stale'),('drag','observation_stale'))):
            await self.approve(ident='geometry'+str(index))
            args={'action':action,'parameters':{'expected_pid':123}}
            grant=self.scope.grant_for(self.task['id'],args)
            result={'error':'Observe again','code':code,'performed':False}
            self.assertTrue(await self.scope.preserve_recoverable_failure(self.task['id'],args,result,grant))
            self.assertIs(self.scope.grant_for(self.task['id'],args),grant)
            self.native['launch_time']=999
            self.assertFalse(await self.scope.preserve_recoverable_failure(self.task['id'],args,result,grant))
            self.native['launch_time']=456.0

    async def test_unknown_partial_or_security_failures_not_recoverable(self):
        await self.approve()
        for action,result in [('click',{'error':'point','code':'point_outside_app'}),
                              ('click',{'error':'point','code':'point_outside_app','performed':'click'}),
                              ('drag',{'error':'point','code':'point_outside_app','performed':False}),
                              ('click',{'error':'focus','code':'focus_changed','performed':False}),
                              ('click',{'error':'permission','code':'permission_denied','performed':False}),
                              ('key',{'error':'unknown','performed':False})]:
            args={'action':action,'parameters':{'expected_pid':123}}
            grant=self.scope.grant_for(self.task['id'],args)
            self.assertFalse(await self.scope.preserve_recoverable_failure(self.task['id'],args,result,grant))

    async def test_geometry_failure_keeps_grant_but_consumes_observation(self):
        await self.approve()
        request={'task_id':self.task['id'],'parameters':{'expected_pid':123}}
        async def observation(req):
            if req['action']=='screenshot':return {'artifact':'/artifacts/'+self.task['id']+'-bbbbbbbbbbbb.png','expected_pid':123,'capture_bounds':[10,20,100,50]}
            return {'expected_pid':123,'window_roots':1,'elements':[{'role':'AXButton','label':'7','bounds':[10,20,30,40]}]}
        observed=await self.runtime.tools.computer_observations.observe(request,observation)
        args={'action':'click','parameters':{'expected_pid':123,'observation_id':observed['observation_id'],'x':20,'y':30}}
        grant=self.scope.grant_for(self.task['id'],args)
        self.runtime.tools.process=AsyncMock(return_value={'exit_code':0,'output':json.dumps({'error':'Point outside','code':'point_outside_app','performed':False})})
        result=await self.runtime.tools.execute('computer',args,self.task,self.room)
        self.assertTrue(result['app_access_preserved']);self.assertIs(self.scope.grant_for(self.task['id'],args),grant)
        second=await self.runtime.tools.execute('computer',args,self.task,self.room)
        self.assertEqual(second['code'],'observation_required');self.runtime.tools.process.assert_awaited_once()
