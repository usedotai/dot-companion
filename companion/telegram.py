import asyncio
import hashlib
import json
import secrets
import time
import re
from contextvars import ContextVar
from pathlib import Path
import aiohttp
from .store import encode
from .voice import Voice, VoiceError, MAX_AUDIO_BYTES
from .telegram_replies import TelegramReplies, rich_text

navigation_target = ContextVar('telegram_navigation', default=None)


class DeliveryRejected(ValueError):
    pass

class TelegramRateLimited(DeliveryRejected):
    def __init__(self, retry_after):
        super().__init__('Telegram is busy. Delivery will retry shortly.')
        self.retry_after = max(1, min(int(retry_after), 300))


def utf16_length(value):
    return len(value.encode('utf-16-le')) // 2


def telegram_excerpt(value, limit):
    """Telegram counts UTF-16 code units, including astral emoji as two."""
    if utf16_length(value) <= limit: return value
    return value.encode('utf-16-le')[:(limit - 1) * 2].decode('utf-16-le', errors='ignore') + '…'


def model_label(model):
    label = model.get('name') or model.get('display_name')
    if label and label != model['id']: return str(label)
    label = model['id'].removeprefix('dot-').replace('-', ' ').title()
    return re.sub(r'\b(K[23]) (\d)\b', r'\1.\2', label)


class Telegram:
    def __init__(self, runtime):
        self.runtime, self.store, self.config = runtime, runtime.store, runtime.config
        self.worker = None
        self.last_error = None
        self.outbox_lock = asyncio.Lock()
        self.handling_updates = 0
        self.voice = Voice(self.config)
        self.replies = TelegramReplies(self)
        from .telegram_buffer import TelegramBuffer
        self.intake = TelegramBuffer(self)
        from .telegram_media import TelegramMedia
        self.media = TelegramMedia(self)
        from .telegram_route import ensure_route
        ensure_route(self)
        self.store.run("UPDATE deliveries SET status='unknown',error='Delivery interrupted; confirm in Telegram before retrying.' WHERE status='sending'")

    def kv(self, key, default=None):
        r = self.store.one('SELECT value FROM kv WHERE key=?', ('tg:' + key,))
        return json.loads(r['value']) if r else default

    def put(self, key, value):
        self.store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', ('tg:' + key, encode(value)))

    def pairing(self):
        code = secrets.token_urlsafe(12)
        self.put('pair', {'hash': hashlib.sha256(code.encode()).hexdigest(), 'expires': time.time() + 300})
        return {'command': '/start ' + code, 'expires_in': 300}

    async def api(self, method, data):
        token = self.config.data['telegram_token']
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
            async with session.post('https://api.telegram.org/bot' + token + '/' + method, json=data, allow_redirects=False) as r:
                result = await r.json()
                if not result.get('ok'):
                    if result.get('error_code') == 429:
                        raise TelegramRateLimited(result.get('parameters',{}).get('retry_after',5))
                    if method == 'editMessageText' and 'message is not modified' in result.get('description','').lower():
                        return {'message_id':data.get('message_id')}
                    if method == 'deleteMessage' and 'message to delete not found' in result.get('description','').lower():
                        return True
                    raise DeliveryRejected('Telegram rejected the request. Check the bot token and chat access.')
                return result['result']

    async def send(self, chat, text, buttons=None):
        data = {'chat_id': chat, 'text': rich_text(telegram_excerpt(text, 4000) or 'No text returned.'), 'parse_mode':'HTML', 'link_preview_options':{'is_disabled':True}}
        if buttons: data['reply_markup'] = {'inline_keyboard': buttons}
        target = navigation_target.get()
        if target and target[0] == str(chat):
            data['message_id'] = target[1]
            data.setdefault('reply_markup', {'inline_keyboard':self.footer()})
            return await self.api('editMessageText',data)
        return await self.api('sendMessage', data)

    def footer(self): return [[{'text':'Menu', 'callback_data':'cmd:/menu'}]]

    def nav(self, chat, label, command):
        ref=secrets.token_hex(8)
        self.put('nav:'+ref, {'chat':str(chat),'command':command,'expires':time.time()+86400})
        return {'text':telegram_excerpt(label,55),'callback_data':'nav:'+ref}

    def menu(self):
        return [[{'text': 'New chat', 'callback_data': 'cmd:/new'}, {'text': 'Projects', 'callback_data': 'cmd:/projects'}],
                [{'text': 'Models', 'callback_data': 'cmd:/models'}, {'text': 'Tasks', 'callback_data': 'cmd:/tasks'}],
                [{'text': 'Computer', 'callback_data': 'cmd:/computer'}, {'text': 'Memory', 'callback_data': 'cmd:/memory'}],
                [{'text': 'Voice', 'callback_data':'cmd:/voice'}, {'text':'Shorten context','callback_data':'cmd:/compact'}]]

    async def download_voice(self, voice):
        if not isinstance(voice, dict) or not isinstance(voice.get('file_id'), str):
            raise ValueError('This voice message is unavailable.')
        if voice.get('file_size', 0) > MAX_AUDIO_BYTES or voice.get('duration', 0) > 120:
            raise ValueError('Send a voice message shorter than two minutes and 20 MB.')
        file = await self.api('getFile', {'file_id': voice['file_id']})
        path = file.get('file_path', '')
        if not isinstance(path, str) or not re.fullmatch(r'[A-Za-z0-9_./-]+', path) or any(x in {'', '.', '..'} for x in path.split('/')):
            raise ValueError('Telegram returned an invalid voice file.')
        if file.get('file_size', 0) > MAX_AUDIO_BYTES:
            raise ValueError('The voice message exceeds 20 MB.')
        url = 'https://api.telegram.org/file/bot' + self.config.data['telegram_token'] + '/' + path
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
                async with session.get(url, allow_redirects=False) as response:
                    if response.status != 200: raise ValueError('The voice message could not be downloaded.')
                    audio = bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        audio.extend(chunk)
                        if len(audio) > MAX_AUDIO_BYTES: raise ValueError('The voice message exceeds 20 MB.')
                    return bytes(audio)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            raise ValueError('Voice download interrupted. Send the message again.') from None

    async def incoming_voice(self, update, message):
        if not self.voice.status()['transcription']:
            raise ValueError('Enable voice and choose a transcription model in Companion first.')
        key = 'voice-transcript:' + str(update['update_id'])
        cached = self.kv(key)
        if cached is not None: return cached
        audio = await self.download_voice(message['voice'])
        result = await self.voice.transcribe(audio, 'telegram.ogg', message['voice'].get('mime_type', 'audio/ogg'))
        self.put(key, result['text'])
        return result['text']

    async def handle(self, update):
        callback=update.get('callback_query') or {}; message=callback.get('message') or {}
        data=callback.get('data','')
        target=(str(message.get('chat',{}).get('id')),message.get('message_id')) if data.startswith(('cmd:','nav:','computer:','page:')) and message.get('message_id') else None
        token=navigation_target.set(target)
        self.handling_updates += 1
        try:
            if 'edited_message' in update:
                from .telegram_edits import accept_edit
                return await accept_edit(self, update)
            if 'message_reaction' in update:
                from .telegram_reactions import accept_reaction
                return accept_reaction(self, update)
            return await self._handle(update)
        finally:
            self.handling_updates -= 1
            navigation_target.reset(token)

    def authorized_sender(self, update):
        callback = update.get('callback_query') or {}
        message = callback.get('message') or update.get('message') or update.get('edited_message') or {}
        sender = callback.get('from') or message.get('from') or {}
        chat = message.get('chat') or {}
        owner = self.store.one('SELECT * FROM channels WHERE id=?', ('telegram:' + str(chat.get('id')),))
        return bool(chat.get('type') == 'private' and owner and owner['user_id'] == str(sender.get('id')))

    def quoted_target(self, chat, room, message):
        quoted = (message.get('reply_to_message') or {}).get('message_id')
        if not isinstance(quoted, int): return None, None
        delivery = self.store.one('SELECT e.* FROM deliveries d JOIN events e ON e.seq=d.event WHERE d.destination=? AND d.message_id=? ORDER BY e.seq DESC LIMIT 1', (chat, quoted))
        if not delivery: return None, None
        if delivery['room'] != room:
            raise ValueError('That message belongs to another project. Open that project before replying.')
        if delivery['kind'] == 'question':
            return None, json.loads(delivery['data']).get('id')
        if delivery['kind'] == 'assistant.final':
            for row in self.store.rows('SELECT id,body FROM messages WHERE room=? AND task=? ORDER BY id DESC', (room,delivery['task'])):
                body = json.loads(row['body'])
                if body.get('role') == 'assistant' and not body.get('tool_calls'):
                    return row['id'], None
        return None, None

    async def _handle(self, update):
        callback = update.get('callback_query')
        msg = callback.get('message', {}) if callback else update.get('message', {})
        user = callback.get('from', {}) if callback else msg.get('from', {})
        if msg.get('chat', {}).get('type') != 'private': return
        chat, user_id = str(msg['chat']['id']), str(user['id'])
        text = callback.get('data', '') if callback else msg.get('text', '')
        owner = self.store.one('SELECT * FROM channels WHERE id=?', ('telegram:' + chat,))
        if not owner:
            attempt = self.kv('pair', {})
            code = text.removeprefix('/start ').strip()
            if not text.startswith('/start ') or attempt.get('expires', 0) < time.time() or not secrets.compare_digest(hashlib.sha256(code.encode()).hexdigest(), attempt.get('hash', '')): return
            workspace = self.config.home / 'projects' / 'telegram'; workspace.mkdir(parents=True, exist_ok=True)
            room = self.store.room('Telegram', workspace)
            self.store.run('INSERT INTO channels VALUES(?,?,?,?)', ('telegram:' + chat, user_id, room, time.time()))
            self.put('pair', {})
            text = 'Connected to ' + self.config.data.get('name', 'Dot') + '.'
            if not self.config.data['computer_enabled']: text += '\nComputer access is off. Choose Computer to finish setup.'
            await self.send(chat, text, self.menu()); return
        if owner['user_id'] != user_id: return
        room = owner['room']
        incoming='incoming:telegram:'+str(update.get('update_id'))
        if not callback and not text.startswith('/') and self.store.one('SELECT key FROM kv WHERE key=?',(incoming,)):
            return
        if not callback:
            from .telegram_intake import is_stop, unsupported_attachment
            if is_stop(text) and not msg.get('reply_to_message'):
                # This is a local cancellation, never an instruction queued behind a tool.
                if self.store.one('SELECT key FROM kv WHERE key=?', (incoming,)): return
                buffered = self.intake.cancel(chat) + self.media.cancel(chat)
                tasks = self.store.rows("SELECT id FROM tasks WHERE room=? AND status IN ('queued','running','waiting','paused')", (room,))
                for task in tasks: self.runtime.cancel(task['id'])
                self.store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', (incoming, 'stopped'))
                await self.send(chat, 'Stopped.' if tasks or buffered else 'Nothing is running.', self.footer())
                return
            if msg.get('photo') or msg.get('document'):
                await self.media.offer(update)
                return
            if unsupported_attachment(msg):
                # Never silently ignore a file or pretend its caption is the file content.
                self.store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', (incoming, 'unsupported_attachment'))
                await self.send(chat, 'I can’t read this attachment from Telegram yet. Send the relevant text, or save the file in your Companion project.')
                return
        if not callback and msg.get('voice'):
            # A replayed update must not trigger another paid transcription.
            if self.store.one('SELECT value FROM kv WHERE key=?', ('incoming:telegram:' + str(update['update_id']),)):
                return
            text = await self.incoming_voice(update, msg)
            ident = self.runtime.submit(room, text, source='telegram:' + str(update['update_id']), model=self.kv('model:' + chat))
            if type(msg.get('message_id')) is int:
                self.put('origin:' + ident, {'chat':chat, 'message_id':msg['message_id'], 'route':self.intake.route_identity()})
            self.store.run('DELETE FROM kv WHERE key=?', ('tg:voice-transcript:' + str(update['update_id']),))
            return
        if callback:
            await self.api('answerCallbackQuery', {'callback_query_id': callback['id']})
            if text.startswith('page:'):
                from .telegram_pages import turn_page
                return await turn_page(self, chat, text)
            if text.startswith('nav:'):
                choice=self.kv(text,{})
                if choice.get('chat') != chat or choice.get('expires',0)<time.time():
                    return await self.send(chat,'Choose an option.',self.menu())
                text='cmd:'+choice['command']
            if text.startswith('answer:'):
                reference = text.split(':', 1)[1]
                choice = self.kv('choice:' + reference)
                if not choice: raise ValueError('This choice is no longer available')
                actual = self.store.one('SELECT t.room FROM actions a JOIN tasks t ON t.id=a.task WHERE a.id=?', (choice['id'],))
                if not actual or not self.owns_room(chat, actual['room']): raise ValueError('This question belongs to another conversation')
                self.runtime.answer(choice['id'], choice['answer'], choice['fingerprint'])
                await self.api('deleteMessage', {'chat_id': chat, 'message_id': msg['message_id']})
                return
            if text.startswith('decision:'):
                parts = text.split(':')
                if len(parts) != 3 or parts[2] not in {'yes', 'no', 'task'}: raise ValueError('Invalid approval choice')
                _, reference, decision = parts
                action = self.kv('approval:' + reference)
                if not action: raise ValueError('Approval is no longer available')
                actual = self.store.one('SELECT t.room FROM actions a JOIN tasks t ON t.id=a.task WHERE a.id=?', (action['id'],))
                if not actual or not self.owns_room(chat, actual['room']): raise ValueError('This approval belongs to another conversation')
                if decision == 'task' and not action.get('task_scope'): raise ValueError('Task access was not offered')
                await self.runtime.computer_grants.approve(action['id'], decision != 'no', action['fingerprint'], 'task_app' if decision == 'task' else None)
                await self.api('deleteMessage', {'chat_id': chat, 'message_id': msg['message_id']}); return
            if text == 'computer:connect':
                status = await self.runtime.tools.computer_status()
                if not status.get('ready'): raise ValueError('On your Mac, open Companion > Settings > Advanced > Computer access and finish macOS setup first.')
                self.config.update({'computer_enabled': True})
                await self.send(chat, 'Computer connected.', self.menu())
                return
            text = text.removeprefix('cmd:')
        if text in {'/start', '/menu'}:
            self.put('input:'+chat,None)
            await self.send(chat, self.config.data.get('name','Dot'), self.menu())
        elif text == '/help':
            await self.send(chat, 'Send a task, or choose below.\n/new · /project name · /projects · /use id\n/models · /model id · /tasks · /cancel id\n/steer message · /compact · /memory\n/answer text · /resume id · /voice · /computer', self.menu())
        elif text == '/computer':
            await self.computer_menu(chat)
        elif text == '/voice':
            await self.send(chat, 'Spoken replies are ' + ('on.' if self.kv('spoken:' + chat, False) else 'off.'),
                            [[{'text': 'Turn on', 'callback_data': 'cmd:/voice on'}, {'text': 'Turn off', 'callback_data': 'cmd:/voice off'}]] + self.footer())
        elif text in {'/voice on', '/voice off'}:
            if text == '/voice on' and not self.voice.status()['speech']:
                raise ValueError('Enable voice and choose a speech model in Companion first.')
            self.put('spoken:' + chat, text == '/voice on')
            await self.send(chat, 'Spoken replies ' + ('on.' if text == '/voice on' else 'off.'), self.menu())
        elif text == '/project':
            self.put('input:'+chat, {'kind':'project','expires':time.time()+300})
            await self.send(chat,'What should the project be called?',self.footer())
        elif text == '/new' or text.startswith('/project '):
            name = text[9:].strip() if text.startswith('/project ') else 'New chat'
            if not name or len(name) > 80 or any(c in name for c in '/\\\x00') or name in {'.', '..'}: raise ValueError('Use a short project name')
            workspace = self.config.home / 'projects' / secrets.token_hex(6); workspace.mkdir(parents=True)
            room = self.store.room(name, workspace)
            self.store.run('UPDATE channels SET room=? WHERE id=?', (room, owner['id']))
            self.put('owned:' + chat, list(set(self.kv('owned:' + chat, []) + [owner['room'], room])))
            await self.send(chat, name, self.menu())
        elif text == '/projects':
            rooms = [r for r in self.store.rows('SELECT id,title FROM rooms ORDER BY created DESC') if self.owns_room(chat, r['id'])]
            buttons=[[self.nav(chat,r['title'],'/use '+r['id'])] for r in rooms[:20]]
            buttons += [[{'text':'Create project','callback_data':'cmd:/project'}]]+self.footer()
            await self.send(chat,'Projects',buttons)
        elif text.startswith('/use '):
            target = text[5:].strip()
            if not self.owns_room(chat, target): raise ValueError('Project not found')
            self.store.run('UPDATE channels SET room=? WHERE id=?', (target, owner['id'])); await self.send(chat, 'Conversation selected.', self.menu())
        elif text == '/models' or text.startswith('/models '):
            models = await self.runtime.model.models()
            entries=models.get('data',models.get('models',[]));page=int(text.split(' ',1)[1]) if ' ' in text else 0
            page=max(0,min(page,max(0,(len(entries)-1)//8)));current=self.kv('model:'+chat,self.config.data['model'])
            buttons=[[self.nav(chat,('✓ ' if m['id']==current else '')+model_label(m),'/model '+m['id'])] for m in entries[page*8:page*8+8]]
            pages=[]
            if page:pages.append(self.nav(chat,'Previous','/models '+str(page-1)))
            if (page+1)*8<len(entries):pages.append(self.nav(chat,'Next','/models '+str(page+1)))
            if pages:buttons.append(pages)
            await self.send(chat,'Choose a model',buttons+self.footer())
        elif text.startswith('/model '):
            model = text[7:].strip()
            models = await self.runtime.model.models()
            selected = next((m for m in models.get('data', models.get('models', [])) if m['id']==model),None)
            if not selected: raise ValueError('Model not available')
            self.put('model:' + chat, model); await self.send(chat, model_label(selected), self.menu())
        elif text == '/tasks':
            tasks = self.store.rows('SELECT id,prompt,status FROM tasks WHERE room=? ORDER BY created DESC LIMIT 8', (room,))
            buttons=[[self.nav(chat,t['prompt'][:45]+' · '+t['status'],'/task '+t['id'])] for t in tasks]
            await self.send(chat,'Recent tasks' if tasks else 'No tasks yet.',buttons+self.footer())
        elif text.startswith('/task '):
            ident=text[6:].strip();task=self.store.one('SELECT * FROM tasks WHERE id=?',(ident,))
            if not task or not self.owns_room(chat,task['room']):raise ValueError('Task not found')
            buttons=[]
            if task['status'] in {'running','waiting','queued'}:buttons.append([self.nav(chat,'Stop','/cancel '+ident)])
            if task['status'] in {'failed','paused'}:buttons.append([self.nav(chat,'Resume','/resume '+ident)])
            await self.send(chat,task['prompt']+'\n\n'+task['status'].capitalize(),buttons+[[{'text':'Back','callback_data':'cmd:/tasks'}]])
        elif text.startswith(('/cancel ', '/resume ')):
            ident = text.split(' ', 1)[1].strip()
            task = self.store.one('SELECT * FROM tasks WHERE id=?', (ident,))
            if not task or not self.owns_room(chat, task['room']): raise ValueError('Task not found')
            (self.runtime.cancel if text.startswith('/cancel') else self.runtime.resume)(ident)
            if callback: await self.send(chat,'Stopped.' if text.startswith('/cancel') else 'Resumed.',self.footer())
        elif text.startswith('/steer '):
            task = self.store.one("SELECT id FROM tasks WHERE room=? AND status IN ('running','waiting') ORDER BY created DESC LIMIT 1", (room,))
            if not task: raise ValueError('No active task')
            self.runtime.steer(task['id'], text[7:])
        elif text.startswith('/answer '):
            action = self.store.one("SELECT a.* FROM actions a JOIN tasks t ON t.id=a.task WHERE t.room=? AND a.name='ask_user' AND a.status='pending' ORDER BY a.expires DESC LIMIT 1", (room,))
            if not action: raise ValueError('No pending question')
            self.runtime.answer(action['id'], text[8:], action['fingerprint'])
        elif text == '/compact':
            if self.store.one("SELECT id FROM tasks WHERE room=? AND status IN ('running','waiting')", (room,)): raise ValueError('Wait for the current task before compacting')
            result = await self.runtime.compact(room)
            await self.send(chat, 'Context compacted.' if result['compacted'] else result['reason'], self.menu())
        elif text == '/memory':
            memory = self.store.rows("SELECT key,value FROM memories WHERE scope IN (?, 'user')", (room,))
            await self.send(chat, '\n'.join(m['key'] + ': ' + m['value'] for m in memory) or 'No saved memories.', self.menu())
        elif text.startswith('/'):
            await self.send(chat, 'Unknown command. Use /help.', self.menu())
        elif text:
            from .telegram_intake import quoted_prompt
            reply_to, question_id = self.quoted_target(chat, room, msg)
            pending=self.kv('input:'+chat)
            if pending and pending.get('expires',0)>time.time() and pending['kind']=='project':
                self.put('input:'+chat,None)
                return await self._handle({**update,'message':{**msg,'text':'/project '+text}})
            question=self.store.one("SELECT a.* FROM actions a JOIN tasks t ON t.id=a.task WHERE t.room=? AND a.name='ask_user' AND a.status='pending' ORDER BY a.expires DESC LIMIT 1",(room,))
            if msg.get('reply_to_message') and question:
                if question_id != question['id']:
                    raise ValueError('Reply to the pending question to answer it, or stop the task first.')
            if question_id and (not question or question_id != question['id']):
                raise ValueError('That question is already closed.')
            if question:
                self.runtime.answer(question['id'],text,question['fingerprint'])
                self.store.run('INSERT OR REPLACE INTO kv VALUES(?,?)',(incoming,question['task']))
                return
            active=self.store.one("SELECT id FROM tasks WHERE room=? AND status IN ('running','waiting') ORDER BY created DESC LIMIT 1",(room,))
            if active:
                self.runtime.steer(active['id'],quoted_prompt(text,msg))
                self.store.run('INSERT OR REPLACE INTO kv VALUES(?,?)',(incoming,active['id']))
                return
            ident = self.runtime.submit(room, text if reply_to else quoted_prompt(text,msg), source='telegram:' + str(update['update_id']), model=self.kv('model:' + chat), reply_to=reply_to)
            if type(msg.get('message_id')) is int:
                self.put('origin:' + ident, {'chat':chat, 'message_id':msg['message_id'], 'route':self.intake.route_identity()})

    async def computer_menu(self, chat):
        status = await self.runtime.tools.computer_status()
        buttons = [[{'text': 'Check again', 'callback_data': 'cmd:/computer'}, {'text': 'Menu', 'callback_data': 'cmd:/menu'}]]
        if status.get('error') or status.get('supported') is False:
            text = 'Computer access needs attention. Open Companion > Settings > Advanced > Computer access on your Mac.'
        elif status.get('ready'):
            if self.config.data['computer_enabled']:
                text = 'Computer connected. You can ask me to look at your screen or work in an app. Actions need your approval here.'
            else:
                text = 'Your Mac is ready. Connect it to request screenshots and app actions from this paired chat. Each action still needs approval.'
                buttons.insert(0, [{'text': 'Connect computer', 'callback_data': 'computer:connect'}])
        elif status.get('custom'):
            text = 'A custom computer executor is configured. Check its permissions in Companion on your Mac.'
        else:
            permissions = status.get('permissions', {})
            missing = [label for key,label in [('screen','Screen Recording'), ('accessibility','Accessibility')] if not permissions.get(key)]
            text = 'Finish computer setup on your Mac: Companion > Settings > Advanced > Computer access.'
            if missing: text += '\nAllow ' + ' and '.join(missing) + ', then check again here.'
            else: text += '\nRestart Companion after granting access, then check again here.'
        await self.send(chat, text, buttons)

    def owns_room(self, chat, room):
        owner = self.store.one('SELECT room FROM channels WHERE id=?', ('telegram:' + chat,))
        if owner and (owner['room'] == room or room in self.kv('owned:' + chat, [])): return True
        task = self.store.one('SELECT parent FROM tasks WHERE room=? AND parent IS NOT NULL LIMIT 1', (room,))
        if task:
            parent = self.store.one('SELECT room FROM tasks WHERE id=?', (task['parent'],))
            return bool(parent and self.owns_room(chat, parent['room']))
        return False

    async def document(self, chat, text):
        form = aiohttp.FormData(); form.add_field('chat_id', chat)
        form.add_field('document', text.encode(), filename='response.md', content_type='text/markdown')
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
            async with session.post('https://api.telegram.org/bot' + self.config.data['telegram_token'] + '/sendDocument', data=form, allow_redirects=False) as r:
                result = await r.json()
                if not result.get('ok'): raise DeliveryRejected('Telegram rejected the document')
                return result['result']

    async def audio(self, chat, payload):
        form = aiohttp.FormData()
        form.add_field('chat_id', chat)
        form.add_field('audio', payload['audio'], filename='reply.mp3', content_type='audio/mpeg')
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
            async with session.post('https://api.telegram.org/bot' + self.config.data['telegram_token'] + '/sendAudio', data=form, allow_redirects=False) as response:
                result = await response.json()
                if not result.get('ok'): raise DeliveryRejected('Telegram rejected the audio reply.')
                return result['result']

    async def upload(self, chat, path, name, photo=False, artifact_photo=False):
        original = Path(path)
        if original.is_symlink(): raise DeliveryRejected('Attachment is unavailable')
        path = original.resolve()
        folder = self.config.home / ('images' if photo and not artifact_photo else 'artifacts')
        if not path.is_relative_to(folder.resolve()) or not path.is_file() or path.stat().st_size > 10000000:
            raise DeliveryRejected('Attachment is unavailable or too large')
        field = 'photo' if photo else 'document'
        with path.open('rb') as file:
            form = aiohttp.FormData()
            form.add_field('chat_id', chat)
            form.add_field(field, file, filename=Path(name).name)
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
                async with session.post('https://api.telegram.org/bot'+self.config.data['telegram_token']+'/send'+field.title(), data=form, allow_redirects=False) as response:
                    result = await response.json()
                    if not result.get('ok'): raise DeliveryRejected('Telegram rejected the attachment')
                    return result['result']

    async def deliver(self, chat, event, data):
        kind = event['kind']
        if kind == 'assistant.final':
            text = data['text']
            if not text.strip():
                await self.replies.finish(chat,event.get('task'),'',self.footer())
                return {}
            if '```' in text and utf16_length(text) > 1200 or len(text) > 200000:
                lead = text.split('```', 1)[0].strip()
                await self.replies.finish(chat,event.get('task'),telegram_excerpt(lead, 800) or 'Code attached.',self.footer())
                return await self.document(chat, text)
            if utf16_length(text) > 3500:
                from .telegram_pages import deliver_pages
                return await deliver_pages(self, chat, event, text)
            if self.kv('spoken:' + chat, False):
                try:
                    speech = await self.voice.speak(text)
                except VoiceError as error:
                    # Speech generation has not sent a Telegram message. Text is safe here.
                    return await self.send(chat, text + '\n\n' + str(error), self.footer())
                return await self.audio(chat, speech)
            finalized=await self.replies.finish(chat,event.get('task'),text,self.footer())
            if finalized is not None:return finalized
            return await self.send(chat, text, self.footer())
        if kind in {'approval', 'question'}:
            action = self.store.one('SELECT status FROM actions WHERE id=?', (data['id'],))
            if not action or action['status'] != 'pending': return {}
            if kind == 'question':
                buttons = []
                for option in data['args'].get('options', [])[:8]:
                    ref = secrets.token_hex(8)
                    self.put('choice:'+ref, {'id':data['id'], 'fingerprint':data['fingerprint'], 'answer':option})
                    buttons.append([{'text':option[:60], 'callback_data':'answer:'+ref}])
                return await self.send(chat, data['args']['question'], buttons)
            ref = secrets.token_hex(8)
            scoped = bool(data.get('computer_scope')) and data['name'] == 'computer' and data['args'].get('share') is not True
            self.put('approval:'+ref, {'id':data['id'], 'fingerprint':data['fingerprint'], 'task_scope':scoped})
            args = data['args']
            labels = {'write_file':'Save '+str(args.get('path','file')), 'run_command':'Run this command:\n'+str(args.get('command',''))[:1000],
                      'gmail_send':'Send email to '+str(args.get('to',''))+'\n'+str(args.get('subject','')),
                      'computer':'Use '+str((args.get('parameters') or {}).get('bundle_id') or 'the approved app'),
                      'browser':'Use the browser', 'schedule':'Schedule this task', 'memory_save':'Remember '+str(args.get('key','this'))}
            if data['name'] == 'computer':
                parameters = args.get('parameters') or {}
                scope = data.get('computer_scope') or {}
                target = scope.get('label') or parameters.get('bundle_id') or ('app ' + str(parameters['expected_pid']) if parameters.get('expected_pid') else 'your screen')
                if args.get('share') is True:
                    labels['computer'] = 'Capture ' + target + ' and send the screenshot to this Telegram chat?'
                else:
                    labels['computer'] = {'screenshot':'Capture ', 'observe':'Look at ', 'open_app':'Open ', 'click':'Click in ', 'type':'Type in ', 'key':'Press keys in ', 'scroll':'Scroll in ', 'drag':'Drag in ', 'apps':'List running apps', 'accessibility':'Read controls in '}.get(args.get('action'), 'Use ') + ('' if args.get('action') == 'apps' else target) + '?'
                    if parameters.get('text'): labels['computer'] += '\n' + str(parameters['text'])
                    if parameters.get('keys'): labels['computer'] += '\n' + ' + '.join(parameters['keys'])
                if scoped: labels['computer'] += '\nTask access applies only to this app and ends when the task finishes.'
            if data['name'] == 'harness_action':
                agent = 'Claude Code' if args.get('agent') == 'claude' else 'Codex'
                details = args.get('command') or args.get('tool') or 'Change project files'
                # Include the exact subordinate action, not an unexplained broad grant.
                full = agent + ' requests approval:\n' + str(details) + '\n' + json.dumps({k:v for k,v in args.items() if k not in {'agent','command','tool'}}, ensure_ascii=False)
                if len(full) > 2800:
                    return await self.send(chat, 'Review this coding action in Companion. Its full details are too long for Telegram.')
                labels['harness_action'] = full
            labels['harness'] = 'Start this coding task?'
            text = labels.get(data['name'], data['name'].replace('_',' ').capitalize())
            detail = args.get('content') or args.get('body') or args.get('task') or args.get('value') or ''
            if detail: text += '\n\n' + str(detail)
            from .telegram_approvals import summary
            text = summary(data['name'], args) or text
            if len(text)>3000 or (data['name']=='run_command' and len(args.get('command',''))>1000):
                return await self.send(chat,'Review this action in Companion to approve it. The full details are too long for this message.')
            buttons = [[{'text':'Allow once','callback_data':'decision:'+ref+':yes'}, {'text':'Decline','callback_data':'decision:'+ref+':no'}]]
            if scoped: buttons.insert(0,[{'text':'Allow for this task','callback_data':'decision:'+ref+':task'}])
            return await self.send(chat, text, buttons)
        if kind == 'task.status' and data['status'] in {'failed','paused'}:
            return await self.send(chat, data.get('error') or 'Task paused.')
        if kind == 'message.reaction' and data.get('actor') == 'agent':
            from .telegram_reactions import target_for, NATIVE_EMOJI
            emoji = data.get('emoji')
            target = target_for(self, chat, data['message_id'], event['room'])
            if target is not None and (emoji is None or emoji in NATIVE_EMOJI):
                try:
                    await self.api('setMessageReaction', {'chat_id':chat, 'message_id':target, 'reaction':[] if emoji is None else [{'type':'emoji','emoji':emoji}]})
                    return {}
                except TelegramRateLimited: raise
                except DeliveryRejected:
                    pass
            # Unsupported native reactions get one concise acknowledgment, not silence.
            return await self.send(chat, emoji) if emoji else {}
        if kind == 'tool.result':
            result = data.get('result', {})
            if not isinstance(result, dict): return {}
            output = result.get('output')
            if isinstance(output, dict) and output.get('id'):
                file = self.store.one('SELECT * FROM outputs WHERE id=? AND room=? AND task=?', (output['id'],event['room'],event['task']))
                if file:
                    if output.get('kind') == 'screenshot' and data.get('name') == 'computer':
                        return await self.upload(chat, file['path'], file['name'], photo=True, artifact_photo=True)
                    return await self.upload(chat,file['path'],file['name'])
            # Images have independent events so each attachment has its own receipt.
        if kind == 'telegram.image':
            file = self.store.one('SELECT * FROM images WHERE id=? AND room=?', (data['id'],event['room']))
            if file: return await self.upload(chat,file['path'],'image.jpg',photo=True)
        return {}

    async def retire_controls(self):
        rows = self.store.rows("SELECT d.*,e.data FROM deliveries d JOIN events e ON e.seq=d.event WHERE d.status='sent' AND d.message_id IS NOT NULL AND e.kind IN ('approval','question')")
        for row in rows:
            action = self.store.one('SELECT status FROM actions WHERE id=?', (json.loads(row['data'])['id'],))
            if not action or action['status'] != 'pending':
                try: await self.api('deleteMessage', {'chat_id':row['destination'], 'message_id':row['message_id']})
                except (ValueError, aiohttp.ClientError, asyncio.TimeoutError): continue
                self.store.run('UPDATE deliveries SET message_id=NULL WHERE destination=? AND event=?', (row['destination'],row['event']))

    async def outbox(self):
        async with self.outbox_lock:
            await self.replies.tick()
            await self.retire_controls()
            cursor = self.kv('event_cursor', 0)
            events = self.store.rows("SELECT * FROM events WHERE seq>? OR seq IN (SELECT event FROM deliveries WHERE status='pending') ORDER BY seq LIMIT 100", (cursor,))
            for event in events:
                data = json.loads(event['data'])
                if event['kind'] == 'tool.result' and isinstance(data.get('result'),dict):
                    for image in data['result'].get('images', []):
                        if isinstance(image,dict) and image.get('id'):
                            key = 'image-event:'+str(event['seq'])+':'+image['id']
                            if not self.kv(key):
                                with self.store.db:
                                    self.store.db.execute('INSERT INTO events(room,task,kind,data,created) VALUES(?,?,?,?,?)', (event['room'],event['task'],'telegram.image',encode({'id':image['id']}),time.time()))
                                    self.store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)', ('tg:'+key,encode(True)))
                eligible = (event['kind']=='message.reaction' and data.get('actor')=='agent') or event['kind'] in {'assistant.final','approval','question','telegram.image'} or (event['kind']=='task.status' and data.get('status') in {'failed','paused'}) or (event['kind']=='tool.result' and isinstance(data.get('result'),dict) and bool(data['result'].get('output')))
                if not eligible:
                    self.put('event_cursor', max(cursor,event['seq']))
                    continue
                for channel in self.store.rows("SELECT * FROM channels WHERE id LIKE 'telegram:%'"):
                    chat = channel['id'][9:]
                    if not self.owns_room(chat, event['room']): continue
                    previous = self.store.one('SELECT status,updated FROM deliveries WHERE destination=? AND event=?', (chat,event['seq']))
                    if previous and previous['status'] != 'pending': continue
                    if previous and previous['updated']>time.time(): continue
                    self.store.run("INSERT OR REPLACE INTO deliveries VALUES(?,?,'sending',NULL,NULL,?)", (chat,event['seq'],time.time()))
                    try:
                        result = await self.deliver(chat,event,data)
                    except TelegramRateLimited as error:
                        self.store.run("UPDATE deliveries SET status='pending',error=?,updated=? WHERE destination=? AND event=?",(str(error),time.time()+error.retry_after,chat,event['seq']))
                    except DeliveryRejected as error:
                        self.store.run("UPDATE deliveries SET status='failed',error=?,updated=? WHERE destination=? AND event=?", (str(error),time.time(),chat,event['seq']))
                    except asyncio.CancelledError:
                        self.store.run("UPDATE deliveries SET status='unknown',error='Delivery interrupted. Check Telegram before retrying.' WHERE destination=? AND event=?", (chat,event['seq']))
                        raise
                    except Exception:
                        self.store.run("UPDATE deliveries SET status='unknown',error='Delivery could not be confirmed. Check Telegram before retrying.',updated=? WHERE destination=? AND event=?", (time.time(),chat,event['seq']))
                    else:
                        message_id = result.get('message_id') if isinstance(result,dict) else None
                        if not isinstance(message_id,int): message_id=None
                        self.store.run("UPDATE deliveries SET status='sent',message_id=?,updated=? WHERE destination=? AND event=?", (message_id,time.time(),chat,event['seq']))
                self.put('event_cursor', max(cursor,event['seq']))

    async def delivery_loop(self):
        while True:
            if self.config.data['telegram_token']:
                try:
                    self.intake.flush()
                    self.media.flush()
                    await self.outbox()
                except asyncio.CancelledError: raise
                except Exception: self.last_error='Telegram delivery needs attention.'
            await asyncio.sleep(.35)

    async def loop(self):
        delivery=asyncio.create_task(self.delivery_loop())
        try: await self.poll_loop()
        finally:
            delivery.cancel()
            await asyncio.gather(delivery,return_exceptions=True)

    async def poll_loop(self):
        while True:
            if self.config.data['telegram_token']:
                try:
                    route = self.intake.route_identity()
                    updates = await self.api('getUpdates', {'offset': self.kv('offset', 0), 'timeout': 1, 'allowed_updates': ['message', 'edited_message', 'callback_query', 'message_reaction']})
                    if route != self.intake.route_identity(): continue
                    for update in updates:
                        try:
                            message = update.get('message') or {}
                            text = message.get('text','')
                            if self.authorized_sender(update) and text.startswith('/'):
                                from .telegram_intake import is_stop
                                if not is_stop(text):
                                    self.intake.flush(chat=str(message['chat']['id']),force=True)
                                    self.media.flush(chat=str(message['chat']['id']),force=True)
                            if not self.intake.offer(update): await self.handle(update)
                        except ValueError as e:
                            msg = update.get('message') or update.get('edited_message') or update.get('callback_query', {}).get('message', {})
                            chat = str(msg.get('chat', {}).get('id', ''))
                            if self.authorized_sender(update): await self.send(chat, self.runtime.safe_error(e))
                        self.put('offset', update['update_id'] + 1)
                    self.last_error = None
                except asyncio.CancelledError: raise
                except Exception: self.last_error = 'Telegram is disconnected. Check the token and connection.'
            await asyncio.sleep(1)
