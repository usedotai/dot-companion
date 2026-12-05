"""Opt-in external coding sessions with bounded streams and explicit approvals."""
import asyncio
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import signal
import time
import uuid

LINE_LIMIT = 1024 * 1024
STREAM_LIMIT = 16 * 1024 * 1024
ID = re.compile(r'^[a-zA-Z0-9_-]{1,128}$')


class HarnessError(ValueError):
    pass


async def _nothing(event):
    return None


async def _deny(event):
    return False


def _identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise HarnessError('Invalid coding session identifier')
    return value


def _prompt(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 60000:
        raise HarnessError('Enter a coding task of at most 60,000 characters')
    return value


async def _terminate(process):
    if process.returncode is not None:
        return
    try:
        if os.name == 'posix':
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
    except ProcessLookupError:
        return
    try:
        await asyncio.wait_for(process.wait(), 3)
    except asyncio.TimeoutError:
        try:
            if os.name == 'posix':
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
        await process.wait()


class _Stream:
    def __init__(self, process, emit, approve):
        self.process, self.emit, self.approve = process, emit, approve
        self.total, self.seq = 0, 0
        self.queue = deque()
        self.thread = None
        self.items = {}
        self.pending = {}

    async def send(self, value):
        line = json.dumps(value, ensure_ascii=False).encode() + b'\n'
        if len(line) > LINE_LIMIT:
            raise HarnessError('Coding request is too large')
        self.process.stdin.write(line)
        await self.process.stdin.drain()

    async def read(self):
        try:
            line = await self.process.stdout.readline()
        except (ValueError, asyncio.LimitOverrunError) as exc:
            raise HarnessError('Coding agent exceeded the stream limit') from exc
        if not line:
            raise HarnessError('Coding agent disconnected. The last action may have completed; it was not replayed')
        self.total += len(line)
        if len(line) > LINE_LIMIT or self.total > STREAM_LIMIT:
            raise HarnessError('Coding agent exceeded the stream limit')
        try:
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ValueError, UnicodeError) as exc:
            raise HarnessError('Coding agent returned an invalid protocol message') from exc

    async def approval(self, value):
        method, params = value.get('method'), value.get('params', {})
        known = {'item/commandExecution/requestApproval', 'item/fileChange/requestApproval'}
        if method not in known or not isinstance(params, dict):
            await self.send({'id': value['id'], 'error': {'code': -32601, 'message': 'Unsupported request'}})
            return
        if not self.thread or params.get('threadId') != self.thread:
            await self.send({'id': value['id'], 'result': {'decision': 'cancel'}})
            return
        item = self.items.get(params.get('itemId'), {})
        request = {'kind': 'command' if 'commandExecution' in method else 'file_change',
                   'command': params.get('command'), 'cwd': params.get('cwd'),
                   'reason': params.get('reason'), 'changes': item.get('changes', []),
                   'thread_id': self.thread, 'item_id': params.get('itemId')}
        # Never widen access for a session or accept persistent policy amendments.
        accepted = False
        if request['kind'] != 'file_change' or request['changes']:
            accepted = await self.approve(request)
        await self.send({'id': value['id'], 'result': {'decision': 'accept' if accepted is True else 'decline'}})

    async def request(self, method, params):
        self.seq += 1
        ident = self.seq
        await self.send({'id': ident, 'method': method, 'params': params})
        while True:
            value = await self.read()
            if value.get('id') == ident and 'method' not in value:
                if 'error' in value:
                    raise HarnessError('Coding agent rejected ' + method)
                result = value.get('result')
                if not isinstance(result, dict):
                    raise HarnessError('Coding agent returned an invalid response')
                return result
            if 'id' in value and 'method' in value:
                await self.approval(value)
            elif 'method' in value:
                self.remember(value)
                if len(self.queue) >= 1024:
                    raise HarnessError('Coding agent sent too many pending events')
                self.queue.append(value)

    def remember(self, value):
        if value.get('method') in {'item/started', 'item/completed'}:
            item = value.get('params', {}).get('item', {})
            if isinstance(item, dict) and isinstance(item.get('id'), str):
                self.items[item['id']] = item
                if len(self.items) > 1000:
                    self.items.pop(next(iter(self.items)))

    async def control(self, method, params):
        ident = 'control_' + uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self.pending[ident] = future
        try:
            await self.send({'id': ident, 'method': method, 'params': params})
            return await asyncio.wait_for(future, 15)
        finally:
            self.pending.pop(ident, None)

    async def next(self):
        while True:
            value = self.queue.popleft() if self.queue else await self.read()
            if 'id' in value and 'method' in value:
                await self.approval(value)
            elif 'method' in value:
                self.remember(value)
                return value
            elif value.get('id') in self.pending:
                future = self.pending[value['id']]
                if not future.done():
                    if 'error' in value:
                        future.set_exception(HarnessError('Coding agent rejected the control request'))
                    else:
                        future.set_result(value.get('result', {}))


class HarnessManager:
    """One active turn per local session. Restart never silently resumes work."""
    def __init__(self, home, commands=None):
        self.home = Path(home)
        self.path = self.home / 'coding-sessions.json'
        self.commands = commands or {'codex': ['codex'], 'claude': ['claude']}
        self.sessions = json.loads(self.path.read_text()) if self.path.exists() else {}
        if not isinstance(self.sessions, dict) or len(self.sessions) > 1000:
            raise HarnessError('Invalid coding session registry')
        self.active = {}
        for session in self.sessions.values():
            if session.get('status') == 'running':
                session['status'] = 'interrupted'
        if self.path.exists():
            self._save()

    def _save(self):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(self.sessions, stream)
        os.replace(temporary, self.path)

    def list(self, owner=None):
        return [{k: v for k, v in value.items() if k != 'upstream_id'}
                for value in self.sessions.values() if owner is None or value.get('owner') == owner]

    def command(self, kind):
        if kind not in {'codex', 'claude'}:
            raise HarnessError('Choose Codex or Claude Code')
        value = self.commands.get(kind)
        if not isinstance(value, list) or not value or len(value) > 8 or not all(isinstance(x, str) and x for x in value):
            raise HarnessError('Configure the coding agent executable')
        binary = shutil.which(value[0])
        if not binary:
            raise HarnessError('The selected coding agent is not installed')
        return [binary, *value[1:]]

    async def run(self, kind, task_id, prompt, workspace, session_id=None, emit=None, approve=None, owner=None, timeout=1800):
        _identifier(task_id); _prompt(prompt)
        if owner is not None:
            _identifier(owner)
        workspace = str(Path(workspace).expanduser().resolve(strict=True))
        if not Path(workspace).is_dir():
            raise HarnessError('Choose an existing project directory')
        command = self.command(kind)
        if task_id in self.active or len(self.active) >= 4:
            raise HarnessError('A coding task is already running or the session limit was reached')
        if session_id:
            _identifier(session_id)
            session = self.sessions.get(session_id)
            if not session or session['kind'] != kind or session['workspace'] != workspace or session.get('owner') != owner:
                raise HarnessError('Coding session does not belong to this conversation and project')
            if any(x['session']['id'] == session_id for x in self.active.values()):
                raise HarnessError('This coding session is already running')
            if not session.get('upstream_id'):
                raise HarnessError('This session did not start successfully. Start a new session')
        else:
            if len(self.sessions) >= 1000:
                raise HarnessError('Coding session limit reached')
            session_id = uuid.uuid4().hex
            session = {'id': session_id, 'kind': kind, 'workspace': workspace, 'owner': owner,
                       'upstream_id': '', 'created_at': time.time()}
            self.sessions[session_id] = session
        session.update(status='running', updated_at=time.time())
        self._save()
        entry = {'session': session, 'task': asyncio.current_task(), 'process': None, 'stream': None, 'turn_id': None}
        self.active[task_id] = entry
        callback = emit or _nothing
        async def event(value):
            await callback({'session_id': session_id, **value})
        try:
            async with asyncio.timeout(min(max(timeout, 1), 3600)):
                if kind == 'codex':
                    result = await self._codex(command, entry, prompt, event, approve or _deny)
                else:
                    result = await self._claude(command, entry, prompt, event, approve or _deny)
            session['status'] = 'completed'
            return {'session_id': session_id, 'status': 'completed', 'text': result}
        except asyncio.CancelledError:
            session['status'] = 'cancelled'
            raise
        except Exception:
            session['status'] = 'interrupted'
            raise
        finally:
            if entry['process']:
                await _terminate(entry['process'])
            session['updated_at'] = time.time()
            self._save()
            self.active.pop(task_id, None)

    async def _spawn(self, command, entry):
        try:
            process = await asyncio.create_subprocess_exec(*command, cwd=entry['session']['workspace'],
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, limit=LINE_LIMIT + 1,
                env={key: value for key, value in os.environ.items() if key in {
                    'PATH', 'HOME', 'USER', 'LANG', 'TMPDIR', 'SYSTEMROOT', 'CODEX_HOME',
                    'ANTHROPIC_API_KEY', 'ANTHROPIC_BASE_URL', 'CLAUDE_CONFIG_DIR'}},
                start_new_session=os.name == 'posix')
        except OSError as exc:
            raise HarnessError('Could not start the coding agent') from exc
        entry['process'] = process
        return process

    async def _codex(self, command, entry, prompt, emit, approve):
        process = await self._spawn([*command, 'app-server', '--listen', 'stdio://'], entry)
        stream = entry['stream'] = _Stream(process, emit, approve)
        await stream.request('initialize', {'clientInfo': {'name': 'dot_companion', 'version': '0.1.0'}})
        await stream.send({'method': 'initialized', 'params': {}})
        session = entry['session']
        params = {'cwd': session['workspace'], 'sandbox': 'read-only', 'approvalPolicy': 'untrusted'}
        if session['upstream_id']:
            params['threadId'] = session['upstream_id']
            method = 'thread/resume'
        else:
            method = 'thread/start'
        response = await stream.request(method, params)
        if response.get('approvalPolicy') != 'untrusted' or response.get('sandbox', {}).get('type') != 'readOnly':
            raise HarnessError('Coding agent did not apply the requested approval and sandbox policy')
        thread = response.get('thread', {}).get('id')
        _identifier(thread)
        if session['upstream_id'] and session['upstream_id'] != thread:
            raise HarnessError('Coding agent resumed a different session')
        session['upstream_id'] = stream.thread = thread
        self._save()
        await emit({'type': 'connected'})
        response = await stream.request('turn/start', {'threadId': thread,
            'input': [{'type': 'text', 'text': prompt}], 'approvalPolicy': 'untrusted'})
        entry['turn_id'] = response.get('turn', {}).get('id')
        _identifier(entry['turn_id'])
        final = ''
        while True:
            value = await stream.next()
            method, params = value['method'], value.get('params', {})
            if not isinstance(params, dict) or params.get('threadId') not in {None, thread}:
                continue
            if method in {'item/started', 'item/completed'}:
                item = params.get('item', {})
                if not isinstance(item, dict):
                    continue
                if item.get('id'):
                    stream.items[item['id']] = item
                    if len(stream.items) > 1000:
                        stream.items.pop(next(iter(stream.items)))
                if item.get('type') == 'agentMessage' and method == 'item/completed':
                    final = str(item.get('text', ''))[:200000]
                await emit({'type': 'progress', 'action': item.get('type'), 'state': 'completed' if method.endswith('completed') else 'started'})
            elif method == 'item/agentMessage/delta':
                await emit({'type': 'text', 'text': str(params.get('delta', ''))[:16000]})
            elif method == 'turn/completed':
                turn = params.get('turn', {})
                if turn.get('id') != entry['turn_id']:
                    continue
                if turn.get('status') != 'completed':
                    raise HarnessError('Coding task ended without completing. Review its progress before retrying')
                return final
            elif method == 'error':
                await emit({'type': 'attention', 'text': 'The coding agent reported an error'})

    async def _claude(self, command, entry, prompt, emit, approve):
        session = entry['session']
        args = [*command, '-p', '--verbose', '--input-format', 'stream-json',
                '--output-format', 'stream-json', '--include-partial-messages',
                '--permission-prompt-tool', 'stdio', '--permission-mode', 'default',
                '--tools', 'Read,Write,Edit,Glob,Grep,Bash', '--disable-slash-commands',
                '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--setting-sources', '']
        if session['upstream_id']:
            args += ['--resume', session['upstream_id']]
        else:
            session['upstream_id'] = str(uuid.uuid4())
            args += ['--session-id', session['upstream_id']]
            self._save()
        process = await self._spawn(args, entry)
        stream = entry['stream'] = _Stream(process, emit, approve)
        await stream.send({'type': 'control_request', 'request_id': 'dot_init', 'request': {
            'subtype': 'initialize', 'skills': [], 'hooks': {'PreToolUse': [
                {'matcher': '*', 'hookCallbackIds': ['dot_permission'], 'onFailure': 'block', 'timeout': 600}]}}})
        async with asyncio.timeout(45):
            while True:
                value = await stream.read()
                if value.get('type') == 'control_response':
                    response = value.get('response', {})
                    if response.get('request_id') != 'dot_init':
                        continue
                    result = response.get('response', {})
                    if response.get('subtype') != 'success' or not result.get('hook_on_failure_supported') or result.get('hooks_applied') is False:
                        raise HarnessError('This Claude Code version cannot enforce Companion approvals. Update the CLI before running coding tasks')
                    break
                if value.get('type') == 'control_request':
                    await self._claude_approval(stream, value, approve)
        await stream.send({'type': 'user', 'session_id': session['upstream_id'],
            'message': {'role': 'user', 'content': prompt}, 'parent_tool_use_id': None})
        await emit({'type': 'connected'})
        while True:
            value = await stream.read()
            kind = value.get('type')
            if kind == 'control_request':
                await self._claude_approval(stream, value, approve)
            elif kind == 'system' and value.get('subtype') == 'init':
                if value.get('session_id') != session['upstream_id']:
                    raise HarnessError('Coding agent returned a different session')
            elif kind == 'stream_event':
                delta = value.get('event', {}).get('delta', {})
                if delta.get('type') == 'text_delta':
                    await emit({'type': 'text', 'text': str(delta.get('text', ''))[:16000]})
            elif kind == 'assistant':
                for block in value.get('message', {}).get('content', []):
                    if block.get('type') == 'tool_use':
                        await emit({'type': 'progress', 'action': block.get('name'), 'state': 'started'})
            elif kind == 'result':
                if value.get('is_error') or value.get('subtype') != 'success':
                    raise HarnessError('Claude Code could not complete this task')
                return str(value.get('result', ''))[:200000]

    async def _claude_approval(self, stream, value, approve):
        request = value.get('request', {})
        response = {'subtype': 'error', 'request_id': value.get('request_id'), 'error': 'Unsupported control request'}
        if isinstance(request, dict):
            subtype = request.get('subtype')
            hook = subtype == 'hook_callback' and request.get('callback_id') == 'dot_permission'
            data = request.get('input', {}) if hook else request
            valid = isinstance(data, dict) and (hook or subtype == 'can_use_tool')
            name = data.get('tool_name') if valid else None
            args = (data.get('tool_input', {}) if hook else data.get('input', {})) if valid else {}
            allowed_tools = {'Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash'}
            accepted = False
            if valid and name in allowed_tools and isinstance(args, dict):
                accepted = await approve({'kind': 'tool', 'tool': name, 'arguments': args,
                    'tool_use_id': request.get('tool_use_id')}) is True
            if hook:
                payload = {'hookSpecificOutput': {'hookEventName': 'PreToolUse',
                    'permissionDecision': 'allow' if accepted else 'deny',
                    'permissionDecisionReason': 'Companion user decision'}}
                response = {'subtype': 'success', 'request_id': value.get('request_id'), 'response': payload}
            elif subtype == 'can_use_tool':
                payload = {'behavior': 'allow', 'updatedInput': args} if accepted else {'behavior': 'deny', 'message': 'Companion did not approve this action'}
                response = {'subtype': 'success', 'request_id': value.get('request_id'), 'response': payload}
        await stream.send({'type': 'control_response', 'response': response})

    async def steer(self, task_id, prompt):
        _prompt(prompt)
        entry = self.active.get(task_id)
        if not entry or not entry['turn_id'] or entry['session']['kind'] != 'codex':
            raise HarnessError('Live steering is available only during an active Codex turn. Send a follow-up after this task')
        return await entry['stream'].control('turn/steer', {
            'threadId': entry['session']['upstream_id'], 'expectedTurnId': entry['turn_id'],
            'input': [{'type': 'text', 'text': prompt}]})

    async def cancel(self, task_id):
        entry = self.active.get(task_id)
        if not entry:
            return False
        if entry['stream'] and entry['session']['kind'] == 'claude':
            try:
                await entry['stream'].send({'type': 'control_request', 'request_id': 'dot_interrupt', 'request': {'subtype': 'interrupt'}})
            except (OSError, ConnectionError):
                pass
        if entry['stream'] and entry['turn_id']:
            try:
                await entry['stream'].send({'id': 'cancel', 'method': 'turn/interrupt',
                    'params': {'threadId': entry['session']['upstream_id'], 'turnId': entry['turn_id']}})
            except (OSError, ConnectionError):
                pass
        entry['task'].cancel()
        return True

    async def close(self):
        pending = [entry['task'] for entry in self.active.values()]
        for task_id in list(self.active):
            await self.cancel(task_id)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
