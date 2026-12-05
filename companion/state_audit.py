"""Read-only metadata checks for private state. Never follow symbolic links."""
import os
import stat
from pathlib import Path

PRIVATE = ('config.json', 'companion.sqlite', 'companion.sqlite-wal', 'companion.sqlite-shm',
           'launch-url.txt', 'backups', 'artifacts', 'images', 'incoming', 'browser')


def inspect(home, limit=2000):
    root = Path(home)
    if not root.exists() and not root.is_symlink():
        return {'status': 'not_created', 'checked': 0, 'findings': [], 'complete': True}
    findings, checked = [], 0
    pending = [(root, 'State directory', False)]
    while pending and checked < limit:
        path, category, recurse = pending.pop()
        try:
            info = path.lstat()
            checked += 1
            if stat.S_ISLNK(info.st_mode):
                findings.append({'category': category, 'issue': 'symbolic_link'})
                continue
            if os.name == 'posix':
                if info.st_uid != os.getuid():
                    findings.append({'category': category, 'issue': 'different_owner'})
                if info.st_mode & 0o077:
                    findings.append({'category': category, 'issue': 'group_or_other_permissions'})
            if path == root:
                for name in PRIVATE:
                    child = root / name
                    if child.exists() or child.is_symlink(): pending.append((child, name, True))
            elif recurse and stat.S_ISDIR(info.st_mode):
                with os.scandir(path) as entries:
                    for entry in entries:
                        if len(pending) + checked >= limit:
                            findings.append({'category': category, 'issue': 'scan_limit'})
                            break
                        pending.append((Path(entry.path), category, True))
        except OSError:
            findings.append({'category': category, 'issue': 'unreadable_metadata'})
    if pending: findings.append({'category': 'State directory', 'issue': 'scan_limit'})
    # Report categories and counts, never private filenames, paths or contents.
    counts = {}
    for item in findings:
        key = (item['category'], item['issue'])
        counts[key] = counts.get(key, 0) + 1
    return {'status': 'needs_attention' if findings else ('ok' if os.name == 'posix' else 'limited'),
            'checked': checked, 'complete': not any(i['issue'] in {'scan_limit', 'unreadable_metadata', 'symbolic_link'} for i in findings),
            'findings': [{'category': key[0], 'issue': key[1], 'count': count} for key, count in sorted(counts.items())]}
