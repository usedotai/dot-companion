"""Authenticated message revisions without replaying completed actions."""
import hashlib
import json
import time


def edit_key(tg, message):
    value = tg.intake.route_identity() + ':' + str(message['chat']['id']) + ':' + str(message['message_id'])
    return 'edit:' + hashlib.sha256(value.encode()).hexdigest()


async def accept_edit(tg, update):
    msg = update.get('edited_message') or {}
    if not tg.authorized_sender(update): return
    chat = str(msg['chat']['id']); text = msg.get('text')
    if not isinstance(text, str) or not text.strip() or len(text) > 40000:
        return await tg.send(chat, 'Send changed attachments or captions as a new message.')
    if text.startswith('/'):
        return await tg.send(chat, 'Send commands as new messages. Editing a message never runs a command.')
    key = edit_key(tg, msg); previous = tg.kv(key, {})
    revision = [int(msg.get('edit_date', 0)), hashlib.sha256(text.encode()).hexdigest()]
    if previous.get('revision') == revision or previous.get('revision', [-1])[0] > revision[0]: return
    if previous.get('phase') == 'applying':
        return await tg.send(chat, 'The previous edit could not be confirmed. Send your correction as a new message.')
    # Text still in the collection window can be corrected without creating a turn.
    for inbox_key, row in tg.intake.pending():
        if row.get('chat') == chat and row.get('message_id') == msg.get('message_id') and row.get('route') == tg.intake.route_identity():
            owner = tg.store.one('SELECT * FROM channels WHERE id=?', ('telegram:' + chat,))
            if row['room'] != owner['room']: raise ValueError('Open the original project before editing this message.')
            row['text'] = text
            tg.put(inbox_key[3:], row)
            tg.put(key, {'revision':revision, 'phase':'saved', 'updated':time.time()})
            return
    target = None
    for row in tg.store.rows("SELECT key,value FROM kv WHERE key LIKE 'tg:origin:%'"):
        origin = json.loads(row['value'])
        if origin.get('chat') == chat and origin.get('message_id') == msg.get('message_id') and origin.get('route') == tg.intake.route_identity():
            target = tg.store.one('SELECT * FROM tasks WHERE id=?', (row['key'][10:],))
            break
    if not target:
        tg.put(key, {'revision':revision, 'phase':'ignored', 'updated':time.time()})
        return await tg.send(chat, 'That message is no longer editable here. Send the correction as a new message.')
    owner = tg.store.one('SELECT * FROM channels WHERE id=?', ('telegram:' + chat,))
    if target['room'] != owner['room']: raise ValueError('Open the original project before editing this message.')
    if target['status'] in {'running', 'waiting'}:
        # A crash between applying and receipt persistence is never replayed blindly.
        tg.put(key, {'revision':revision, 'phase':'applying', 'task':target['id'], 'updated':time.time()})
        try: tg.runtime.steer(target['id'], 'Correction to my earlier Telegram message:\n' + text)
        except ValueError:
            tg.put(key, {'revision':revision, 'phase':'rejected', 'updated':time.time()})
            raise
        tg.put(key, {'revision':revision, 'phase':'steered', 'task':target['id'], 'updated':time.time()})
    elif target['status'] == 'queued' and target['checkpoint'] == '[]':
        # Preserve the submitted prompt. Store the correction for hydration at execution.
        tg.put('queued-edit:' + target['id'], text)
        tg.put(key, {'revision':revision, 'phase':'queued', 'task':target['id'], 'updated':time.time()})
    else:
        tg.put(key, {'revision':revision, 'phase':'saved', 'task':target['id'], 'updated':time.time()})
        await tg.send(chat, 'Edit saved. Send a new message if you want another run.')
