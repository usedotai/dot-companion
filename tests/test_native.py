import json
import unittest
from companion.native import execute

class FakeGUI:
 KEYBOARD_KEYS=['ctrl','a','enter']
 def __init__(self):self.actions=[]
 def size(self):return 100,100
 def click(self,**kwargs):self.actions.append(('click',kwargs))
 def write(self,*args,**kwargs):self.actions.append(('type',args))
 def hotkey(self,*keys):self.actions.append(('key',keys))
 def scroll(self,amount):self.actions.append(('scroll',amount))
 def moveTo(self,*args,**kwargs):self.actions.append(('move',args))
 def dragTo(self,*args,**kwargs):self.actions.append(('drag',args))

class NativeTests(unittest.TestCase):
 def test_capabilities_no_permission_request(self):
  self.assertIn('screenshot',execute({'action':'capabilities'})['actions'])
 def test_bounds_and_types(self):
  gui=FakeGUI()
  for p in ({'x':100,'y':0},{'x':-1,'y':0},{'x':True,'y':0},{'x':0,'y':None}):
   with self.assertRaises(ValueError):execute({'action':'click','parameters':p},gui)
  self.assertEqual(gui.actions,[])
 def test_exact_input_and_failsafe(self):
  gui=FakeGUI();execute({'action':'click','parameters':{'x':20,'y':30}},gui)
  self.assertTrue(gui.FAILSAFE);self.assertEqual(gui.actions,[('click',{'x':20,'y':30,'button':'left'})])
 def test_unknown_action_does_not_run(self):
  gui=FakeGUI()
  with self.assertRaises(ValueError):execute({'action':'shell'},gui)
  self.assertEqual(gui.actions,[])

class MacNativeTests(unittest.TestCase):
 def test_packaged_helper_needs_no_developer_tools(self):
  import tempfile
  from pathlib import Path
  from unittest.mock import patch
  from companion import native
  with tempfile.TemporaryDirectory() as root:
   helper=Path(root)/'native_bin/DotCompanionHelper';helper.parent.mkdir();helper.write_text('fixture');helper.chmod(0o700)
   helper.with_name('source.sha256').write_text(native.native_source_digest()+'\n')
   with patch.object(native,'MAC_PACKAGED_HELPER',helper),patch.object(native.subprocess,'run') as command:
    self.assertEqual(native.build_macos_helper(Path(root)/'unused'),helper)
    command.assert_not_called();self.assertFalse((Path(root)/'unused').exists())
    helper.with_name('source.sha256').write_text('stale')
    with self.assertRaisesRegex(ValueError,'Reinstall'):native.build_macos_helper(Path(root)/'unused')
    command.assert_not_called()
 def test_native_dispatch_uses_private_helper(self):
  from unittest.mock import patch
  from companion import native
  with patch.object(native.sys,'platform','darwin'),patch.object(native,'execute_macos',return_value={'supported':True,'ready':False}) as call:
   result=native.execute({'action':'status','artifact_dir':'/tmp/artifacts'})
   self.assertTrue(result['supported']);self.assertFalse(result['ready']);call.assert_called_once()
 def test_native_invalid_request_before_build(self):
  from unittest.mock import patch
  from companion import native
  with patch.object(native,'build_macos_helper') as build:
   for request in ({'action':'shell'},{'action':'click','parameters':'bad'}, {'action':'status'}):
    with self.assertRaises(ValueError):native.execute_macos(request)
   build.assert_not_called()
 def test_native_screenshot_validates_id(self):
  import tempfile
  from unittest.mock import patch
  from companion import native
  with tempfile.TemporaryDirectory() as root,patch.object(native,'build_macos_helper') as build:
   for ident in ('../escape','A'*32,'a'*31):
    with self.assertRaises(ValueError):native.execute_macos({'action':'screenshot','artifact_dir':root,'task_id':ident})
   build.assert_not_called()
 def test_native_screenshot_generates_private_unique_paths(self):
  import tempfile
  import subprocess
  from pathlib import Path
  from unittest.mock import patch
  from companion import native
  requests=[]
  def fake_run(command,**kwargs):
   request=json.loads(kwargs['input']);requests.append(request)
   Path(request['screenshot_path']).write_bytes(b'png fixture')
   return subprocess.CompletedProcess(command,0,json.dumps({'display_width':100,'expected_pid':123}),'')
  with tempfile.TemporaryDirectory() as root,patch.object(native,'build_macos_helper',return_value=Path(root)/'helper'),patch.object(native.subprocess,'run',side_effect=fake_run):
   request={'action':'screenshot','artifact_dir':root,'task_id':'a'*32,'screenshot_path':'/untrusted.png'}
   one=native.execute_macos(request);two=native.execute_macos(request)
   self.assertNotEqual(one['artifact'],two['artifact'])
   self.assertEqual(one['expected_pid'],123)
   for value in requests:
    path=Path(value['screenshot_path']);self.assertEqual(path.parent,Path(root).resolve());self.assertEqual(path.stat().st_mode & 0o777,0o600)
 def test_native_permission_error_does_not_claim_screenshot(self):
  import tempfile
  import subprocess
  from pathlib import Path
  from unittest.mock import patch
  from companion import native
  with tempfile.TemporaryDirectory() as root,patch.object(native,'build_macos_helper',return_value=Path(root)/'helper'),patch.object(native.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'{"error":"Enable Screen Recording"}','')):
   result=native.execute_macos({'action':'screenshot','artifact_dir':root,'task_id':'b'*32})
   self.assertIn('error',result);self.assertNotIn('artifact',result)
 def test_native_output_invalid_or_failed(self):
  import tempfile
  import subprocess
  from pathlib import Path
  from unittest.mock import patch
  from companion import native
  with tempfile.TemporaryDirectory() as root,patch.object(native,'build_macos_helper',return_value=Path(root)/'helper'):
   for code,data in ((1,''),(0,'bad'),(0,'[]')):
    with patch.object(native.subprocess,'run',return_value=subprocess.CompletedProcess([],code,data,'')):
     with self.assertRaises(ValueError):native.execute_macos({'action':'status','artifact_dir':root})

class AccessibilityBudgetTests(unittest.TestCase):
 def test_utf8_response_budget_marks_truncation(self):
  from companion.native import bound_accessibility
  original={'elements':[{'label':'🌱'*300,'value':'語'*500} for _ in range(500)],'expected_pid':123,'truncated':False}
  result=bound_accessibility(original)
  self.assertLessEqual(len(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode('utf-8')),80000)
  self.assertTrue(result['truncated']);self.assertGreater(len(result['elements']),0)
  self.assertEqual(len(original['elements']),500);self.assertEqual(result['expected_pid'],123)
 def test_small_response_preserves_entries(self):
  from companion.native import bound_accessibility
  value={'elements':[{'label':'Calculator'}],'truncated':False}
  self.assertEqual(bound_accessibility(value),value)
 def test_oversized_metadata_fails_without_infinite_loop(self):
  from companion.native import bound_accessibility
  with self.assertRaises(ValueError):bound_accessibility({'elements':[],'note':'x'*90000})

class NativeObservationTargetIntegrationTests(unittest.TestCase):
 """Optional compiled-helper checks; impossible PID prevents any screen inspection."""
 def setUp(self):
  import os
  self.binary=os.environ.get('DOT_COMPANION_TEST_NATIVE_HELPER')
  if not self.binary:self.skipTest('Set DOT_COMPANION_TEST_NATIVE_HELPER to the compiled owned helper')
 def call(self,request):
  import subprocess
  result=subprocess.run([self.binary],input=json.dumps(request),text=True,capture_output=True,timeout=10)
  self.assertEqual(result.returncode,0)
  return json.loads(result.stdout)
 def test_observations_reject_mismatched_pid_without_restoring(self):
  for action in ('screenshot','accessibility'):
   for parameters in ({'expected_pid':2147483000},{'expected_pid':2147483000,'restore_target':False}):
    with self.subTest(action=action,parameters=parameters):
     result=self.call({'action':action,'parameters':parameters})
     self.assertIn('does not match expected_pid',result.get('error',''))
     self.assertNotIn('elements',result);self.assertNotIn('display_width',result)
 def test_observations_reject_invalid_pid_even_without_restoring(self):
  for action in ('screenshot','accessibility'):
   for value in (None,False,1.5,-1):
    with self.subTest(action=action,value=value):
     result=self.call({'action':action,'parameters':{'expected_pid':value}})
     self.assertIn('requires expected_pid',result.get('error',''))
 def test_observation_explicit_restore_rejects_missing_process(self):
  for action in ('screenshot','accessibility'):
   result=self.call({'action':action,'parameters':{'expected_pid':2147483000,'restore_target':True}})
   self.assertIn('no longer running',result.get('error',''))

class NativeScopeIntegrationTests(NativeObservationTargetIntegrationTests):
 def test_scope_identity_rejects_protected_or_missing_app(self):
  for parameters in ({'bundle_id':'com.apple.SecurityAgent'},{'expected_pid':2147483000},{'bundle_id':'invalid.no.such.app'}):
   result=self.call({'action':'scope','parameters':parameters})
   self.assertIn('error',result);self.assertNotIn('pid',result)
 def test_scope_mismatch_stops_before_capture_or_input(self):
  scope={'bundle_id':'com.apple.calculator','pid':2147483000,'launch_time':0}
  for action in ('screenshot','accessibility','click','type','key','scroll','drag','validate_point'):
   result=self.call({'action':action,'app_scope':scope,'parameters':{'expected_pid':2147483000,'restore_target':True}})
   self.assertIn('approved app changed',result.get('error',''))
   self.assertNotIn('performed',result);self.assertNotIn('elements',result)
 def test_model_parameter_cannot_override_trusted_scope(self):
  result=self.call({'action':'open_app','app_scope':{'bundle_id':'com.apple.calculator','pid':None,'launch_time':None},'parameters':{'bundle_id':'com.apple.TextEdit','_app_scope':{'bundle_id':'com.apple.TextEdit'}}})
  self.assertIn('does not have access',result.get('error',''));self.assertNotIn('opened',result)

 def test_point_diagnostic_requires_trusted_scope_and_is_not_advertised(self):
  result=self.call({'action':'validate_point','parameters':{'x':1,'y':1,'_app_scope':{'pid':1,'bundle_id':'com.apple.calculator'}}})
  self.assertIn('requires an approved app scope',result.get('error',''))
  self.assertNotIn('owned_window_bounds',result)
  self.assertNotIn('validate_point',self.call({'action':'capabilities'})['actions'])
