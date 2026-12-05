import json
import time
import unittest
from unittest.mock import AsyncMock, patch
from companion.computer_observation import ComputerObservations


class ComputerObservationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.observations = ComputerObservations()
        self.request = {'task_id':'a'*32, 'action':'observe','parameters':{'expected_pid':123}, 'app_scope':{'pid':123}}
        self.screen = {'artifact':'/artifacts/'+'a'*32+'-bbbbbbbbbbbb.png','expected_pid':123,'image_width':100,'image_height':50,'capture_bounds':[10,20,100,50]}
        self.ax = {'expected_pid':123,'window_roots':1,'elements':[{'role':'AXButton','label':'7','bounds':[10,20,30,40]}]}
        self.run = AsyncMock(side_effect=lambda req:dict(self.screen if req['action']=='screenshot' else self.ax))

    async def test_observe_combines_real_calls_and_issues_one_use_token(self):
        result = await self.observations.execute(self.request,self.run,None,lambda _:None)
        observed = result['observation']
        self.assertTrue(observed['visual_available']);self.assertTrue(observed['accessibility_available'])
        self.assertEqual([x.args[0]['action'] for x in self.run.call_args_list],['screenshot','accessibility'])
        self.assertTrue(all(x.args[0]['app_scope']==self.request['app_scope'] for x in self.run.call_args_list))
        p={'expected_pid':123,'observation_id':observed['observation_id']}
        self.assertTrue(self.observations.consume('a'*32,p));self.assertFalse(self.observations.consume('a'*32,p))

    async def test_missing_stale_other_task_or_pid_token_never_runs_input(self):
        observed=(await self.observations.execute(self.request,self.run,None,lambda _:None))['observation']
        for task,pid,token in [('b'*32,123,observed['observation_id']),('a'*32,124,observed['observation_id']),('a'*32,123,'missing')]:
            self.run.reset_mock()
            result=await self.observations.execute({'task_id':task,'action':'click','parameters':{'expected_pid':pid,'observation_id':token}},self.run,{},lambda _:None)
            self.assertFalse(result['performed']);self.assertEqual(result['code'],'observation_required');self.run.assert_not_awaited()
        with patch('companion.computer_observation.time.monotonic',return_value=time.monotonic()+121):
            self.assertFalse(self.observations.consume('a'*32,{'expected_pid':123,'observation_id':observed['observation_id']}))

    async def test_open_app_pins_before_auto_observation(self):
        grant={'pid':None,'bundle_id':'calc'};steps=[]
        async def run(req):
            steps.append(req['action'])
            if req['action']=='open_app':return {'opened':{'pid':123}}
            self.assertEqual(req['app_scope']['pid'],123)
            return dict(self.screen if req['action']=='screenshot' else self.ax)
        def pin(result):grant['pid']=result['opened']['pid'];steps.append('pin')
        result=await self.observations.execute({**self.request,'action':'open_app'},run,grant,pin)
        self.assertIn('observation_id',result['observation'])
        self.assertEqual(steps,['open_app','pin','screenshot','accessibility'])

    async def test_successful_input_not_retried_when_both_observations_fail(self):
        observed=await self.observations.observe(self.request,self.run)
        calls=[]
        async def run(req):
            calls.append(req['action'])
            if req['action']=='click':return {'performed':'click'}
            raise ValueError('capture unavailable')
        result=await self.observations.execute({**self.request,'action':'click','parameters':{'expected_pid':123,'observation_id':observed['observation_id']}},run,{'pid':123},lambda _:None)
        self.assertEqual(result['performed'],'click');self.assertIn('error',result['observation'])
        self.assertEqual(calls,['click','screenshot','accessibility']);self.assertFalse(self.observations.observations)

    async def test_fresh_ax_can_support_transient_screen_failure_but_not_stale(self):
        self.screen={'error':'capture failed','code':'capture_unavailable','performed':False}
        observed=await self.observations.observe(self.request,self.run)
        self.assertFalse(observed['visual_available']);self.assertIn('observation_id',observed)
        self.ax={'expected_pid':123,'elements':[]}
        failed=await self.observations.observe(self.request,self.run)
        self.assertNotIn('observation_id',failed);self.assertFalse(self.observations.observations)

    async def test_standalone_read_invalidates_old_token_even_when_read_fails(self):
        for action in ('screenshot', 'accessibility'):
            observed=await self.observations.observe(self.request,self.run)
            result=await self.observations.execute({**self.request,'action':action},AsyncMock(return_value={'error':'capture failed'}),None,lambda _:None)
            self.assertIn('error',result)
            self.assertFalse(self.observations.consume('a'*32,{'expected_pid':123,'observation_id':observed['observation_id']}))

    async def test_menu_only_ax_fallback_does_not_authorize_coordinates(self):
        self.screen={'error':'capture failed','code':'capture_unavailable','performed':False}
        for roots,role in [(0,'AXButton'),(1,'AXMenuItem'),(1,'AXWindow'),(1,'AXGroup')]:
            self.ax={'expected_pid':123,'window_roots':roots,'elements':[{'role':role,'label':'Calculator','bounds':[0,0,20,20]}]}
            observed=await self.observations.observe(self.request,self.run)
            self.assertNotIn('observation_id',observed)

    async def test_visual_observation_survives_unavailable_accessibility_tree(self):
        self.ax={'error':'Accessibility tree unavailable'}
        observed=await self.observations.observe(self.request,self.run)
        self.assertTrue(observed['visual_available'])
        self.assertFalse(observed['accessibility_available'])
        self.assertIn('observation_id',observed)
        self.assertNotIn('error',observed)

    async def test_wrong_identity_or_permission_failure_never_issues_token(self):
        for screen,ax in [(self.screen,{'expected_pid':456,'elements':self.ax['elements']}),({'error':'permission denied'},self.ax)]:
            self.screen,self.ax=screen,ax
            result=await self.observations.observe(self.request,self.run)
            self.assertNotIn('observation_id',result)

    async def test_per_action_open_does_not_expand_to_unapproved_read(self):
        self.run=AsyncMock(return_value={'opened':{'pid':123}})
        result=await self.observations.execute({**self.request,'action':'open_app'},self.run,None,lambda _:None)
        self.assertNotIn('observation',result);self.run.assert_awaited_once()

    async def test_trusted_bounds_are_copied_and_model_bounds_cannot_override(self):
        self.screen.update(window_id=1234,observed_uptime=200.0)
        observed=await self.observations.observe(self.request,self.run)
        observed['capture_bounds'][0]=999
        captured=[]
        async def run(req):
            captured.append(req)
            return {'error':'moved','code':'observation_stale','performed':False}
        request={**self.request,'action':'click','app_scope':{'observed_window_bounds':[999,999,1,1]},
                 'parameters':{'expected_pid':123,'observation_id':observed['observation_id'],
                               'observed_window_bounds':[888,888,1,1]}}
        result=await self.observations.execute(request,run,{'pid':123},lambda _:None)
        self.assertEqual(captured[0]['app_scope']['observed_window_bounds'],[10,20,100,50])
        self.assertEqual(captured[0]['app_scope']['observed_window_id'],1234)
        self.assertEqual(captured[0]['app_scope']['observed_uptime'],200.0)
        self.assertFalse(result['performed'])
        second=await self.observations.execute(request,run,{'pid':123},lambda _:None)
        self.assertEqual(second['code'],'observation_required');self.assertEqual(len(captured),1)

    async def test_coordinate_input_requires_trusted_window_geometry(self):
        self.screen.pop('capture_bounds')
        observed=await self.observations.observe(self.request,self.run)
        run=AsyncMock()
        result=await self.observations.execute({**self.request,'action':'click','parameters':{
            'expected_pid':123,'observation_id':observed['observation_id']}},run,{'pid':123},lambda _:None)
        self.assertEqual(result['code'],'observation_required');run.assert_not_awaited()

    async def test_ax_window_bounds_are_used_only_from_fresh_observation(self):
        self.screen={'error':'capture failed','code':'capture_unavailable','performed':False}
        self.ax['elements'].append({'role':'AXWindow','label':'Calculator','bounds':[11,22,333,444]})
        observed=await self.observations.observe(self.request,self.run)
        run=AsyncMock(return_value={'error':'moved','code':'observation_stale','performed':False})
        await self.observations.execute({**self.request,'action':'click','parameters':{
            'expected_pid':123,'observation_id':observed['observation_id']}},run,{'pid':123},lambda _:None)
        self.assertEqual(run.call_args.args[0]['app_scope']['observed_window_bounds'],[11,22,333,444])

    async def test_revocation_clears_observations(self):
        await self.observations.observe(self.request,self.run)
        self.observations.revoke_task('a'*32);self.assertFalse(self.observations.observations)
        await self.observations.observe(self.request,self.run)
        self.observations.revoke_all();self.assertFalse(self.observations.observations)
