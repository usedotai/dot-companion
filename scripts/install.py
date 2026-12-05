"""Install a reviewed source checkout into an isolated, versioned user runtime."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid


def launcher(root, runtime):
    binary = runtime / ('Scripts/dot-companion.exe' if os.name == 'nt' else 'bin/dot-companion')
    path = root / ('dot-companion.cmd' if os.name == 'nt' else 'dot-companion')
    if os.name == 'nt':
        if '%' in str(binary) or '\n' in str(binary): raise ValueError('Unsupported installation path')
        body = '@echo off\r\n"' + str(binary) + '" %*\r\n'
    else:
        import shlex
        body = '#!/bin/sh\nexec ' + shlex.quote(str(binary)) + ' "$@"\n'
    temp = path.with_suffix('.tmp')
    temp.write_text(body); temp.chmod(0o700); os.replace(temp,path)


def main(argv=None):
    p=argparse.ArgumentParser(description='Install or update a reviewed Dot Companion source tree')
    p.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument('--root',type=Path,default=Path.home()/'.local/share/dot-companion')
    p.add_argument('--rollback',action='store_true')
    a=p.parse_args(argv); root=a.root.expanduser().resolve(); source=a.source.expanduser().resolve()
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    manifest=root/'installation.json'
    state=json.loads(manifest.read_text()) if manifest.exists() else {}
    def runtime(ident):
        if not isinstance(ident,str) or not ident or Path(ident).name!=ident: raise ValueError('Invalid installed runtime')
        target=root/'runtimes'/ident
        if not target.is_dir() or target.is_symlink(): raise ValueError('Installed runtime is unavailable')
        return target
    if a.rollback:
        previous=state.get('previous'); target=runtime(previous)
        launcher(root,target)
        state['current'],state['previous']=previous,state.get('current')
    else:
        for name in ('pyproject.toml','requirements.lock','companion/server.py'):
            if not (source/name).is_file(): raise ValueError('Choose a complete, reviewed source distribution')
        # Never update a running interpreter in place or touch the separate user state.
        ident=time.strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]
        target=root/'runtimes'/ident
        subprocess.run([sys.executable,'-m','venv',str(target)],check=True)
        python=target/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        try:
            subprocess.run([str(python),'-m','pip','install','--disable-pip-version-check','--no-cache-dir','-r',str(source/'requirements.lock')],check=True)
            subprocess.run([str(python),'-m','pip','install','--disable-pip-version-check','--no-cache-dir','--no-deps',str(source)],check=True)
            subprocess.run([str(python),'-m','companion.server','doctor','--home',str(root/'installation-check'),'--json'],check=True,cwd=root)
        except BaseException:
            # This invocation's incomplete runtime only. Never remove an older installation.
            shutil.rmtree(target)
            raise
        launcher(root,target)
        state={'current':ident,'previous':state.get('current'),
               'source':str(source),'lock_sha256':hashlib.sha256((source/'requirements.lock').read_bytes()).hexdigest()}
    temporary=manifest.with_suffix('.tmp');temporary.write_text(json.dumps(state,indent=2));temporary.chmod(0o600);os.replace(temporary,manifest)
    print('Ready: '+str(root/('dot-companion.cmd' if os.name=='nt' else 'dot-companion')))
    print('Quit and reopen Companion to use this runtime. Existing conversations are unchanged.')
    print('If a background service is installed, remove and reinstall its definition with the new launcher.')


if __name__=='__main__':main()
