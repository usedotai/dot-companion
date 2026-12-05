"""Durable, bounded collection of short text bursts before a task starts."""
import hashlib
import json
import time
from .store import encode
from .telegram_intake import is_stop, unsupported_attachment


class TelegramBuffer:
    def __init__(self, telegram): self.tg = telegram

    def route_identity(self):
        return hashlib.sha256(self.tg.config.data['telegram_token'].encode()).hexdigest()

    def pending(self):
        return [(r['key'],json.loads(r['value'])) for r in self.tg.store.rows("SELECT key,value FROM kv WHERE key LIKE 'tg:inbox:%'") if json.loads(r['value']).get('status')=='pending']

    def error(self):
        for row in self.tg.store.rows("SELECT value FROM kv WHERE key LIKE 'tg:batch:%'"):
            batch=json.loads(row['value'])
            if batch.get('status')=='failed' and batch.get('route')==self.route_identity():
                return 'A saved Telegram message could not start. Check the conversation and send it again.'
        return None

    def offer(self, update, now=None):
        msg = update.get('message') or {}; text = msg.get('text')
        if not isinstance(text,str) or not text.strip() or text.startswith('/') or is_stop(text) or msg.get('reply_to_message') or msg.get('voice') or unsupported_attachment(msg): return False
        if not self.tg.authorized_sender(update): return False
        chat = str(msg['chat']['id']); owner = self.tg.store.one('SELECT * FROM channels WHERE id=?',('telegram:'+chat,))
        key = 'inbox:'+str(update['update_id'])
        if self.tg.kv(key) or self.tg.store.one('SELECT key FROM kv WHERE key=?',('incoming:telegram:'+str(update['update_id']),)): return True
        if self.tg.kv('input:'+chat): return False
        if self.tg.store.one("SELECT id FROM tasks WHERE room=? AND status IN ('running','waiting')",(owner['room'],)): return False
        if len(text)>40000: raise ValueError('Enter a message up to 40,000 characters')
        pending = self.pending()
        sealed = [json.loads(r['value']) for r in self.tg.store.rows("SELECT value FROM kv WHERE key LIKE 'tg:batch:%'") if json.loads(r['value']).get('status')=='sealed']
        chat_count = sum(1 for _,r in pending if r['chat']==chat) + sum(len(b['updates']) for b in sealed if b['chat']==chat)
        total = len(pending) + sum(len(b['updates']) for b in sealed)
        if chat_count>=20 or total>=256:
            raise ValueError('There are too many pending messages. Let Companion catch up or send stop.')
        self.tg.put(key,{'status':'pending','update':update['update_id'],'chat':chat,'user':owner['user_id'],'room':owner['room'],'model':self.tg.kv('model:'+chat),'route':self.route_identity(),'text':text,'message_id':msg.get('message_id'),'received':time.time() if now is None else now})
        return True

    def cancel(self, chat):
        owner = self.tg.store.one('SELECT room FROM channels WHERE id=?', ('telegram:'+chat,))
        if not owner: return 0
        cancelled = 0
        for key,row in self.pending():
            if row['chat']==chat and row['room']==owner['room']:
                row['status']='cancelled';self.tg.put(key[3:],row);cancelled += 1
        for row in self.tg.store.rows("SELECT key,value FROM kv WHERE key LIKE 'tg:batch:%'"):
            batch=json.loads(row['value'])
            if batch['chat']==chat and batch['room']==owner['room'] and batch['status']=='sealed':
                batch['status']='cancelled';self.tg.put(row['key'][3:],batch);cancelled += 1
        return cancelled

    def flush(self, now=None, chat=None, force=False):
        now=time.time() if now is None else now
        groups={}
        for key,row in self.pending():
            if chat is None or chat==row['chat']:
                groups.setdefault((row['chat'],row['room'],row['model'],row['route']),[]).append((key,row))
        for rows in groups.values():
            rows.sort(key=lambda pair:(pair[1]['received'],pair[1]['update']))
            if not force and now < min(rows[-1][1]['received']+.7,rows[0][1]['received']+3): continue
            chosen=[];size=0
            for key,row in rows:
                if chosen and size+len(row['text'])+2>40000: break
                chosen.append((key,row));size+=len(row['text'])+2
            first=chosen[0][1];ident='burst:'+str(first['update'])
            batch={**first,'status':'sealed','id':ident,'text':'\n\n'.join(r['text'] for _,r in chosen),'updates':[r['update'] for _,r in chosen]}
            # Seal membership before submitting. Restart cannot merge new messages into a submitted batch.
            with self.tg.store.db:
                self.tg.store.db.execute('INSERT OR IGNORE INTO kv VALUES(?,?)',('tg:batch:'+ident,encode(batch)))
                for key,row in chosen:
                    row['status']='batched';row['batch']=ident
                    self.tg.store.db.execute('UPDATE kv SET value=? WHERE key=?',(encode(row),key))
        for row in sorted(self.tg.store.rows("SELECT key,value FROM kv WHERE key LIKE 'tg:batch:%'"), key=lambda r:(json.loads(r['value'])['received'],json.loads(r['value'])['update'])):
            batch=json.loads(row['value'])
            if batch['status']!='sealed' or (chat is not None and batch['chat']!=chat): continue
            owner=self.tg.store.one('SELECT * FROM channels WHERE id=?',('telegram:'+batch['chat'],))
            if not owner or owner['user_id']!=batch['user'] or batch['route']!=self.route_identity() or not self.tg.owns_room(batch['chat'],batch['room']):
                batch['status']='cancelled';self.tg.put(row['key'][3:],batch);continue
            source='telegram:'+batch['id']
            try:
                task=self.tg.runtime.submit(batch['room'],batch['text'],source=source,model=batch['model'])
            except ValueError as error:
                if 'queued messages' in str(error) or 'too much pending work' in str(error): continue
                batch['status']='failed';batch['error']=self.tg.runtime.safe_error(error);self.tg.put(row['key'][3:],batch)
                self.tg.last_error='A saved Telegram message needs attention.'
                continue
            with self.tg.store.db:
                batch['status']='submitted';batch['task']=task
                self.tg.store.db.execute('UPDATE kv SET value=? WHERE key=?',(encode(batch),row['key']))
                for ident in batch['updates']:
                    self.tg.store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)',('incoming:telegram:'+str(ident),task))
                if type(batch.get('message_id')) is int:
                    self.tg.store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)',('tg:origin:'+task,encode({'chat':batch['chat'],'message_id':batch['message_id'],'route':batch['route']})))
