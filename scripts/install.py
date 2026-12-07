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


def run_step(command, root, label):
    """Keep package-manager output in a private log, with actionable failures."""
    log = root / 'install.log'
    with log.open('a') as output:
        log.chmod(0o600)
        output.write('\n' + label + '\n'); output.flush()
        result = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT, cwd=root)
    if result.returncode:
        raise RuntimeError(label + ' failed. Details are in ' + str(log) + '. Your previous installation is unchanged. Retry the installer after resolving the error.')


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
    p.add_argument('--release-id', default='', help='Verified release digest, supplied by the bootstrap installer')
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
        state['release_id'],state['previous_release_id']=state.get('previous_release_id',''),state.get('release_id','')
    else:
        for name in ('pyproject.toml','requirements.lock','companion/server.py'):
            if not (source/name).is_file(): raise ValueError('Choose a complete, reviewed source distribution')
        if a.release_id and state.get('release_id') == a.release_id:
            target = runtime(state.get('current'))
            binary = target / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
            if binary.is_file():
                run_step([str(binary), '-m', 'companion.server', 'doctor', '--home', str(root/'installation-check'), '--json'], root, 'Checking the existing installation')
                launcher(root, target)
                print('Companion is already up to date. Your conversations are ready.', flush=True)
                return
        # Never update a running interpreter in place or touch the separate user state.
        ident=time.strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]
        target=root/'runtimes'/ident
        python=target/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        try:
            run_step([sys.executable,'-m','venv',str(target)], root, 'Preparing your private environment')
            run_step([str(python),'-m','pip','install','--disable-pip-version-check','--no-cache-dir','--only-binary=:all:','-r',str(source/'requirements.lock')], root, 'Installing Companion dependencies')
            run_step([str(python),'-m','pip','install','--disable-pip-version-check','--no-cache-dir','--no-deps',str(source)], root, 'Installing Companion')
            run_step([str(python),'-m','companion.server','doctor','--home',str(root/'installation-check'),'--json'], root, 'Checking the installation')
        except BaseException:
            # This invocation's incomplete runtime only. Never remove an older installation.
            if target.exists(): shutil.rmtree(target)
            raise
        launcher(root,target)
        state={'current':ident,'previous':state.get('current'),
               'source':str(source),'lock_sha256':hashlib.sha256((source/'requirements.lock').read_bytes()).hexdigest(),
               'release_id': a.release_id, 'previous_release_id': state.get('release_id','')}
    temporary=manifest.with_suffix('.tmp');temporary.write_text(json.dumps(state,indent=2));temporary.chmod(0o600);os.replace(temporary,manifest)
    print('Ready: '+str(root/('dot-companion.cmd' if os.name=='nt' else 'dot-companion')))
    if state.get('previous'):
        print('If Companion is running, quit and reopen it to use this update. Existing conversations are unchanged.')
        print('If a login service is installed, reinstall its definition with the new launcher.')


if __name__=='__main__':
    try:
        # A concurrent installer must not race publication or rollback.
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument('--root', type=Path, default=Path.home()/'.local/share/dot-companion')
        known, _ = parser.parse_known_args()
        root = known.root.expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = root / '.install-lock'
        try: lock.mkdir()
        except FileExistsError:
            raise RuntimeError('Another installer is running. If it was interrupted, confirm it has stopped and remove ' + str(lock)) from None
        try: main()
        finally: lock.rmdir()
    except (RuntimeError, ValueError, OSError) as exc:
        raise SystemExit('Setup paused: ' + str(exc))
