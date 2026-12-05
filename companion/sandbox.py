"""Opt-in container boundary for shell commands, never a silent host fallback."""
import re
import shutil
import uuid
from pathlib import Path


def command_argv(command, workspace, image, network=False):
    if not shutil.which('docker'):
        raise ValueError('Start Docker before running a sandboxed command')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._/:@-]{0,255}', image):
        raise ValueError('Choose a valid, preferably digest-pinned container image')
    path = Path(workspace).resolve()
    if not path.is_dir() or ',' in str(path):
        raise ValueError('Choose an existing workspace without commas in its path')
    name = 'dot-task-' + uuid.uuid4().hex
    args = ['docker', 'run', '--rm', '--pull=never', '--name', name,
            '--network=' + ('bridge' if network else 'none'), '--cap-drop=ALL',
            '--security-opt=no-new-privileges', '--read-only', '--pids-limit=128',
            '--memory=512m', '--cpus=1', '--tmpfs', '/tmp:rw,noexec,nosuid,size=64m',
            '--mount', f'type=bind,src={path},dst=/workspace', '-w', '/workspace',
            image, '/bin/sh', '-lc', command]
    return name, args
