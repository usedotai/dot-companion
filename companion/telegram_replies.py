"""One editable answer per turn, with durable identities and bounded edits."""
import asyncio
import html
import json
import re
import time


def rich_text(text):
    """Small, escaped Telegram HTML subset. Raw HTML is always text."""
    token = re.compile(r'```(?:[^\n`]*)\n([\s\S]*?)```|`([^`\n]+)`|\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\((https?://[^\s)]+)\)')
    parts, last = [], 0
    for match in token.finditer(text):
        parts.append(html.escape(text[last:match.start()]))
        code, inline, bold, label, url = match.groups()
        if code is not None: parts.append('<pre>'+html.escape(code)+'</pre>')
        elif inline is not None: parts.append('<code>'+html.escape(inline)+'</code>')
        elif bold is not None: parts.append('<b>'+html.escape(bold)+'</b>')
        else: parts.append('<a href="'+html.escape(url, quote=True)+'">'+html.escape(label)+'</a>')
        last = match.end()
    parts.append(html.escape(text[last:]))
    return ''.join(parts)


class TelegramReplies:
    def __init__(self, telegram):
        self.tg = telegram
        self.typing_at = {}
        self.edit_at = {}
        if self.tg.kv('stream_cursor') is None:
            self.tg.put('stream_cursor', self.tg.store.one('SELECT COALESCE(MAX(seq),0) AS n FROM events')['n'])
        for row in self.tg.store.rows("SELECT key,value FROM kv WHERE key LIKE 'tg:preview:%'"):
            state = json.loads(row['value'])
            if state.get('phase') == 'sending':
                state['phase'] = 'unknown'
                self.tg.put(row['key'][3:], state)

    def key(self, chat, task): return 'preview:'+str(chat)+':'+str(task)

    async def remove(self, chat, task):
        key = self.key(chat, task); state = self.tg.kv(key, {})
        if state.get('phase') in {'sending','unknown'} and not state.get('message_id'): return False
        if state.get('message_id'):
            try: await self.tg.api('deleteMessage', {'chat_id':chat,'message_id':state['message_id']})
            except Exception: return False
        state.update(message_id=None, text='', phase='closed')
        self.tg.put(key, state)
        return True

    async def tick(self):
        cursor = self.tg.kv('stream_cursor', 0)
        rows = self.tg.store.rows('SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT 2000', (cursor,))
        channels = self.tg.store.rows("SELECT * FROM channels WHERE id LIKE 'telegram:%'")
        changed = {}
        for event in rows:
            kind = event['kind']; data = json.loads(event['data'])
            if kind not in {'telegram.stream.start','telegram.stream.delta','telegram.stream.end','assistant.final','task.status'}: continue
            for channel in channels:
                chat = channel['id'][9:]
                if not self.tg.owns_room(chat,event['room']): continue
                key = self.key(chat,event['task']); state = changed.get(key, self.tg.kv(key, {}))
                if kind == 'telegram.stream.start':
                    state.update(round=data['round'], text='', started=event['created'], closed=False)
                elif kind == 'telegram.stream.delta' and state.get('round') == data['round']:
                    state['text'] = (state.get('text','')+data.get('text',''))[:16000]
                elif kind == 'telegram.stream.end' and state.get('round') == data['round']:
                    if data.get('tools'):
                        # Tool preambles are not standalone chat replies.
                        self.tg.put(key,state)
                        await self.remove(chat,event['task'])
                        state = self.tg.kv(key,{})
                    state['closed'] = True
                elif kind == 'assistant.final': state['closed'] = True
                elif kind == 'task.status' and data.get('status') in {'failed','paused','cancelled'}:
                    self.tg.put(key,state)
                    await self.remove(chat,event['task'])
                    state = self.tg.kv(key,{})
                    state['closed'] = True
                state.update(chat=chat, task=event['task'], room=event['room'])
                changed[key] = state
        for key,state in changed.items(): self.tg.put(key,state)
        if rows: self.tg.put('stream_cursor',rows[-1]['seq'])
        now = time.time()
        for channel in channels:
            chat = channel['id'][9:]
            # Never keep typing while an approval is waiting or after completion.
            active = [r for r in self.tg.store.rows("SELECT id,room FROM tasks WHERE status='running'") if self.tg.owns_room(chat,r['room'])]
            if active and now-self.typing_at.get(chat,0)>=4:
                self.typing_at[chat]=now
                try: await self.tg.api('sendChatAction',{'chat_id':chat,'action':'typing'})
                except Exception: pass
            for task in active:
                key=self.key(chat,task['id']); state=self.tg.kv(key,{})
                text=state.get('text','').strip()
                if (state.get('closed') or state.get('phase') in {'unknown','sending','disabled','final'} or not text
                    or '```' in text or now-state.get('started',now)<.6 or now<state.get('retry_at',0)
                    or now-self.edit_at.get(chat,0)<1 or self.tg.kv('spoken:'+chat,False)): continue
                from .telegram import telegram_excerpt
                text=telegram_excerpt(text,3500)
                if state.get('sent_text')==text: continue
                message_id=state.get('message_id')
                state['phase']='editing' if message_id else 'sending'
                self.tg.put(key,state); self.edit_at[chat]=now
                payload={'chat_id':chat,'text':rich_text(text),'parse_mode':'HTML','link_preview_options':{'is_disabled':True}}
                if message_id: payload['message_id']=message_id
                else: payload['disable_notification']=True
                try:
                    result=await self.tg.api('editMessageText' if message_id else 'sendMessage',payload)
                    received=message_id or (result.get('message_id') if isinstance(result,dict) else None)
                    if not isinstance(received,int): raise RuntimeError('Preview message identity missing')
                    state.update(message_id=received,phase='active',sent_text=text,retry_at=0)
                except asyncio.CancelledError:
                    if not message_id: state['phase']='unknown'
                    self.tg.put(key,state)
                    raise
                except Exception as error:
                    from .telegram import DeliveryRejected, TelegramRateLimited
                    if isinstance(error,TelegramRateLimited): state.update(phase='active',retry_at=now+error.retry_after)
                    elif message_id: state.update(phase='active',retry_at=now+4)
                    else: state['phase']='disabled' if isinstance(error,DeliveryRejected) else 'unknown'
                self.tg.put(key,state)

    async def finish(self, chat, task, text, buttons):
        """Return a finalized message, or None when no preview was sent."""
        key=self.key(chat,task); state=self.tg.kv(key,{})
        if state.get('phase') in {'unknown','sending'}:
            raise RuntimeError('Initial preview delivery is unconfirmed; do not send a duplicate')
        ident=state.get('message_id')
        if not ident: return None
        if not text.strip():
            await self.remove(chat,task)
            return {}
        result=await self.tg.api('editMessageText',{'chat_id':chat,'message_id':ident,'text':rich_text(text),
                            'parse_mode':'HTML','link_preview_options':{'is_disabled':True},'reply_markup':{'inline_keyboard':buttons}})
        state.update(phase='final',closed=True,sent_text=text)
        self.tg.put(key,state)
        return {'message_id':ident}
