"""Inspect built archives without extracting or importing package code."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
import zipfile

FORBIDDEN = {'.venv', '.runtime', 'reference-local', '__pycache__', '.git', 'node_modules'}
SECRET = re.compile(rb'dot_live_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{30,}|[0-9]{8,}:[A-Za-z0-9_-]{30,}')
TEXT = {'.py','.md','.json','.js','.css','.html','.swift','.c','.toml','.txt','.yml','.lock','.in','.cjs'}

def check(path):
    if path.suffix=='.whl':
        with zipfile.ZipFile(path) as archive: files={n:archive.read(n) for n in archive.namelist() if not n.endswith('/')}
    else:
        with tarfile.open(path,'r:gz') as archive:
            entries=archive.getmembers()
            if any(not (m.isfile() or m.isdir()) for m in entries):raise ValueError('Archive contains links or special files')
            files={m.name:archive.extractfile(m).read() for m in entries if m.isfile()}
    for name,data in files.items():
        p=PurePosixPath(name)
        if p.is_absolute() or '..' in p.parts or FORBIDDEN.intersection(p.parts) or p.suffix in {'.sqlite','.db','.pyc'} or p.name in {'config.json','launch-url.txt','.env'}:
            raise ValueError('Private or generated path in package: '+name)
        if p.suffix in TEXT or p.name in {'METADATA','PKG-INFO','LICENSE'}:
            if SECRET.search(data):raise ValueError('Credential-shaped content in '+name)
            if (b'/' + b'Users/') in data:raise ValueError('Personal filesystem path in '+name)
    for required in ('companion/server.py','companion/static/index.html','companion/static/companion-ui.css','companion/native_source/ComputerHelper.swift','OpenClaw-MIT.txt'):
        if not any(n.endswith(required) for n in files):raise ValueError('Missing '+required)
    avatars=[n for n in files if '/avatars/' in n and n.endswith('.png')]
    if len(avatars)!=20:raise ValueError('Expected twenty original portraits')
    return {'file':path.name,'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'entries':len(files),'portraits':len(avatars),'scan':'passed'}

if __name__=='__main__':
    archives=sorted(Path(sys.argv[1] if len(sys.argv)>1 else 'dist').glob('*.whl'))+sorted(Path(sys.argv[1] if len(sys.argv)>1 else 'dist').glob('*.tar.gz'))
    if not archives:raise SystemExit('No distributions found')
    print(json.dumps([check(p) for p in archives],indent=2))
