"""Saved configuration is not proof of working access."""
import asyncio
import hashlib
import json
import time
from .model import uses_dot_api
from .providers import model_configured

FIELDS = {
    'model': ('base_url', 'api_key', 'model', 'api_protocol'),
    'search': ('search_key', 'search_url', 'base_url', 'api_key', 'model'),
    'telegram': ('telegram_token',),
    'gmail': ('google_client_id', 'gmail_tokens'),
    'browser': ('browser_enabled',),
}


class Connections:
    def __init__(self, runtime, telegram):
        self.runtime, self.telegram = runtime, telegram
        self.active = set()

    def fingerprint(self, service):
        data = self.runtime.config.data
        values = [data.get(k) for k in FIELDS[service]]
        if service == 'gmail':
            token = data.get('gmail_tokens', {})
            values = [data.get('google_client_id'), token.get('refresh_token') or token.get('access_token')]
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()

    def states(self):
        data, store = self.runtime.config.data, self.runtime.store
        configured = {'model': model_configured(data), 'search': bool(data['search_key'] or data['search_url'] or (data['api_key'] and uses_dot_api(self.runtime.config))),
                      'telegram': bool(data['telegram_token']), 'gmail': bool(data['gmail_tokens']), 'browser': data['browser_enabled']}
        result = {}
        for service in FIELDS:
            row = store.one('SELECT * FROM connection_checks WHERE service=?', (service,))
            valid = row and row['fingerprint'] == self.fingerprint(service)
            result[service] = {'configured': configured[service],
                'status': 'checking' if service in self.active else row['status'] if valid else 'not_connected',
                'checked': row['checked'] if valid else None, 'error': row['error'] if valid else None}
        return result

    async def check(self, service):
        if service not in FIELDS: raise ValueError('Unknown connection')
        if service in self.active: raise ValueError('This connection is already being checked')
        if not self.states()[service]['configured']: raise ValueError('Configure this connection first')
        fingerprint = self.fingerprint(service)
        self.active.add(service)
        status, error = 'connected', None
        runtime = self.runtime
        try:
            async with asyncio.timeout(45):
                runtime = self.runtime
                if service == 'model':
                    answer = await runtime.model.complete([{'role': 'user', 'content': 'Reply with OK only.'}], runtime.config.data['model'])
                    if not answer.get('content'): raise ValueError('The model returned no text')
                elif service == 'search': await runtime.tools.search.query('Python official documentation', runtime.config.data['model'])
                elif service == 'telegram': await self.telegram.api('getMe', {})
                elif service == 'gmail': await runtime.gmail.execute('gmail_profile', {})
                elif service == 'browser':
                    result = runtime.tools.browser_status()
                    if not result['available']: raise ValueError(result['message'])
                    # Check startup and shutdown against a temporary isolated profile.
                    import tempfile
                    from playwright.async_api import async_playwright
                    with tempfile.TemporaryDirectory(prefix='dot-browser-check-') as home:
                        async with async_playwright() as browser:
                            context = await browser.chromium.launch_persistent_context(home, channel='chrome', headless=True)
                            await context.close()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            status, error = 'needs_attention', runtime.safe_error(exc) if str(exc) else 'Connection check timed out. Try again.'
        finally:
            self.active.discard(service)
        self.runtime.store.run('INSERT OR REPLACE INTO connection_checks VALUES(?,?,?,?,?)', (service, fingerprint, status, time.time(), error))
        return self.states()[service]
