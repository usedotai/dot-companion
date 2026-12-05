"""Translate owned conversation reactions without running a model turn."""
import json
import time
from .store import encode

NATIVE_EMOJI = {'❤️', '👍', '😂', '😮', '😢', '🙏', '🎉'}


def target_for(telegram, chat, local_id, room):
    row = telegram.store.one('SELECT * FROM messages WHERE id=? AND room=?', (local_id, room))
    if not row: return None
    body = json.loads(row['body'])
    if body.get('role') == 'user':
        origin = telegram.kv('origin:' + str(row['task']), {})
        first = telegram.store.one("SELECT id FROM messages WHERE task=? AND json_extract(body,'$.role')='user' ORDER BY id LIMIT 1", (row['task'],))
        if origin.get('chat') == chat and first and first['id'] == local_id:
            return origin.get('message_id')
    if body.get('role') == 'assistant' and not body.get('tool_calls'):
        for delivery in telegram.store.rows("SELECT d.message_id,e.data FROM deliveries d JOIN events e ON d.event=e.seq WHERE d.destination=? AND d.status='sent' AND e.task=? AND e.kind='assistant.final' ORDER BY e.seq DESC", (chat,row['task'])):
            if json.loads(delivery['data']).get('text') == body.get('content'):
                return delivery['message_id']
    return None


def accept_reaction(telegram, update):
    reaction = update.get('message_reaction') or {}
    sender, chat = reaction.get('user') or {}, reaction.get('chat') or {}
    owner = telegram.store.one('SELECT * FROM channels WHERE id=?', ('telegram:' + str(chat.get('id')),))
    if chat.get('type') != 'private' or not owner or str(sender.get('id')) != owner['user_id'] or sender.get('is_bot'):
        return
    key = 'reaction-update:' + str(update.get('update_id'))
    if telegram.kv(key): return
    delivery = telegram.store.one("SELECT e.room FROM deliveries d JOIN events e ON e.seq=d.event WHERE d.destination=? AND d.message_id=? AND e.kind='assistant.final' AND d.status='sent' ORDER BY e.seq DESC LIMIT 1", (str(chat['id']),reaction.get('message_id')))
    if not delivery or not telegram.owns_room(str(chat['id']), delivery['room']): return
    local_id, _ = telegram.quoted_target(str(chat['id']), delivery['room'], {'reply_to_message':{'message_id':reaction.get('message_id')}})
    if local_id is None: return
    choices = reaction.get('new_reaction') or []
    emoji = next((r.get('emoji') for r in choices if r.get('type')=='emoji' and r.get('emoji') in NATIVE_EMOJI), None)
    if choices and emoji is None: return
    with telegram.store.db:
        if emoji is None:
            telegram.store.db.execute("DELETE FROM reactions WHERE message=? AND actor='user'", (local_id,))
        else:
            telegram.store.db.execute("INSERT INTO reactions VALUES(?,'user',?,?) ON CONFLICT(message,actor) DO UPDATE SET emoji=excluded.emoji,created=excluded.created", (local_id,emoji,time.time()))
        telegram.store.db.execute('INSERT INTO events(room,task,kind,data,created) VALUES(?,NULL,?,?,?)', (delivery['room'],'message.reaction',encode({'message_id':local_id,'actor':'user','emoji':emoji}),time.time()))
        telegram.store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)', ('tg:'+key,'true'))
