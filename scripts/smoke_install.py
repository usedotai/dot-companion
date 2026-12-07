"""Exercise the installed app using disposable state and normal process teardown."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    manifest = json.loads((root/'installation.json').read_text())
    python = root/'runtimes'/manifest['current']/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix='companion-install-smoke-') as name:
        home = Path(name)/'state'
        with (Path(name)/'server.log').open('w+') as log:
            process = subprocess.Popen([str(python), '-m', 'companion.server', '--home', str(home), '--port', str(port)], stdout=log, stderr=log)
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                deadline = time.monotonic() + 30
                while True:
                    if process.poll() is not None:
                        log.seek(0); raise RuntimeError('Installed server exited: ' + log.read())
                    try:
                        with opener.open(f'http://127.0.0.1:{port}/', timeout=1) as response:
                            assert response.status == 200
                            assert 'onboarding' in response.read().decode()
                        break
                    except (OSError, AssertionError):
                        if time.monotonic() >= deadline: raise
                        time.sleep(.1)
                config = json.loads((home/'config.json').read_text())
                request = urllib.request.Request(f'http://127.0.0.1:{port}/api/state', headers={'Authorization':'Bearer '+config['local_token']})
                with opener.open(request, timeout=3) as response: state = json.load(response)
                assert state['config']['onboarding_complete'] is False
                assert not state['config']['connected']
                assert not state['tasks']
                request = urllib.request.Request(f'http://127.0.0.1:{port}/instance?nonce='+'a'*64)
                with opener.open(request, timeout=3) as response: proof = json.load(response)
                assert len(proof['proof']) == 64 and config['local_token'] not in json.dumps(proof)
                print(json.dumps({'installed_http':200, 'fresh_onboarding':True, 'model_connected':False, 'tasks':0, 'instance_proof':True}))
            finally:
                process.terminate()
                try: process.wait(timeout=15)
                except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)


if __name__ == '__main__': main()
