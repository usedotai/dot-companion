"""Optional desktop executor. Invoked only after an exact action is approved."""
import json
import sys
import hashlib
import os
import subprocess
import uuid
if sys.platform == 'darwin':
 import fcntl
from pathlib import Path

ACTIONS = ['capabilities','status','scope','request_permissions','apps','open_app','accessibility','screenshot','click','type','key','scroll','drag']
MAC_SOURCE = Path(__file__).with_name('native_source') / 'ComputerHelper.swift'
MAC_FOCUS_SOURCE = MAC_SOURCE.with_name('Foreground.c')
MAC_SWIFT_SOURCES = [MAC_SOURCE, MAC_SOURCE.with_name('WindowSelection.swift'), MAC_SOURCE.with_name('AgentCursor.swift')]
MAC_PACKAGED_HELPER = Path(__file__).with_name('native_bin') / 'DotCompanionHelper'

def native_source_digest():
 return hashlib.sha256(b'\0'.join(f.read_bytes() for f in [*MAC_SWIFT_SOURCES, MAC_FOCUS_SOURCE])).hexdigest()

def build_macos_helper(root):
 """Compile owned native source once at a stable, private installation path."""
 if MAC_PACKAGED_HELPER.parent.exists():
  stamp=MAC_PACKAGED_HELPER.with_name('source.sha256')
  if not MAC_PACKAGED_HELPER.is_file() or not os.access(MAC_PACKAGED_HELPER,os.X_OK) or not stamp.is_file() or stamp.read_text().strip()!=native_source_digest():
   raise ValueError('The bundled computer helper is incomplete. Reinstall the current Dot update.')
  return MAC_PACKAGED_HELPER
 root=Path(root).resolve();root.mkdir(mode=0o700,parents=True,exist_ok=True)
 binary=root/'DotCompanionHelper';stamp=root/'source.sha256'
 digest=native_source_digest()
 with (root/'build.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if binary.is_file() and stamp.is_file() and stamp.read_text()==digest:return binary
  compiler=subprocess.run(['/usr/bin/xcrun','--find','swiftc'],capture_output=True,text=True,timeout=10)
  if compiler.returncode:raise ValueError('Apple command-line developer tools are required to build the local computer helper.')
  sdk=subprocess.run(['/usr/bin/xcrun','--show-sdk-path'],capture_output=True,text=True,timeout=10)
  if sdk.returncode:raise ValueError('A macOS SDK is required for the local computer helper.')
  temp=root/('helper-'+uuid.uuid4().hex);focus_object=temp.with_suffix('.o')
  target=('arm64' if os.uname().machine=='arm64' else 'x86_64')+'-apple-macosx14.0'
  try:
   focus=subprocess.run(['/usr/bin/xcrun','clang','-c','-O2','-target',target,'-isysroot',sdk.stdout.strip(),str(MAC_FOCUS_SOURCE),'-o',str(focus_object)],capture_output=True,text=True,timeout=30)
   if focus.returncode:raise ValueError('Local foreground helper did not compile: '+focus.stderr[-1800:])
   proc=subprocess.run([compiler.stdout.strip(),'-parse-as-library','-O','-sdk',sdk.stdout.strip(),'-target',target,*[str(f) for f in MAC_SWIFT_SOURCES],str(focus_object),'-o',str(temp),'-module-cache-path',str(root/'module-cache')],capture_output=True,text=True,timeout=90)
   if proc.returncode:raise ValueError('Local computer helper did not compile: '+proc.stderr[-1800:])
   signed=subprocess.run(['/usr/bin/codesign','--force','--sign','-','--identifier','xyz.usedot.companion.helper',str(temp)],capture_output=True,text=True,timeout=15)
   if signed.returncode:raise ValueError('Local computer helper could not be signed.')
   temp.chmod(0o700);os.replace(temp,binary);stamp.write_text(digest)
  finally:
   temp.unlink(missing_ok=True);focus_object.unlink(missing_ok=True)
 return binary

def bound_accessibility(result):
 """Keep the complete UTF-8 response below the parent process output cap."""
 if not isinstance(result.get('elements'),list):return result
 rows=result['elements'];result=dict(result);result['elements']=list(rows)
 while len(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>80000:
  result['truncated']=True
  if not result['elements']:raise ValueError('Native observation metadata is too large')
  result['elements'].pop()
 return result

def execute_macos(request):
 action=request.get('action')
 if action not in ACTIONS:raise ValueError('Unknown desktop action')
 parameters=request.get('parameters',{})
 if not isinstance(parameters,dict):raise ValueError('Expected desktop parameters object')
 if not request.get('artifact_dir'):raise ValueError('A private artifact directory is required')
 root=Path(request['artifact_dir']).resolve();root.mkdir(mode=0o700,parents=True,exist_ok=True)
 payload=dict(request)
 output=None
 if action=='screenshot':
  ident=request.get('task_id','')
  if len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident):raise ValueError('Invalid task identifier')
  output=root/(ident+'-'+uuid.uuid4().hex[:12]+'.png');payload['screenshot_path']=str(output)
 binary=build_macos_helper(root.parent/'native-helper')
 proc=subprocess.run([str(binary)],input=json.dumps(payload),capture_output=True,text=True,timeout=45)
 if proc.returncode:raise ValueError('Local computer helper exited unexpectedly')
 try:result=json.loads(proc.stdout)
 except json.JSONDecodeError:raise ValueError('Local computer helper returned invalid data') from None
 if not isinstance(result,dict):raise ValueError('Invalid native response')
 if action=='accessibility':result=bound_accessibility(result)
 if output and not result.get('error'):
  if not output.is_file():raise ValueError('Screenshot was not saved')
  output.chmod(0o600);result['artifact']='/artifacts/'+output.name
 return result

def execute(request, gui=None):
 if not isinstance(request,dict):raise ValueError('Expected a desktop request object')
 action=request.get('action');p=request.get('parameters') or {}
 if action not in ACTIONS:raise ValueError('Unknown desktop action')
 if gui is None and sys.platform=='darwin' and request.get('artifact_dir'):return execute_macos(request)
 if action in {'status','capabilities'}:return {'actions':ACTIONS,'permission_model':'Operating-system screen and input permissions are required. No permission is bypassed.','cursor':'Uses the system pointer. Move to a screen corner to stop input.'}
 if action in {'scope','request_permissions','apps','open_app','accessibility'}:raise ValueError('This action requires the bundled macOS native helper')
 if gui is None:
  try:import pyautogui as gui
  except ImportError:raise ValueError('Install the computer extra to use the desktop executor') from None
 gui.FAILSAFE=True;gui.PAUSE=.1
 width,height=gui.size()
 def point(x,y):
  if isinstance(x,bool) or isinstance(y,bool) or not isinstance(x,(int,float)) or not isinstance(y,(int,float)) or not 0<=x<width or not 0<=y<height:raise ValueError('Coordinates are outside the display')
  return int(x),int(y)
 if action=='screenshot':
  ident=request.get('task_id','')
  if len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident):raise ValueError('Invalid task identifier')
  root=Path(request['artifact_dir']).resolve();root.mkdir(parents=True,exist_ok=True)
  path=root/(ident+'.png');image=gui.screenshot();image.save(path)
  return {'artifact':'/artifacts/'+path.name,'display_width':width,'display_height':height,'image_width':image.width,'image_height':image.height,'coordinate_system':'display logical pixels; scale image coordinates to display dimensions'}
 if action=='click':
  x,y=point(p.get('x'),p.get('y'));button=p.get('button','left')
  if button not in {'left','right','middle'}:raise ValueError('Unknown mouse button')
  gui.click(x=x,y=y,button=button)
 elif action=='type':
  text=p.get('text','')
  if not isinstance(text,str) or len(text)>4000 or not text.isascii():raise ValueError('Desktop typing currently accepts up to 4000 ASCII characters; use file tools for Unicode content')
  gui.write(text,interval=.005)
 elif action=='key':
  keys=p.get('keys',[])
  if not isinstance(keys,list) or not 1<=len(keys)<=4 or any(k not in gui.KEYBOARD_KEYS for k in keys):raise ValueError('Invalid key sequence')
  gui.hotkey(*keys)
 elif action=='scroll':
  amount=p.get('amount',0)
  if type(amount) is not int or not -20<=amount<=20:raise ValueError('Scroll amount must be between -20 and 20')
  gui.scroll(amount)
 elif action=='drag':
  x,y=point(p.get('x'),p.get('y'));endx,endy=point(p.get('to_x'),p.get('to_y'))
  gui.moveTo(x,y,duration=.15);gui.dragTo(endx,endy,duration=.5)
 return {'performed':action,'verification':'Observe the screen again to verify the result.'}

def main():
 try:
  data=sys.stdin.read(1000001)
  if len(data)>1000000:raise ValueError('Request too large')
  result=execute(json.loads(data))
 except Exception as e:result={'error':str(e)[:500]}
 print(json.dumps(result,ensure_ascii=False,separators=(',',':')),flush=True)
if __name__=='__main__':main()
