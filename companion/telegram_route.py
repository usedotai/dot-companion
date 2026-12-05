"""Revoke a replaced bot's transport access without deleting local conversations."""
import hashlib
import json
import time
import uuid
from .store import encode


def identity(token):
    return hashlib.sha256(token.encode()).hexdigest()


def ensure_route(telegram):
    store=telegram.store
    current=identity(telegram.config.data['telegram_token'])
    row=store.one("SELECT value FROM kv WHERE key='telegram:route'")
    previous=json.loads(row['value']) if row else None
    if previous is None:
        store.run("INSERT INTO kv VALUES('telegram:route',?)",(encode(current),))
        return False
    if previous == current:return False
    archive='telegram-retired:'+uuid.uuid4().hex+':'
    # Keep historical receipts and transport state for audit, outside active routing.
    # Task-owned media and corrections remain available to the original local task.
    with store.db:
        store.db.execute('INSERT INTO kv VALUES(?,?)',(archive+'metadata',encode({'route':previous,'retired':time.time()})))
        for entry in store.rows("SELECT key,value FROM kv WHERE key LIKE 'tg:%' OR key LIKE 'incoming:telegram:%'"):
            store.db.execute('INSERT INTO kv VALUES(?,?)',(archive+entry['key'],entry['value']))
            if entry['key'].startswith(('tg:media-task:','tg:queued-edit:','tg:origin:','incoming:telegram:media:')):continue
            if entry['key'].startswith('tg:media-group:'):
                group=json.loads(entry['value'])
                if group.get('status') in {'pending','sealed'}:group['status']='cancelled'
                store.db.execute('UPDATE kv SET value=? WHERE key=?',(encode(group),entry['key']))
            else:store.db.execute('DELETE FROM kv WHERE key=?',(entry['key'],))
        for delivery in store.rows('SELECT * FROM deliveries'):
            store.db.execute('INSERT INTO kv VALUES(?,?)',(archive+'delivery:'+str(delivery['event'])+':'+delivery['destination'],encode(delivery)))
        # Deliveries are currently exclusively Telegram. Old message IDs must never
        # become approval, reaction or retry targets on a replacement bot.
        store.db.execute('DELETE FROM deliveries')
        for channel in store.rows("SELECT * FROM channels WHERE id LIKE 'telegram:%'"):
            store.db.execute('INSERT INTO kv VALUES(?,?)',(archive+'channel:'+channel['id'],encode(channel)))
        store.db.execute("DELETE FROM channels WHERE id LIKE 'telegram:%'")
        store.db.execute("DELETE FROM incoming WHERE id LIKE 'telegram:%'")
        seq=store.db.execute('SELECT COALESCE(MAX(seq),0) FROM events').fetchone()[0]
        store.db.execute("INSERT OR REPLACE INTO kv VALUES('tg:event_cursor',?)",(encode(seq),))
        store.db.execute("INSERT OR REPLACE INTO kv VALUES('tg:stream_cursor',?)",(encode(seq),))
        store.db.execute("INSERT OR REPLACE INTO kv VALUES('telegram:route',?)",(encode(current),))
    telegram.last_error=None
    telegram.replies.typing_at.clear()
    telegram.replies.edit_at.clear()
    return True


def guard_change(telegram):
    if telegram.outbox_lock.locked() or telegram.handling_updates or telegram.media.downloading:
        raise ValueError('Telegram is handling a message. Wait a moment before changing bots.')
