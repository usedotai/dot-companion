"""User-level service definitions. Enabling one is an explicit CLI operation."""
import argparse
import hashlib
import json
import os
import platform
import plistlib
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape


def service_id(home):
    return 'xyz.usedot.companion.' + hashlib.sha256(str(Path(home).resolve()).encode()).hexdigest()[:12]


def definition(home, port, system=None, executable=None):
    system = system or platform.system()
    home = Path(home).expanduser().resolve()
    args = [executable or sys.executable, '-m', 'companion.server', '--home', str(home), '--port', str(port)]
    ident = service_id(home)
    if system == 'Darwin':
        data = {'Label': ident, 'ProgramArguments': args, 'RunAtLoad': True,
                'KeepAlive': {'SuccessfulExit': False}, 'ThrottleInterval': 10,
                'WorkingDirectory': str(home), 'Umask': 0o077,
                'StandardOutPath': str(home/'service.log'), 'StandardErrorPath': str(home/'service.log')}
        return Path.home()/'Library/LaunchAgents'/f'{ident}.plist', plistlib.dumps(data)
    if system == 'Linux':
        def q(s):
            return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'
        text = '[Unit]\nDescription=Dot Companion\nAfter=network.target\n\n[Service]\nType=simple\nExecStart=' + ' '.join(map(q,args)) + '\nRestart=on-failure\nRestartSec=10\nUMask=0077\n\n[Install]\nWantedBy=default.target\n'
        return Path.home()/'.config/systemd/user'/f'{ident}.service', text.encode()
    if system == 'Windows':
        # Interactive user logon only. Never run as SYSTEM or request elevation.
        tail=subprocess.list2cmdline(args[1:])
        text=f'''<?xml version="1.0" encoding="UTF-16"?><Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task"><Triggers><LogonTrigger><Enabled>true</Enabled></LogonTrigger></Triggers><Principals><Principal id="User"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals><Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><ExecutionTimeLimit>PT0S</ExecutionTimeLimit></Settings><Actions Context="User"><Exec><Command>{escape(args[0])}</Command><Arguments>{escape(tail)}</Arguments></Exec></Actions></Task>'''
        return home/'service-task.xml', text.encode('utf-16')
    raise ValueError('Background service is not supported on this OS')


def main(argv=None):
    p=argparse.ArgumentParser(description='Manage Companion at user login')
    p.add_argument('action',choices=['install','status','remove'])
    p.add_argument('--home',default=str(Path.home()/'.dot-companion'))
    p.add_argument('--port',type=int,default=8734)
    p.add_argument('--start',action='store_true',help='Start now as well as at login')
    a=p.parse_args(argv)
    if not 1024<=a.port<=65535: p.error('Choose a port from 1024 to 65535')
    path,contents=definition(a.home,a.port); ident=service_id(Path(a.home).expanduser().resolve()); system=platform.system()
    if a.action=='status':
        print(json.dumps({'installed':path.exists(),'definition':str(path),'id':ident,'note':'Definition presence is not a health check'}));return
    if a.action=='install':
        Path(a.home).expanduser().mkdir(parents=True,exist_ok=True,mode=0o700)
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists() and path.read_bytes()!=contents: raise ValueError('A different service definition exists. Remove it explicitly first.')
        path.write_bytes(contents);path.chmod(0o600)
        if system=='Darwin' and a.start: subprocess.run(['launchctl','bootstrap',f'gui/{os.getuid()}',str(path)],check=True)
        elif system=='Linux': subprocess.run(['systemctl','--user','enable',*(['--now'] if a.start else []),path.name],check=True)
        elif system=='Windows':
            subprocess.run(['schtasks','/Create','/TN',ident,'/XML',str(path)],check=True)
            if a.start: subprocess.run(['schtasks','/Run','/TN',ident],check=True)
        print('Installed for your user. Keep this Python installation available.');return
    if system=='Darwin': subprocess.run(['launchctl','bootout',f'gui/{os.getuid()}/{ident}'],check=False,capture_output=True)
    elif system=='Linux': subprocess.run(['systemctl','--user','disable','--now',path.name],check=False)
    elif system=='Windows': subprocess.run(['schtasks','/Delete','/TN',ident,'/F'],check=True)
    path.unlink(missing_ok=True)
    print('Service removed. Conversations and credentials were preserved.')
