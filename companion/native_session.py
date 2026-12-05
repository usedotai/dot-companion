"""Owned native service over anonymous pipes. No listening socket or action replay."""
import asyncio
import json
from pathlib import Path
import uuid
from .native import ACTIONS, build_macos_helper, bound_accessibility


class NativeSession:
    def __init__(self):
        self.process = None
        self.identity = None
        self.lock = asyncio.Lock()
        self.idle = None

    async def close(self):
        if self.idle:
            self.idle.cancel(); self.idle = None
        process, self.process = self.process, None
        self.identity = None
        if process and process.returncode is None:
            try: process.terminate()
            except ProcessLookupError: pass
            try:
                await asyncio.wait_for(process.wait(), 2)
            except asyncio.TimeoutError:
                try: process.kill()
                except ProcessLookupError: pass
                await process.wait()

    async def _expire(self):
        try:
            await asyncio.sleep(120)
            async with self.lock:
                self.idle = None
                await self.close()
        except asyncio.CancelledError:
            pass

    async def execute(self, request):
        if request.get('action') not in ACTIONS or not isinstance(request.get('parameters', {}), dict):
            raise ValueError('Invalid native action')
        if not request.get('artifact_dir'):
            raise ValueError('A private artifact directory is required')
        root = Path(request['artifact_dir']).resolve()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        payload = dict(request)
        output = None
        if request['action'] == 'screenshot':
            ident = request.get('task_id', '')
            if len(ident) != 32 or any(c not in '0123456789abcdef' for c in ident):
                raise ValueError('Invalid task identifier')
            output = root / (ident + '-' + uuid.uuid4().hex[:12] + '.png')
            payload['screenshot_path'] = str(output)
        data = json.dumps(payload).encode() + b'\n'
        if len(data) > 1_000_000:
            raise ValueError('Native request too large')
        async with self.lock:
            if self.idle:
                self.idle.cancel(); self.idle = None
            binary = await asyncio.to_thread(build_macos_helper, root.parent / 'native-helper')
            stamp = (str(binary), binary.stat().st_mtime_ns)
            if self.identity != stamp or not self.process or self.process.returncode is not None:
                await self.close()
                self.process = await asyncio.create_subprocess_exec(str(binary), '--session', stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=1_000_001)
                self.identity = stamp
            try:
                async with asyncio.timeout(45):
                    self.process.stdin.write(data)
                    await self.process.stdin.drain()
                    line = await self.process.stdout.readline()
                result = json.loads(line)
                if not isinstance(result, dict):
                    raise ValueError('Invalid native response')
                if request['action'] == 'accessibility':
                    result = bound_accessibility(result)
                if output and not result.get('error'):
                    if not output.is_file():
                        raise ValueError('Screenshot was not saved')
                    output.chmod(0o600)
                    result['artifact'] = '/artifacts/' + output.name
                self.idle = asyncio.create_task(self._expire())
                return result
            except BaseException:
                # A timeout/cancellation may follow a completed side effect.
                # Tear down this pipe; the caller must observe, not replay.
                await self.close()
                raise
