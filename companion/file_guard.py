"""Detect stale project-file writes and replace bounded text atomically."""
import hashlib
import os
import stat
import tempfile

MAX_BYTES = 100000
BINARY = {'.pdf', '.docx', '.xlsx', '.pptx', '.zip', '.gz', '.png', '.jpg', '.jpeg',
          '.gif', '.webp', '.ico', '.mp3', '.mp4', '.wav', '.sqlite', '.sqlite3', '.db'}


def snapshot(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError('Choose a regular text file up to 100 KB')
        with os.fdopen(fd, 'rb', closefd=False) as handle: data = handle.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES: raise ValueError('File exceeds 100 KB')
        if b'\x00' in data: raise ValueError('This is not a plain text file')
        try: text = data.decode('utf-8')
        except UnicodeError: raise ValueError('This is not a UTF-8 text file') from None
        return text, hashlib.sha256(data).hexdigest(), stat.S_IMODE(info.st_mode)
    finally: os.close(fd)


def baseline_key(task, path):
    return 'file-read:' + task + ':' + hashlib.sha256(str(path).encode()).hexdigest()


def read(store, task, path):
    text, digest, _ = snapshot(path)
    store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', (baseline_key(task, path), digest))
    return {'content': text, 'sha256': digest}


def write(store, task, path, text):
    data = text.encode('utf-8')
    if len(data) > MAX_BYTES: raise ValueError('File exceeds 100 KB')
    if path.suffix.lower() in BINARY or path.name.lower().endswith(('-wal', '-shm', '-journal')):
        raise ValueError('Use a format-aware tool for binary documents, media or databases')
    if path.is_symlink(): raise ValueError('Choose a regular project file, not a symbolic link')
    exists = path.exists()
    mode, original = 0o600, None
    if exists:
        _, original, mode = snapshot(path)
        seen = store.one('SELECT value FROM kv WHERE key=?', (baseline_key(task, path),))
        if not seen or seen['value'] != original:
            raise ValueError('The file is new to this task or changed since it was read. Read it again before replacing it. No file was changed.')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.dot-write-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(data); handle.flush(); os.fsync(handle.fileno())
        if exists:
            if snapshot(path)[1] != original: raise ValueError('The file changed while preparing the write. Read it again.')
            os.replace(temporary, path)
        else:
            # Exclusive publication cannot overwrite a file created while approval was pending.
            os.link(temporary, path)
        digest = hashlib.sha256(data).hexdigest()
        store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', (baseline_key(task, path), digest))
        return len(data)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)
