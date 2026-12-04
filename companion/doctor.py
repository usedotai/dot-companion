"""Local diagnostics. Does not create state, request permissions or call models."""
import argparse
from contextlib import closing
import importlib.util
import json
import os
import platform
import shutil
import sqlite3
from pathlib import Path
from .providers import model_configured


def inspect(home):
    home = Path(home).expanduser().resolve()
    checks = []
    def add(name, status, detail): checks.append({'name': name, 'status': status, 'detail': detail})
    add('Python', 'ok', platform.python_version())
    add('Platform', 'ok' if platform.system() == 'Darwin' else 'limited', platform.system())
    add('State', 'ok' if home.is_dir() else 'not_created', 'Present' if home.is_dir() else 'Start Companion to create local state')
    path = home / 'config.json'
    data = {}
    if path.exists():
        try: data = json.loads(path.read_text())
        except (ValueError, OSError): add('Configuration', 'error', 'Configuration could not be read')
        if os.name == 'posix': add('File permissions', 'ok' if not path.stat().st_mode & 0o077 else 'needs_attention', 'Configuration should be readable only by its owner')
    add('Model', 'configured' if model_configured(data) else 'not_connected', 'Test in Connections')
    for label, key in [('Telegram','telegram_token'), ('Gmail','gmail_tokens')]:
        add(label, 'configured' if data.get(key) else 'not_connected', 'Test in Connections' if data.get(key) else 'Not configured')
    dbpath = home / 'companion.sqlite'
    if dbpath.exists():
        try:
            # Immutable mode cannot create WAL/SHM files; online uncheckpointed rows are not inspected.
            with closing(sqlite3.connect(dbpath.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
                version = db.execute('PRAGMA user_version').fetchone()[0]
            add('Database', 'ok', 'Readable checkpoint; schema ' + str(version))
        except sqlite3.Error: add('Database', 'needs_attention', 'Database could not be inspected read-only')
    add('Browser tools', 'ok' if importlib.util.find_spec('playwright') else 'not_installed', 'Optional browser extra')
    add('Chrome', 'ok' if Path('/Applications/Google Chrome.app').exists() or shutil.which('google-chrome') else 'not_installed', 'Uses a separate profile')
    if platform.system() == 'Darwin':
        add('Native build tools', 'ok' if Path('/Library/Developer/CommandLineTools/usr/bin/swiftc').exists() or Path('/Applications/Xcode.app').exists() else 'needs_attention', 'Source installation requires Apple developer tools')
        add('Computer access', 'not_tested', 'Open This computer to verify permissions; diagnostics do not capture your screen')
    return {'version': 1, 'checks': checks}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Check Dot Companion without changing local state')
    parser.add_argument('--home', default=str(Path.home()/'.dot-companion'))
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    result = inspect(args.home)
    if args.json: print(json.dumps(result, indent=2))
    else:
        for item in result['checks']: print(f"{item['name']}: {item['status']}\n  {item['detail']}")


if __name__ == '__main__': main()
