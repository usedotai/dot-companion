import argparse
import asyncio
import json
import os
import re
import secrets
import sys
import time
from types import SimpleNamespace
from .model import Model
from .connections import Connections
from pathlib import Path
from aiohttp import web
from .config import Config
from .store import Store
from .runtime import Runtime
from .telegram import Telegram

STATIC = Path(__file__).parent / 'static'


def create_app(config, store=None, model=None, desktop_secret=None):
    store = store or Store(config.home / 'companion.sqlite')
    stopping = asyncio.Event()
    import hashlib
    cookie_name = "companion_session_" + hashlib.sha256(str(config.home).encode()).hexdigest()[:12]
    runtime = Runtime(config, store, model)
    runtime.desktop = None
    if desktop_secret:
        from .desktop_host import DesktopHost
        runtime.desktop = DesktopHost(runtime)
    telegram = Telegram(runtime)
    connections = Connections(runtime, telegram)
    from .voice import Voice, MAX_AUDIO_BYTES
    voice = Voice(config)

    @web.middleware
    async def guard(request, handler):
        host = request.host.split(':')[0]
        if host not in {'localhost', '127.0.0.1'}: raise web.HTTPForbidden(text='Invalid host')
        origin = request.headers.get('Origin')
        if origin and origin != request.scheme + '://' + request.host: raise web.HTTPForbidden(text='Cross-origin access denied')
        if request.path.startswith(('/api/', '/artifacts/')):
            supplied = request.headers.get('Authorization', '').removeprefix('Bearer ') or request.cookies.get(cookie_name, '')
            if not secrets.compare_digest(supplied, config.data['local_token']): raise web.HTTPUnauthorized(text='Unlock Companion using the local launch link')
        try:
            response = await handler(request)
        except (ValueError, KeyError, TypeError) as e:
            response = web.json_response({'error': runtime.safe_error(e)}, status=400)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        if 'Content-Security-Policy' not in response.headers: response.headers['Content-Security-Policy'] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; worker-src 'self' blob:; "
            "frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers['Cross-Origin-Opener-Policy'] = 'same-origin'
        response.headers['Cross-Origin-Embedder-Policy'] = 'require-corp'
        return response

    app = web.Application(middlewares=[guard], client_max_size=1024*1024)
    if runtime.desktop: runtime.desktop.routes(app, desktop_secret)
    app['runtime'], app['config'], app['store'], app['telegram'] = runtime, config, store, telegram

    async def index(request): return web.FileResponse(STATIC / 'index.html')
    async def instance(request):
        # Prove this is the same local home before a launcher opens its token URL.
        # Never send the control token to an unknown process occupying the port.
        import hmac
        nonce = request.query.get('nonce', '')
        if not re.fullmatch('[a-f0-9]{64}', nonce): raise web.HTTPBadRequest()
        return web.json_response({'proof': hmac.new(config.data['local_token'].encode(), nonce.encode(), hashlib.sha256).hexdigest()})
    async def static(request):
        name = request.match_info['name']
        path = (STATIC / name).resolve()
        if not path.is_relative_to(STATIC.resolve()) or not path.is_file(): raise web.HTTPNotFound()
        if not (name in {'app.js', 'collections.js', 'collections.css', 'customize.js', 'customize.css', 'connector-backdrop.png', 'controls.js', 'controls.css', 'providers.js', 'platform.js', 'markdown-table.js', 'style.css', 'character.js', 'character-gaze.js', 'onboarding.js', 'companion-ui.css'} or (name.startswith('avatars/') and path.suffix in {'.png', '.json'})): raise web.HTTPNotFound()
        return web.FileResponse(path)

    async def login(request):
        body = await request.json()
        if not secrets.compare_digest(str(body.get('token', '')), config.data['local_token']): raise web.HTTPUnauthorized()
        response = web.json_response({'ok': True})
        response.set_cookie(cookie_name, config.data['local_token'], httponly=True, samesite='Strict', path='/')
        return response

    async def settings(request):
        if request.method == 'POST':
            changes = await request.json()
            proposed = config.proposed(changes)
            if any(proposed[k] != config.data[k] for k in ('base_url', 'api_protocol', 'api_key', 'reasoning_effort')):
                if store.one("SELECT id FROM tasks WHERE status IN ('queued','running','waiting','paused') LIMIT 1"):
                    raise ValueError('Finish or cancel pending tasks before changing the model connection')
            bot_changed = proposed['telegram_token'] != config.data['telegram_token']
            if bot_changed:
                from .telegram_route import guard_change
                guard_change(telegram)
                if 'telegram' in connections.active: raise ValueError('Wait for the Telegram connection test before changing bots.')
            route_changed = any(proposed[k] != config.data[k] for k in ('base_url', 'api_protocol'))
            config.update(changes)
            if bot_changed:
                from .telegram_route import ensure_route
                ensure_route(telegram)
            if route_changed: runtime.model.context_limits.clear()
            if changes.get('computer_enabled') is False or 'computer_command' in changes:
                active = {key[0] for key in runtime.computer_grants.grants}
                active.update(row['task'] for row in store.rows("SELECT DISTINCT task FROM actions WHERE name='computer' AND status IN ('pending','approved','executing')"))
                runtime.computer_grants.revoke_all()
                for task_id in active:
                    task = store.one('SELECT status FROM tasks WHERE id=?', (task_id,))
                    if task and task['status'] in {'running','waiting','paused'}: runtime.cancel(task_id)
        return web.json_response(config.public())

    async def provider_profiles(request):
        from .provider_profiles import summaries, save_current, activate, delete
        if request.method == 'POST':
            data = await request.json()
            action = data.get('action')
            if action == 'save':
                save_current(config, data.get('name'))
            elif action == 'activate':
                if store.one("SELECT id FROM tasks WHERE status IN ('queued','running','waiting','paused') LIMIT 1"):
                    raise ValueError('Finish or cancel pending tasks before changing the model connection')
                activate(config, data.get('id'))
                if hasattr(runtime.model, 'context_limits'): runtime.model.context_limits.clear()
            elif action == 'delete':
                delete(config, data.get('id'))
            else:
                raise ValueError('Choose save, activate or delete.')
        return web.json_response({'profiles': summaries(config)})

    async def retry_delivery(request):
        data = await request.json()
        row = store.one('SELECT * FROM deliveries WHERE destination=? AND event=?', (data['destination'],int(request.match_info['event'])))
        if not row or row['status'] != 'failed': raise ValueError('Only a confirmed rejected delivery can be retried')
        store.run("UPDATE deliveries SET status='pending',error=NULL WHERE destination=? AND event=?", (row['destination'],row['event']))
        return web.json_response({'ok':True})

    async def confirm_delivery(request):
        data = await request.json()
        if data.get('received') is not True: raise ValueError('Confirm that the message arrived in Telegram')
        destination, event = data.get('destination'), int(request.match_info['event'])
        row = store.one('SELECT status FROM deliveries WHERE destination=? AND event=?', (destination,event))
        if not row or row['status'] != 'unknown': raise ValueError('This delivery is not awaiting confirmation')
        store.run("UPDATE deliveries SET status='confirmed',error='Confirmed received by the user',updated=? WHERE destination=? AND event=? AND status='unknown'", (time.time(),destination,event))
        return web.json_response({'ok':True, 'status':'confirmed'})

    async def connection_test(request):
        return web.json_response(await connections.check(request.match_info['service']))

    async def voice_status(request):
        return web.json_response(voice.status())

    async def voice_transcribe(request):
        if request.content_type != 'multipart/form-data':
            raise ValueError('Upload one audio recording')
        if request.content_length and request.content_length > MAX_AUDIO_BYTES + 65536:
            return web.json_response({'error': 'Recording exceeds the 20 MB limit'}, status=413)
        try:
            async with asyncio.timeout(30):
                reader = await request.multipart()
                part = await reader.next()
                if part is None or part.name != 'file' or not part.filename:
                    raise ValueError('Upload one audio recording')
                audio = bytearray()
                while chunk := await part.read_chunk(65536):
                    audio.extend(chunk)
                    if len(audio) > MAX_AUDIO_BYTES:
                        return web.json_response({'error': 'Recording exceeds the 20 MB limit'}, status=413)
                if await reader.next() is not None:
                    raise ValueError('Upload only one recording at a time')
        except TimeoutError:
            raise ValueError('Recording upload timed out. Try again.') from None
        return web.json_response(await voice.transcribe(bytes(audio), part.filename, part.headers.get('Content-Type', 'audio/webm')))

    async def voice_speech(request):
        body = await request.json()
        result = await voice.speak(body.get('text', ''), body.get('voice'))
        return web.Response(body=result['audio'], content_type=result['content_type'])

    async def computer_status(request):
        return web.json_response(await runtime.tools.computer_status())

    async def library(request):
        from .library import catalog
        return web.json_response({'items': catalog(store)})

    async def skills(request):
        registry = runtime.tools.skills(refresh=True)
        return web.json_response({'skills': [s.public() for s in registry.skills.values()],
                                  'errors': [{'error': runtime.safe_error(e.get('error', 'Skill unavailable'))} for e in registry.errors[:20]]})

    async def skill_detail(request):
        registry = runtime.tools.skills()
        return web.json_response(registry.load(request.match_info['id']))

    async def computer_permission(request):
        body = await request.json()
        return web.json_response(await runtime.tools.computer_status(body.get('permission')))

    async def state(request):
        from .schedule_rules import describe as describe_schedule
        saved = store.one("SELECT value FROM kv WHERE key='companion:room'")
        return web.json_response({'companion_room': saved['value'] if saved else None, 'event_cursor': store.one('SELECT COALESCE(MAX(seq),0) AS value FROM events')['value'], 'rooms': store.rows('SELECT * FROM rooms ORDER BY created DESC'),
            'tasks': store.rows("SELECT id,room,prompt,status,model,parent,reply_to,error,created,EXISTS(SELECT 1 FROM kv WHERE key='introduction:'||tasks.id) AS introduction FROM tasks ORDER BY created DESC LIMIT 200"),
            'approvals': [runtime.computer_grants.enrich(a) for a in store.rows("SELECT a.* FROM actions a JOIN tasks t ON t.id=a.task WHERE a.status='pending' AND t.status IN ('running','waiting','paused')")],
            'memories': store.rows('SELECT * FROM memories ORDER BY updated DESC'),
            'schedules': [describe_schedule(store, job) for job in store.rows('SELECT * FROM schedules ORDER BY due')],
            'images': store.rows('SELECT id,room,task,title,source_url,credit,created FROM images ORDER BY created DESC LIMIT 200'),
            'outputs': store.rows('SELECT id,room,task,name,bytes,created FROM outputs ORDER BY created DESC LIMIT 200'),
            'schedule_runs': store.rows("SELECT r.*,t.status,t.error,(SELECT CASE WHEN COUNT(*)=0 THEN NULL WHEN SUM(d.status='unknown')>0 THEN 'Delivery unconfirmed' WHEN SUM(d.status='failed')>0 THEN 'Not delivered' WHEN SUM(d.status IN ('sending','pending'))>0 THEN 'Sending' WHEN SUM(d.status='confirmed')>0 THEN 'Confirmed by you' ELSE 'Delivered' END FROM deliveries d JOIN events e ON e.seq=d.event WHERE e.task=r.task AND e.kind='assistant.final') AS delivery FROM schedule_runs r JOIN tasks t ON t.id=r.task ORDER BY r.created DESC LIMIT 100"),
            'telegram': {'paired': bool(store.one("SELECT id FROM channels WHERE id LIKE 'telegram:%'")), 'paired_at': store.one("SELECT COALESCE(MAX(created),0) AS value FROM channels WHERE id LIKE 'telegram:%'")['value'], 'error': telegram.last_error or telegram.intake.error()},
            'connections': connections.states(), 'browser': runtime.tools.browser_status(),
            'deliveries': store.rows("SELECT d.destination,d.event,d.status,d.error,d.updated,e.kind,e.created,substr(json_extract(e.data,'$.text'),1,240) AS preview FROM deliveries d JOIN events e ON e.seq=d.event WHERE d.status IN ('failed','unknown') ORDER BY d.updated DESC LIMIT 50"),
            'desktop': {'connected': bool(runtime.desktop), 'jobs': runtime.desktop.jobs() if runtime.desktop else []},
            'config': config.public()})

    async def room(request):
        d = await request.json()
        workspace = Path(d.get('workspace') or (config.home / 'projects' / secrets.token_hex(6))).expanduser().resolve()
        if workspace.is_file(): raise ValueError('Choose a directory')
        workspace.mkdir(parents=True, exist_ok=True)
        return web.json_response({'id': store.room(d.get('title') or 'New chat', workspace)})

    async def history(request):
        if 'limit' in request.query:
            before = int(request.query['before']) if 'before' in request.query else None
            return web.json_response(store.timeline(request.match_info['room'], request.query['limit'], before))
        return web.json_response(store.with_reactions(store.rows("SELECT id,task,body,created,EXISTS(SELECT 1 FROM kv WHERE key='introduction:'||messages.task) AS introduction FROM messages WHERE room=? ORDER BY id", (request.match_info['room'],))))

    def persistent_room():
        workspace = config.home / 'projects' / 'companion'
        workspace.mkdir(parents=True, exist_ok=True)
        return store.companion_room(workspace)

    async def companion(request):
        return web.json_response({'id': persistent_room()})

    async def companion_workspace(request):
        ident = persistent_room()
        if store.one("SELECT id FROM tasks WHERE room=? AND status IN ('queued','running','waiting','paused')", (ident,)):
            raise ValueError('Finish or cancel the current task before changing folders')
        data = await request.json()
        folder = str(data.get('workspace', '')).strip()
        if not folder:
            raise ValueError('Choose a folder')
        workspace = Path(folder).expanduser().resolve()
        if workspace.is_file():
            raise ValueError('Choose a directory')
        workspace.mkdir(parents=True, exist_ok=True)
        store.run('UPDATE rooms SET workspace=? WHERE id=?', (str(workspace), ident))
        return web.json_response({'id': ident, 'workspace': str(workspace)})

    async def introduction(request):
        d = await request.json()
        request_id = str(d.get('request_id', ''))
        if len(request_id) != 36: raise ValueError('Invalid introduction request')
        existing = store.one('SELECT value FROM kv WHERE key=?', ('incoming:introduction:' + request_id,))
        if existing:
            task = store.one('SELECT id,room FROM tasks WHERE id=?', (existing['value'],))
            return web.json_response(task)
        room_id = persistent_room()
        prompt = 'Your name is ' + json.dumps(config.data['name']) + '. Introduce yourself with exactly that name in one short, natural sentence. Do not list capabilities, ask questions or use tools.'
        task_id = runtime.submit(room_id, prompt, source='introduction:' + request_id)
        store.run('INSERT INTO kv VALUES(?,?)', ('introduction:' + task_id, 'true'))
        return web.json_response({'id': task_id, 'room': room_id})

    async def submit(request):
        d = await request.json()
        return web.json_response({'id': runtime.submit(d['room'], d['prompt'], source=d.get('request_id'), model=d.get('model'), reply_to=d.get('reply_to'))})

    async def control(request):
        d = await request.json(); ident, action = request.match_info['task'], request.match_info['action']
        if action == 'cancel': runtime.cancel(ident)
        elif action == 'resume': runtime.resume(ident)
        elif action == 'steer': runtime.steer(ident, d['text'])
        else: raise ValueError('Unknown task action')
        return web.json_response({'ok': True})

    async def decision(request):
        d = await request.json()
        if 'answer' in d: runtime.answer(d['id'], d['answer'], d['fingerprint'])
        else: await runtime.computer_grants.approve(d['id'], bool(d.get('accept')), d['fingerprint'], d.get('scope'))
        return web.json_response({'ok': True})

    async def compact(request):
        room = request.match_info['room']
        if store.one("SELECT id FROM tasks WHERE room=? AND status IN ('running','waiting')", (room,)): raise ValueError('Wait for the current task before compacting')
        return web.json_response(await runtime.compact(room))

    async def usage(request):
        from .usage import recent
        return web.json_response({'requests': recent(store), 'note': 'Provider-reported usage. Missing counters are unknown, not zero. This is not an account balance or invoice.'})

    async def models(request): return web.json_response(await runtime.model.models())
    async def discover_models(request):
        values = await request.json()
        if not isinstance(values, dict) or set(values) - {'base_url', 'api_protocol', 'api_key', 'model', 'reasoning_effort'}:
            raise ValueError('Invalid model connection')
        # Discovery never saves the draft, generates text or pulls a model.
        draft = SimpleNamespace(data=config.proposed(values))
        try:
            return web.json_response(await Model(draft).models())
        except Exception:
            raise ValueError('Could not list models. Check the server and key, or enter a model ID manually.') from None
    async def pair(request):
        if not config.data.get('telegram_token'):
            raise ValueError('Add the token from BotFather first.')
        try:
            bot = await telegram.api('getMe', {})
            username = bot.get('username', '')
            if not bot.get('is_bot') or not re.fullmatch(r'[A-Za-z0-9_]{5,32}', username):
                raise ValueError()
        except Exception:
            raise ValueError('Could not connect to your bot. Check the BotFather token and try again.') from None
        data = telegram.pairing()
        data.update({'bot_name': bot.get('first_name') or username,
                     'url': 'https://t.me/' + username + '?start=' + data['command'].split(' ', 1)[1]})
        return web.json_response(data)
    async def gmail_start(request): return web.json_response({'url': runtime.gmail.start('http://' + request.host + '/oauth/gmail')})
    async def gmail_callback(request):
        await runtime.gmail.callback(request.query.get('state', ''), request.query.get('code', ''))
        return web.Response(text='Gmail connected. You can close this tab and return to Dot Companion.')

    async def memory(request):
        d = await request.json()
        if request.method == 'DELETE': store.forget_memory(d['id'])
        else: store.remember(d.get('scope', 'user'), d['key'], d['value'], 'user', d.get('revision'))
        return web.json_response({'ok': True})

    async def reaction(request):
        data = await request.json()
        return web.json_response(store.react(request.match_info['room'], int(request.match_info['message']), 'user', data.get('emoji')))

    async def schedule_control(request):
        data = await request.json()
        return web.json_response(runtime.update_schedule(data['room'], request.match_info['schedule'], request.match_info['action'], data))

    async def schedule(request):
        d = await request.json()
        if request.method == 'DELETE':
            job = store.one('SELECT room FROM schedules WHERE id=?', (d['id'],))
            store.run('DELETE FROM schedules WHERE id=?', (d['id'],))
            if job: store.event(job['room'], None, 'schedule.changed', {'id': d['id']})
            result = {'ok': True}
        else: result = runtime.schedule(d['room'], d['prompt'], d.get('due'), d.get('interval', 0), d.get('delay_seconds'), d.get('kind', 'task'), d.get('recurrence'), d.get('catch_up', 'run_once'), d.get('grace_seconds', 300))
        return web.json_response(result)

    async def output(request):
        from urllib.parse import quote
        row = store.one('SELECT * FROM outputs WHERE id=?', (request.match_info['output'],))
        if not row: raise web.HTTPNotFound()
        path = Path(row['path']).resolve()
        if not path.is_relative_to((config.home / 'artifacts').resolve()) or not path.is_file(): raise web.HTTPNotFound()
        if request.query.get('preview') == '1':
            if path.stat().st_size > 100000: raise ValueError('File exceeds the preview limit')
            return web.json_response({'name': row['name'], 'content': path.read_text(errors='replace')})
        response = web.FileResponse(path)
        response.headers['Content-Type'] = 'application/octet-stream'
        response.headers['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(row['name'], safe='')
        return response

    async def artifact(request):
        name = request.match_info['name']
        if not re.fullmatch(r'[0-9a-f]{32}(?:-[0-9a-f]{12})?\.png', name): raise web.HTTPNotFound()
        path = config.home / 'artifacts' / name
        if path.is_symlink() or not path.is_file(): raise web.HTTPNotFound()
        return web.FileResponse(path)

    async def image(request):
        item = store.one('SELECT path,mime FROM images WHERE id=?', (request.match_info['image'],))
        if not item: raise web.HTTPNotFound()
        path = Path(item['path'])
        if path.is_symlink() or not path.is_file() or path.parent.resolve() != (config.home / 'images').resolve():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={'Content-Type': item['mime']})

    async def events(request):
        cursor = int(request.headers.get('Last-Event-ID', request.query.get('after', '0')))
        response = web.StreamResponse(headers={'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store'})
        await response.prepare(request)
        try:
            while not stopping.is_set():
                rows = store.rows('SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT 200', (cursor,))
                for event in rows:
                    event['data'] = json.loads(event['data'])
                    await response.write(f"id: {event['seq']}\ndata: {json.dumps(event)}\n\n".encode())
                    cursor = event['seq']
                if not rows: await response.write(b': keepalive\n\n')
                await asyncio.sleep(.5)
        except (ConnectionResetError, asyncio.CancelledError): pass
        return response

    app.router.add_get('/', index)
    app.router.add_get('/instance', instance)
    app.router.add_get('/static/{name:.*}', static)
    app.router.add_post('/login', login)
    app.router.add_get('/api/state', state)
    app.router.add_post('/api/connections/{service}/test', connection_test)
    app.router.add_get('/api/skills', skills)
    app.router.add_get('/api/skills/{id}', skill_detail)
    app.router.add_get('/api/voice/status', voice_status)
    app.router.add_post('/api/voice/transcribe', voice_transcribe)
    app.router.add_post('/api/voice/speech', voice_speech)
    app.router.add_post('/api/deliveries/{event}/retry', retry_delivery)
    app.router.add_post('/api/deliveries/{event}/confirm', confirm_delivery)
    app.router.add_get('/api/images/{image}', image)
    app.router.add_get('/api/usage', usage)
    app.router.add_get('/api/providers/profiles', provider_profiles)
    app.router.add_post('/api/providers/profiles', provider_profiles)
    app.router.add_get('/api/settings', settings)
    app.router.add_post('/api/settings', settings)
    app.router.add_get('/api/models', models)
    app.router.add_post('/api/models/discover', discover_models)
    app.router.add_post('/api/rooms', room)
    app.router.add_post('/api/companion', companion)
    app.router.add_post('/api/companion/workspace', companion_workspace)
    app.router.add_get('/api/rooms/{room}/history', history)
    app.router.add_post('/api/rooms/{room}/compact', compact)
    app.router.add_post('/api/tasks', submit)
    app.router.add_post('/api/introduction', introduction)
    app.router.add_post('/api/tasks/{task}/{action}', control)
    app.router.add_post('/api/decision', decision)
    app.router.add_post('/api/rooms/{room}/messages/{message}/reaction', reaction)
    app.router.add_post('/api/schedules/{schedule}/{action}', schedule_control)
    for method in ('POST', 'DELETE'):
        app.router.add_route(method, '/api/memory', memory)
        app.router.add_route(method, '/api/schedules', schedule)
    app.router.add_post('/api/telegram/pair', pair)
    app.router.add_post('/api/gmail/connect', gmail_start)
    app.router.add_get('/oauth/gmail', gmail_callback)
    app.router.add_get('/api/events', events)
    app.router.add_get('/artifacts/{name}', artifact)
    app.router.add_get('/api/outputs/{output}', output)
    app.router.add_get('/api/library', library)
    app.router.add_get('/api/computer/status', computer_status)
    app.router.add_post('/api/computer/permissions', computer_permission)

    async def startup(app):
        runtime.start(); telegram.worker = asyncio.create_task(telegram.loop())

    async def cleanup(app):
        telegram.worker.cancel(); await asyncio.gather(telegram.worker, return_exceptions=True)
        await runtime.close(); store.close()

    async def shutdown(app):
        stopping.set()

    app.on_shutdown.append(shutdown)
    app.on_startup.append(startup); app.on_cleanup.append(cleanup)
    return app


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'service':
        from .service import main as service
        return service(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'credentials':
        p=argparse.ArgumentParser(description='Move Companion secrets to the OS credential store')
        p.add_argument('action',choices=['secure'])
        p.add_argument('--home',default=str(Path.home()/'.dot-companion'))
        a=p.parse_args(sys.argv[2:]); Config(a.home).secure_credentials()
        print('Credentials saved in your OS store. Existing backups may still contain previous file-based secrets.')
        return
    if len(sys.argv) > 1 and sys.argv[1] == 'doctor':
        from .doctor import main as doctor
        return doctor(sys.argv[2:])
    parser = argparse.ArgumentParser(description='Dot Companion')
    parser.add_argument('--home', default=str(Path.home() / '.dot-companion'))
    parser.add_argument('--port', type=int, default=8734)
    parser.add_argument('--open', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    config = Config(args.home)
    from .launch import reserve
    try: listener = reserve(config, args.port, reopen=args.open)
    except ValueError as exc: raise SystemExit(str(exc)) from None
    url = f'http://127.0.0.1:{args.port}/#' + config.data['local_token']
    (config.home / 'launch-url.txt').write_text(url)
    print(f'Dot Companion: http://127.0.0.1:{args.port} (local unlock link saved in {config.home / "launch-url.txt"})', flush=True)
    if listener is None:
        import webbrowser
        webbrowser.open(url)
        print('Opened your running Companion. If you just updated, restart that instance to use the new version.', flush=True)
        return
    app = create_app(config)
    if args.open:
        async def open_when_listening(app):
            import webbrowser
            asyncio.get_running_loop().call_later(.5, webbrowser.open, url)
        app.on_startup.append(open_when_listening)
    web.run_app(app, sock=listener, print=None, access_log=None)


if __name__ == '__main__': main()
