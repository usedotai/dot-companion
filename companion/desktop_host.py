"""Authenticated local handoff to the Desktop's existing coding workspace.

The host owns execution and its approvals. Jobs are durable, single-claim and
never replayed after an uncertain interruption.
"""
import asyncio
import base64
import hashlib
import html
import re
import os
import json
import time
import uuid
from pathlib import Path
from aiohttp import web

TERMINAL = {'review', 'done', 'failed', 'cancelled', 'interrupted'}


class DesktopHost:
    def __init__(self, runtime):
        self.runtime = runtime
        self.store = runtime.store
        self.last_seen = time.monotonic()
        self.store.db.execute("UPDATE desktop_jobs SET status='interrupted', error='Desktop restarted before this task was confirmed. Open its chat to inspect the result.' WHERE status IN ('queued','running','waiting')")
        self.store.db.commit()

    def jobs(self):
        rows = self.store.rows("SELECT id,task,room,title,conversation,owner,status,cancel_requested,created,updated,error,CASE WHEN status='queued' THEN prompt ELSE '' END AS prompt FROM desktop_jobs ORDER BY created DESC LIMIT 200")
        for job in rows:
            job['activity'] = (self.store.one('SELECT value FROM kv WHERE key=?', ('desktop-activity:' + job['id'],)) or {}).get('value', '')
            job['steering'] = self.store.rows('SELECT id,body FROM steering WHERE task=? AND consumed=0 ORDER BY id', (job['task'],)) if job['status'] in {'running','waiting'} else []
        return rows

    def notify(self, job):
        task = self.store.one('SELECT * FROM tasks WHERE id=?', (job['task'],))
        if task:
            self.runtime.emit(task, 'desktop.job', {k: job[k] for k in ('id', 'status', 'title', 'conversation')})

    async def run(self, args, task, room):
        if time.monotonic() - self.last_seen > 10:
            raise ValueError('Dot Desktop is disconnected. Reopen it before starting a coding task.')
        prompt = str(args['task']).strip()
        if not prompt or len(prompt) > 40000:
            raise ValueError('Enter a coding request under 40,000 characters')
        session = args.get('session_id')
        if session and not self.store.one('SELECT id FROM desktop_jobs WHERE conversation=? AND room=?', (session, room['id'])):
            raise ValueError('That coding chat does not belong to this conversation')
        ident = uuid.uuid4().hex
        title = str(args.get('title') or prompt.splitlines()[0]).strip()[:80]
        self.store.db.execute('INSERT INTO desktop_jobs(id,task,room,title,prompt,conversation,status,created,updated) VALUES(?,?,?,?,?,?,?,?,?)', (ident, task['id'], room['id'], title, prompt, session, 'queued', time.time(), time.time()))
        self.store.db.commit()
        self.notify(self.store.one('SELECT * FROM desktop_jobs WHERE id=?', (ident,)))
        try:
            while True:
                job = self.store.one('SELECT * FROM desktop_jobs WHERE id=?', (ident,))
                if job['status'] in TERMINAL:
                    if job['status'] not in {'done', 'review'}:
                        raise ValueError(job['error'] or 'The coding task stopped. Inspect its chat before retrying.')
                    outputs = self.store.rows('SELECT id,name FROM outputs WHERE task=? AND id IN (SELECT value FROM kv WHERE key LIKE ?)', (task['id'], 'desktop-output:' + ident + ':%'))
                    for output in outputs: output['url'] = '/api/outputs/' + output['id']
                    delivered = self.store.one('SELECT value FROM kv WHERE key=?', ('desktop-steering:' + ident,))
                    return {'desktop_job': ident, 'title': job['title'], 'session_id': job['conversation'], 'text': job['result'], 'status': job['status'], 'outputs': outputs, 'applied_steering': json.loads(delivered['value']) if delivered else []}
                if time.monotonic() - self.last_seen > 20:
                    self.store.db.execute("UPDATE desktop_jobs SET status='interrupted',error='Desktop disconnected. Execution is unconfirmed; inspect its chat before retrying.' WHERE id=?", (ident,)); self.store.db.commit()
                    continue
                await asyncio.sleep(.25)
        except asyncio.CancelledError:
            self.store.db.execute("UPDATE desktop_jobs SET cancel_requested=1,status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END WHERE id=? AND status NOT IN (?,?,?,?,?)", (ident, *TERMINAL)); self.store.db.commit()
            self.notify(self.store.one('SELECT * FROM desktop_jobs WHERE id=?', (ident,)))
            raise

    def claim(self, ident, owner):
        if not isinstance(owner, str) or not 1 <= len(owner) <= 64: raise ValueError('Invalid host identity')
        job = self.store.one('SELECT * FROM desktop_jobs WHERE id=?', (ident,))
        if not job: raise web.HTTPNotFound()
        if job['owner'] == owner and job['status'] in {'running','waiting'}: return job
        cursor = self.store.db.execute("UPDATE desktop_jobs SET owner=?,status='running',updated=? WHERE id=? AND status='queued' AND cancel_requested=0", (owner, time.time(), ident))
        self.store.db.commit()
        if not cursor.rowcount: raise web.HTTPConflict(text='Task has already been claimed or stopped')
        job = self.store.one('SELECT * FROM desktop_jobs WHERE id=?', (ident,)); self.notify(job); return job

    def update(self, ident, data):
        job = self.store.one('SELECT * FROM desktop_jobs WHERE id=?', (ident,))
        if not job: raise web.HTTPNotFound()
        if not job['owner'] or data.get('owner') != job['owner']: raise web.HTTPForbidden()
        if job['status'] in TERMINAL: return job
        status = data.get('status', job['status'])
        if status not in {'running','waiting',*TERMINAL}: raise ValueError('Invalid task status')
        conversation = data.get('conversation', job['conversation'])
        if conversation:
            try: uuid.UUID(conversation)
            except (ValueError,TypeError): raise ValueError('Invalid coding chat')
        result, error = data.get('result', job['result']), data.get('error', job['error'])
        if not isinstance(result, str) or len(result)>100000 or not isinstance(error,str) or len(error)>4000: raise ValueError('Invalid task result')
        files = data.get('outputs', [])
        if not isinstance(files, list) or len(files) > 8: raise ValueError('Too many output files')
        prepared, total = [], 0
        for item in files:
            if not isinstance(item, dict): raise ValueError('Invalid output file')
            name, content = item.get('name'), item.get('content')
            if not isinstance(name, str) or not re.fullmatch(r'[\w .()\-]{1,120}', name) or name in {'.','..'} or not isinstance(content, str) or len(content) > 700000:
                raise ValueError('Invalid output file')
            try: raw = base64.b64decode(content, validate=True)
            except (ValueError,TypeError): raise ValueError('Invalid output encoding')
            total += len(raw)
            if total > 512000: raise ValueError('Output files exceed the delivery limit')
            output_id = hashlib.sha256((ident + ':' + name).encode()).hexdigest()[:32]
            prepared.append((output_id, name, raw))
        activity = data.get('activity', '')
        if not isinstance(activity, str) or len(activity)>120: raise ValueError('Invalid activity label')
        self.store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)', ('desktop-activity:' + ident, activity))
        applied = data.get('applied_steering', [])
        if not isinstance(applied, list) or len(applied)>20 or any(type(i) is not int for i in applied): raise ValueError('Invalid steering receipt')
        if applied:
            rows = self.store.rows('SELECT id,body FROM steering WHERE task=? ORDER BY id', (job['task'],))
            delivered = [row['body'] for row in rows if row['id'] in applied]
            self.store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)', ('desktop-steering:' + ident, json.dumps(delivered)))
        root = self.runtime.config.home / 'artifacts'
        root.mkdir(mode=0o700, exist_ok=True)
        for output_id, name, raw in prepared:
            path = root / output_id
            temporary = root / (output_id + '.tmp')
            with open(temporary, 'wb') as file: file.write(raw)
            os.replace(temporary, path)
            self.store.db.execute('INSERT OR REPLACE INTO outputs VALUES(?,?,?,?,?,?,?)', (output_id, job['room'], job['task'], name, str(path), len(raw), time.time()))
            self.store.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)', ('desktop-output:' + ident + ':' + output_id, output_id))
        self.store.db.execute('UPDATE desktop_jobs SET status=?,conversation=?,result=?,error=?,updated=? WHERE id=?', (status, conversation, result, error, time.time(), ident)); self.store.db.commit()
        job = self.store.one('SELECT * FROM desktop_jobs WHERE id=?', (ident,)); self.notify(job); return job

    def routes(self, app, secret):
        import secrets
        def authorize(request):
            if not secrets.compare_digest(request.headers.get('X-Dot-Desktop', ''), secret): raise web.HTTPForbidden()
            self.last_seen = time.monotonic()
        async def jobs(request):
            authorize(request)
            return web.json_response({'jobs': self.jobs()})
        async def claim(request):
            authorize(request)
            return web.json_response(self.claim(request.match_info['job'], (await request.json()).get('owner')))
        async def update(request):
            authorize(request)
            return web.json_response(self.update(request.match_info['job'], await request.json()))
        async def job(request):
            authorize(request)
            row = self.store.one('SELECT id,conversation,title,status FROM desktop_jobs WHERE id=?', (request.match_info['job'],))
            if not row: raise web.HTTPNotFound()
            return web.json_response(row)
        def read_output(request):
            authorize(request)
            row = self.store.one('SELECT name,path FROM outputs WHERE id=?', (request.match_info['output'],))
            if not row: raise web.HTTPNotFound()
            path = Path(row['path'])
            if path.is_symlink() or not path.resolve().is_relative_to((self.runtime.config.home/'artifacts').resolve()) or not path.is_file():
                raise web.HTTPNotFound()
            if path.stat().st_size > 512000: raise ValueError('This file is too large for the embedded preview')
            return row['name'], path.read_bytes()
        async def output(request):
            name, data = read_output(request)
            return web.json_response({'name':name, 'content':base64.b64encode(data).decode()})
        async def render_output(request):
            name, data = read_output(request)
            if name.lower().endswith(('.html','.htm')):
                content = data.decode('utf-8',errors='replace')
            else:
                content = '<meta name="color-scheme" content="dark"><style>body{background:#181818;color:#eee;font:14px/1.6 system-ui;padding:24px}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><pre>'+html.escape(data.decode('utf-8',errors='replace'))+'</pre>'
            response = web.Response(text=content,content_type='text/html')
            response.headers['Content-Security-Policy'] = "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            return response
        async def usage_source(request):
            authorize(request)
            if self.runtime.running or self.store.one("SELECT count(*) AS n FROM tasks WHERE status IN ('queued','running','waiting')")['n']:
                raise web.HTTPConflict(text='Finish active Companion tasks before changing the usage source')
            body = await request.json()
            token = body.get('subscription_token', '')
            if not isinstance(token, str) or len(token) > 4096 or (token and (not token.startswith('dot_sub_') or any(c.isspace() for c in token))):
                raise web.HTTPBadRequest()
            self.runtime.config.desktop_subscription = token
            return web.json_response({'ok': True})
        app.router.add_post('/api/desktop/usage-source', usage_source)
        app.router.add_get('/api/desktop/jobs', jobs)
        app.router.add_get('/api/desktop/jobs/{job}', job)
        app.router.add_post('/api/desktop/jobs/{job}/claim', claim)
        app.router.add_post('/api/desktop/jobs/{job}', update)
        app.router.add_get('/api/desktop/outputs/{output}', output)
        app.router.add_get('/api/desktop/outputs/{output}/render', render_output)
