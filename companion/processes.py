"""Bounded, conversation-owned command sessions. Never adopt an existing PID."""
import asyncio
import os
import signal
import time
import uuid


class Processes:
    def __init__(self):
        self.sessions = {}
        self.start_lock = asyncio.Lock()

    def owned(self, room, ident):
        entry = self.sessions.get(ident)
        if not entry or entry['room'] != room:
            raise ValueError('Process is not available in this conversation. Sessions do not survive an app restart.')
        return entry

    async def start(self, room, task, argv, cwd, lifetime=300):
        async with self.start_lock:
            return await self._start(room, task, argv, cwd, lifetime)

    async def _start(self, room, task, argv, cwd, lifetime):
        if type(lifetime) is not int or not 1 <= lifetime <= 1800:
            raise ValueError('Choose a process lifetime from 1 to 1800 seconds')
        if sum(e['process'].returncode is None or not e['reader'].done() for e in self.sessions.values()) >= 4:
            raise ValueError('Four processes are already running. Stop one first.')
        if len(self.sessions) >= 32:
            for ident in list(self.sessions):
                if self.sessions[ident]['process'].returncode is not None and self.sessions[ident]['reader'].done():
                    self.sessions[ident]['timer'].cancel()
                    del self.sessions[ident]
                    if len(self.sessions) < 32: break
        if len(self.sessions) >= 32:
            raise ValueError('Process session limit reached. Finish active sessions first.')
        spawn = asyncio.create_task(asyncio.create_subprocess_exec(*argv, cwd=cwd, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, start_new_session=os.name=='posix'))
        cancelled = False
        try:
            process = await asyncio.shield(spawn)
        except asyncio.CancelledError:
            process = await spawn
            cancelled = True
        ident = uuid.uuid4().hex
        entry = {'room':room,'task':task,'process':process,'buffer':bytearray(),'base':0,'started':time.time(),'lifetime':lifetime}
        self.sessions[ident] = entry
        entry['reader'] = asyncio.create_task(self.drain(entry))
        entry['timer'] = asyncio.create_task(self.expire(entry))
        if cancelled:
            await self.stop_entry(entry)
            entry['timer'].cancel()
            raise asyncio.CancelledError()
        return {'id':ident,'status':'running','lifetime_seconds':lifetime}

    async def drain(self, entry):
        while True:
            chunk = await entry['process'].stdout.read(8192)
            if not chunk: break
            entry['buffer'].extend(chunk)
            if len(entry['buffer']) > 1024*1024:
                excess=len(entry['buffer'])-1024*1024;del entry['buffer'][:excess];entry['base']+=excess
        await entry['process'].wait()

    async def expire(self, entry):
        try: await asyncio.wait_for(asyncio.shield(entry['process'].wait()), entry['lifetime'])
        except asyncio.TimeoutError: await self.stop_entry(entry)

    async def stop_entry(self, entry):
        process=entry['process']
        if process.returncode is None:
            try:
                if os.name=='posix': os.killpg(process.pid, signal.SIGTERM)
                else: process.terminate()
            except ProcessLookupError: pass
            try: await asyncio.wait_for(process.wait(), 2)
            except asyncio.TimeoutError:
                try:
                    if os.name=='posix': os.killpg(process.pid, signal.SIGKILL)
                    else: process.kill()
                except ProcessLookupError: pass
                await process.wait()
        try: await asyncio.wait_for(asyncio.shield(entry['reader']), 2)
        except asyncio.TimeoutError:
            entry['reader'].cancel(); await asyncio.gather(entry['reader'], return_exceptions=True)

    async def action(self, room, args):
        entry=self.owned(room,args.get('id'));process=entry['process'];action=args['action']
        if action=='stop': await self.stop_entry(entry)
        elif action=='write':
            value=args.get('text','')
            if not isinstance(value,str) or len(value.encode())>16000: raise ValueError('Input exceeds 16 KB')
            if process.returncode is not None: raise ValueError('Process has finished')
            process.stdin.write(value.encode());await asyncio.wait_for(process.stdin.drain(),5)
        elif action not in {'read','status'}: raise ValueError('Unknown process action')
        offset=args.get('offset',entry['base'])
        if type(offset) is not int or offset<0: raise ValueError('Choose a non-negative byte offset')
        start=min(max(offset,entry['base']),entry['base']+len(entry['buffer']));end=min(start+16000,entry['base']+len(entry['buffer']))
        return {'id':args['id'],'status':'running' if process.returncode is None else 'finished',
                'exit_code':process.returncode,'text':bytes(entry['buffer'][start-entry['base']:end-entry['base']]).decode(errors='replace'),
                'next_offset':end,'older_output_dropped':offset<entry['base'],'has_more':end<entry['base']+len(entry['buffer'])}

    async def cancel_task(self, task):
        await asyncio.gather(*(self.stop_entry(e) for e in self.sessions.values() if e['task']==task))

    async def close(self):
        await asyncio.gather(*(self.stop_entry(e) for e in self.sessions.values()))
        for entry in self.sessions.values(): entry['timer'].cancel()
        await asyncio.gather(*(e['timer'] for e in self.sessions.values()),return_exceptions=True)
