"""Read-only indexes over saved outputs and visible conversation links."""
import hashlib
import json
import re
from urllib.parse import urlsplit


def visible_links(text):
    text = re.sub(r'```[\s\S]*?```', '', text)
    found = {}
    for label, url in re.findall(r'(?<!!)\[([^\]\n]+)\]\((https?://[^\s)]+)\)', text):
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        if parts.hostname and not parts.username and not parts.password:
            found.setdefault(url, label[:180])
    return found


def catalog(store):
    items = []
    for row in store.rows('SELECT id,room,task,name,bytes,created FROM outputs ORDER BY created DESC'):
        items.append({**row, 'id': 'file:' + row['id'], 'output': row['id'], 'kind': 'file'})
    for row in store.rows('SELECT id,room,task,title,source_url,credit,created FROM images ORDER BY created DESC'):
        items.append({**row, 'id': 'image:' + row['id'], 'image': row['id'], 'name': row['title'] or 'Image', 'kind': 'image', 'thumbnail': '/api/images/' + row['id']})
    seen = set()
    cursor = store.db.execute('SELECT id,room,task,body,created FROM messages ORDER BY id DESC')
    for row in cursor:
        try:
            body = json.loads(row['body'])
        except (ValueError, TypeError):
            continue
        if body.get('role') != 'assistant' or not isinstance(body.get('content'), str):
            continue
        for url, title in visible_links(body['content']).items():
            if url in seen:
                continue
            seen.add(url)
            items.append({'id': 'link:' + hashlib.sha256(url.encode()).hexdigest()[:32], 'kind': 'link', 'name': title, 'url': url, 'room': row['room'], 'task': row['task'], 'message': row['id'], 'created': row['created']})
    return sorted(items, key=lambda item: item['created'], reverse=True)
