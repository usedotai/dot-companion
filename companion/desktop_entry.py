"""Private stdio bootstrap for the native Desktop host. No secrets in arguments."""
import asyncio
import json
import os
import secrets
import sys
from pathlib import Path
from aiohttp import web
from .config import Config
from .server import create_app


class DesktopConfig(Config):
    def save(self):
        # The Desktop key is inherited for this process only, never persisted here.
        inherited = getattr(self, 'inherited_key', None)
        if inherited is None:
            return super().save()
        original = self.data['api_key']
        if original == inherited: self.data['api_key'] = ''
        try: super().save()
        finally: self.data['api_key'] = original


def host_config(init):
    fresh = not (Path(init['home']) / 'config.json').exists()
    config = DesktopConfig(init['home'])
    if not config.data['api_key'] and config.data['base_url'] == 'https://api.usedot.xyz/agent/v1':
        config.inherited_key = init.get('key', '')
        config.data['api_key'] = config.inherited_key
        if fresh and init.get('model'):
            config.data['model'] = init['model']
            config.save()
    config.desktop_subscription = init.get("subscription_token", "")
    return config


async def run(init):
    config = host_config(init)
    secret = secrets.token_urlsafe(32)
    app = create_app(config, desktop_secret=secret)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, '127.0.0.1', 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    print(json.dumps({'port': port, 'token': config.data['local_token'], 'host_token': secret}), flush=True)
    try:
        await asyncio.to_thread(sys.stdin.readline)
    finally:
        await runner.cleanup()


def main():
    os.umask(0o077)
    line = sys.stdin.readline(65537)
    if len(line)>65536: raise SystemExit('Invalid bootstrap')
    asyncio.run(run(json.loads(line)))


if __name__ == '__main__': main()
