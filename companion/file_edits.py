"""Exact patches and bounded text checkpoints, guarded against external edits."""
import json
from . import file_guard


def key(task, path):
    return 'file-undo:' + file_guard.baseline_key(task, path)


def write(store, task, path, text):
    previous = None
    if path.exists():
        content, digest, mode = file_guard.snapshot(path)
        previous = {'text': content, 'sha256': digest, 'mode': mode}
    count = file_guard.write(store, task, path, text)
    if previous is not None:
        store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', (key(task, path), json.dumps(previous)))
    return count


def patch(store, task, path, old, new):
    if not old or len(old.encode())>100000 or len(new.encode())>100000:
        raise ValueError('Choose a nonempty exact match up to 100 KB')
    current=file_guard.snapshot(path)[0]
    if current.count(old)!=1: raise ValueError('The old text must occur exactly once. Read the file and choose a unique match.')
    return write(store,task,path,current.replace(old,new,1))


def undo(store, task, path):
    record=store.one('SELECT value FROM kv WHERE key=?',(key(task,path),))
    if not record: raise ValueError('No previous text version in this task')
    previous=json.loads(record['value'])
    # file_guard requires the latest known digest; external changes are never overwritten.
    count=file_guard.write(store,task,path,previous['text'])
    store.run('DELETE FROM kv WHERE key=?',(key(task,path),))
    return count
