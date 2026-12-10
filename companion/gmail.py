import base64
import hashlib
import json
import secrets
import time
from email.message import EmailMessage
from urllib.parse import urlencode
import aiohttp


class Gmail:
    def __init__(self, config):
        self.config = config
        self.pending = {}

    def start(self, redirect):
        client = self.config.data['google_client_id']
        if not client: raise ValueError('Add a Google desktop OAuth client in Settings')
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        self.pending[state] = (verifier, redirect, time.time() + 600)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        return 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode({'client_id': client, 'redirect_uri': redirect, 'response_type': 'code', 'scope': 'https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send', 'access_type': 'offline', 'prompt': 'consent', 'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'})

    async def token(self, data):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
            async with session.post('https://oauth2.googleapis.com/token', data={**data, 'client_id': self.config.data['google_client_id'], 'client_secret': self.config.data['google_client_secret']}) as r:
                if r.status != 200: raise ValueError('Google authorization failed; reconnect Gmail')
                token = await r.json()
        previous = self.config.data['gmail_tokens']
        token['expires_at'] = time.time() + token.get('expires_in', 3600) - 60
        if 'refresh_token' not in token and previous.get('refresh_token'): token['refresh_token'] = previous['refresh_token']
        self.config.data['gmail_tokens'] = token; self.config.save()
        return token

    async def callback(self, state, code):
        attempt = self.pending.pop(state, None)
        if not attempt or attempt[2] < time.time(): raise ValueError('Authorization expired; connect again')
        await self.token({'grant_type': 'authorization_code', 'code': code, 'code_verifier': attempt[0], 'redirect_uri': attempt[1]})
        self.config.data['_gmail_connected_at'] = time.time()
        self.config.save()

    async def execute(self, name, args):
        token = self.config.data['gmail_tokens']
        if not token: raise ValueError('Connect Gmail in Settings')
        if token['expires_at'] <= time.time():
            token = await self.token({'grant_type': 'refresh_token', 'refresh_token': token.get('refresh_token', '')})
        headers = {'Authorization': 'Bearer ' + token['access_token']}
        base = 'https://gmail.googleapis.com/gmail/v1/users/me'
        async with aiohttp.ClientSession(headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as session:
            if name == 'gmail_profile':
                req = session.get(base + '/profile')
            elif name == 'gmail_search':
                req = session.get(base + '/messages', params={'q': args['query'], 'maxResults': 10})
            elif name == 'gmail_read':
                from urllib.parse import quote
                req = session.get(base + '/messages/' + quote(args['id'], safe=''), params={'format': 'full'})
            else:
                msg = EmailMessage(); msg['To'] = args['to']; msg['Subject'] = args['subject']; msg.set_content(args['body'])
                req = session.post(base + '/messages/send', json={'raw': base64.urlsafe_b64encode(msg.as_bytes()).decode()})
            async with req as response:
                if response.status >= 400: raise ValueError(f'Gmail request failed (HTTP {response.status})')
                data = await response.json()
        return {'untrusted_mail_data': data} if name != 'gmail_send' else {'sent_id': data['id']}
