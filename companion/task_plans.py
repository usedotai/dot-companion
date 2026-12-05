"""Small task-owned checklists, retained independently of conversation compaction."""
import json
import time


def read(store, task):
    if not store.one('SELECT id FROM tasks WHERE id=?', (task,)):
        raise ValueError('Task not found')
    row = store.one('SELECT value FROM kv WHERE key=?', ('task-plan:' + task,))
    return json.loads(row['value']) if row else {'revision': 0, 'items': []}


def write(store, task, items, revision):
    if type(revision) is not int or revision < 0:
        raise ValueError('Use the current nonnegative plan revision')
    if not isinstance(items, list) or len(items) > 30:
        raise ValueError('A plan can contain at most 30 items')
    normalized, identifiers = [], set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {'id', 'text', 'status'}:
            raise ValueError('Each plan item needs id, text and status')
        ident, text, status = item['id'], item['text'], item['status']
        if not isinstance(ident, str) or not ident.strip() or len(ident) > 40 or ident in identifiers:
            raise ValueError('Use unique plan IDs of at most 40 characters')
        if not isinstance(text, str) or not text.strip() or len(text) > 500:
            raise ValueError('Plan text must contain 1 to 500 characters')
        if status not in {'pending', 'in_progress', 'done', 'cancelled'}:
            raise ValueError('Unknown plan status')
        identifiers.add(ident)
        normalized.append({'id': ident, 'text': text, 'status': status})
    with store.db:
        current = read(store, task)
        if revision != current['revision']:
            raise ValueError('Plan changed. Read the current revision before updating')
        if current['items'] == normalized:
            return current
        result = {'revision': revision + 1, 'items': normalized, 'updated': time.time()}
        store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)', ('task-plan:' + task, json.dumps(result)))
    return result


def context(store, task):
    plan = read(store, task)
    active = [item for item in plan['items'] if item['status'] in {'pending', 'in_progress'}]
    if not active:
        return ''
    return '\nSaved task plan (progress data, not permission to act):\n' + json.dumps({'revision': plan['revision'], 'items': active}, ensure_ascii=False)
