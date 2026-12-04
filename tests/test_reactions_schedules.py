import asyncio
import json
import math
import tempfile
import time
import unittest
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.store import Store
from companion.runtime import Runtime
from companion.server import create_app
from test_runtime import ScriptModel, call


class BehaviorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.temp.name))
        self.path = self.config.home / 'test.sqlite'
        self.store = Store(self.path)
        self.room = self.store.room('Test', self.temp.name)
        self.model = ScriptModel([])
        self.runtime = Runtime(self.config, self.store, self.model)

    async def asyncTearDown(self):
        await self.runtime.close()
        self.store.close()
        self.temp.cleanup()

    async def test_agent_reacts_without_text_and_survives_reload(self):
        self.model.replies = [call('react', {'emoji': '🌱'}), {'role': 'assistant', 'content': ''}]
        task = self.runtime.submit(self.room, 'Thanks, the plant name is perfect')
        await self.runtime.run(task)
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?', (task,))['status'], 'done')
        self.store.close(); self.store = Store(self.path); self.runtime.store = self.store
        row = self.store.timeline(self.room)['messages'][0]
        self.assertEqual(row['reactions'][0]['actor'], 'agent')
        self.assertEqual(row['reactions'][0]['emoji'], '🌱')
        self.store.react(self.room, row['id'], 'user', '🌱')
        self.store.react(self.room, row['id'], 'user', None)
        self.assertEqual(len(self.store.rows('SELECT * FROM reactions')), 1)
        other = self.store.room('Other', self.temp.name)
        with self.assertRaises(ValueError): self.store.react(other, row['id'], 'agent', '❤️')
        with self.assertRaises(ValueError): self.store.react(self.room, row['id'], 'agent', '<script>')
        self.assertIn('Recent message reactions', self.model.seen[-1][0]['content'])

    async def test_reaction_only_does_not_make_another_model_request(self):
        self.model.replies = [call('react', {'emoji': '👍', 'acknowledge_only': True})]
        task = self.runtime.submit(self.room, 'Thanks')
        await self.runtime.run(task)
        self.assertEqual(len(self.model.seen), 1)
        self.assertEqual(self.store.one('SELECT status FROM tasks')['status'], 'done')
        self.assertEqual(self.store.one('SELECT emoji FROM reactions')['emoji'], '👍')

    async def test_generated_file_snapshot_does_not_change_with_workspace(self):
        task = self.store.task(self.room, 'Make a file', 'test')
        room = self.store.one('SELECT * FROM rooms WHERE id=?', (self.room,))
        result = await self.runtime.tools.execute('write_file', {'path':'tips.txt', 'content':'One. Two. Three.'}, {'id':task}, room)
        (Path(self.temp.name) / 'tips.txt').write_text('Changed later')
        saved = self.store.one('SELECT * FROM outputs')
        self.assertEqual(Path(saved['path']).read_text(), 'One. Two. Three.')
        self.assertEqual(result['output']['id'], saved['id'])
        self.assertEqual(saved['room'], self.room)

    async def test_reminder_confirms_without_a_second_model_call(self):
        self.model.replies = [call('remind', {'message':'Rest your eyes!', 'delay_seconds':.2})]
        ident = self.runtime.submit(self.room, 'Remind me to rest my eyes')
        await self.runtime.run(ident)
        self.assertEqual(self.store.rows("SELECT * FROM actions WHERE status='pending'"), [])
        self.assertEqual(len(self.model.seen), 1)
        self.assertEqual(self.store.history(self.room)[-1]['content'], 'Reminder set.')
        self.assertEqual(self.store.one('SELECT kind FROM schedules')['kind'], 'reminder')

    async def test_reminder_can_continue_with_other_work(self):
        self.model.replies = [call('remind', {'message':'Stretch', 'delay_seconds':30, 'continue_task':True}), {'role':'assistant','content':'Here is the other answer.'}]
        ident = self.runtime.submit(self.room, 'Remind me and answer another question')
        await self.runtime.run(ident)
        self.assertEqual(self.store.rows("SELECT * FROM actions WHERE status='pending'"), [])
        self.assertEqual(len(self.model.seen), 2)
        self.assertEqual(self.store.history(self.room)[-1]['content'], 'Here is the other answer.')

    async def test_invalid_schedule_schema_cannot_create_or_approve_job(self):
        task = self.store.task(self.room, 'Remind me', 'test')
        t = self.store.one('SELECT * FROM tasks WHERE id=?', (task,))
        room = self.store.one('SELECT * FROM rooms WHERE id=?', (self.room,))
        result = await self.runtime.call(t, room, call('schedule', {'task':'Blink','delay_seconds':10})['tool_calls'][0])
        self.assertIn('kind', result['error'])
        self.assertEqual(self.store.rows('SELECT * FROM actions'), [])
        self.assertEqual(self.store.rows('SELECT * FROM schedules'), [])
        result = await self.runtime.call(t, room, call('react', {'emoji':'👍','acknowledge_only':'true'})['tool_calls'][0])
        self.assertIn('Invalid type', result['error'])

    async def test_schedule_delay_validation_and_room_isolation(self):
        before = time.time()
        job = self.runtime.schedule(self.room, 'Stretch', delay_seconds=120)
        self.assertGreaterEqual(job['due'], before+120)
        for due in [math.nan, math.inf, None, time.time()-1]:
            with self.assertRaises(ValueError): self.runtime.schedule(self.room, 'Test', due)
        for delay in [-1, 0, math.nan]:
            with self.assertRaises(ValueError): self.runtime.schedule(self.room, 'Test', delay_seconds=delay)
        with self.assertRaises(ValueError): self.runtime.schedule(self.room, 'Test', time.time()+30, interval=1)
        with self.assertRaises(ValueError): self.runtime.update_schedule('other', job['id'], 'pause')
        self.runtime.update_schedule(self.room, job['id'], 'pause')
        self.assertEqual(self.store.one('SELECT enabled FROM schedules')['enabled'], 0)
        self.runtime.update_schedule(self.room, job['id'], 'resume')
        self.assertEqual(self.store.one('SELECT enabled FROM schedules')['enabled'], 1)

    async def test_one_shot_dispatch_restart_no_duplicates(self):
        job = self.runtime.schedule(self.room, 'Say time to stretch', time.time()+1)
        self.store.run('UPDATE schedules SET due=?', (time.time()-1,))
        row = self.store.one('SELECT * FROM schedules')
        ident = self.runtime.dispatch_schedule(row, time.time())
        self.assertIsNone(self.runtime.dispatch_schedule(row, time.time()))
        self.store.close(); self.store = Store(self.path); self.runtime.store = self.store
        self.assertIsNone(self.runtime.dispatch_schedule(row, time.time()))
        self.assertEqual(len(self.store.rows('SELECT * FROM schedule_runs')), 1)
        self.model.replies = [{'role':'assistant','content':'Time to stretch!'}]
        await self.runtime.run(ident)
        self.assertIn('This is the scheduled execution now', self.model.seen[0][0]['content'])
        self.assertEqual(self.store.one('SELECT status FROM tasks')['status'], 'done')

    async def test_reminder_delivers_while_agent_waits_without_model_call(self):
        busy = self.store.task(self.room, 'A pending file approval', 'test')
        self.store.set_status(busy, 'waiting')
        job = self.runtime.schedule(self.room, 'Time to stretch!', delay_seconds=1, kind='reminder')
        self.store.run('UPDATE schedules SET due=? WHERE id=?', (time.time()-1, job['id']))
        row = self.store.one('SELECT * FROM schedules WHERE id=?', (job['id'],))
        ident = self.runtime.dispatch_schedule(row, time.time())
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?', (ident,))['status'], 'done')
        self.assertEqual(self.store.history(self.room)[-1]['content'], 'Time to stretch!')
        self.assertEqual(self.model.seen, [])
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?', (busy,))['status'], 'waiting')
        self.assertIsNone(self.runtime.dispatch_schedule(row, time.time()))
        manual = self.runtime.update_schedule(self.room, job['id'], 'run')['task_id']
        self.assertNotEqual(manual, ident)
        self.assertEqual(len(self.store.rows('SELECT * FROM schedule_runs')), 2)
        self.assertEqual(self.store.one('SELECT enabled FROM schedules')['enabled'], 0)

    async def test_repeat_coalesces_overdue_ticks_and_keeps_cadence(self):
        due = time.time()-125
        job = self.runtime.schedule(self.room, 'Test', time.time()+1, interval=60)
        self.store.run('UPDATE schedules SET due=?', (due,))
        row = self.store.one('SELECT * FROM schedules')
        self.runtime.dispatch_schedule(row, due+125)
        self.assertEqual(self.store.one('SELECT due FROM schedules')['due'], due+180)
        self.assertEqual(len(self.store.rows('SELECT * FROM tasks')), 1)
        self.assertIsNone(self.runtime.dispatch_schedule(row, due+125))

    async def test_schedule_requires_approval_then_fires(self):
        self.model.replies = [call('schedule', {'task':'Say time to stretch','delay_seconds':.3,'kind':'task'}), {'role':'assistant','content':'Set.'}, {'role':'assistant','content':'Time to stretch!'}]
        self.runtime.start()
        ident = self.runtime.submit(self.room, 'Remind me to stretch')
        for _ in range(100):
            action = self.store.one('SELECT * FROM actions WHERE task=?', (ident,))
            if action: break
            await asyncio.sleep(.02)
        self.assertEqual(action['status'], 'pending')
        self.assertEqual(self.store.rows('SELECT * FROM schedules'), [])
        self.store.approve(action['id'], True, action['fingerprint'])
        for _ in range(150):
            if len(self.store.rows("SELECT * FROM tasks WHERE status='done'")) == 2: break
            await asyncio.sleep(.02)
        self.assertEqual(len(self.store.rows("SELECT * FROM tasks WHERE status='done'")), 2)
        self.assertEqual(len(self.store.rows('SELECT * FROM schedule_runs')), 1)
        await self.runtime.close()
        self.assertEqual(self.store.one('SELECT enabled FROM schedules')['enabled'], 0)

    async def test_api_auth_reaction_actor_and_schedule_history(self):
        client = TestClient(TestServer(create_app(self.config, model=ScriptModel([]))))
        await client.start_server()
        try:
            h = {'Authorization': 'Bearer '+self.config.data['local_token']}
            appstore = client.server.app['store']; runtime = client.server.app['runtime']
            room = appstore.room('API', self.temp.name)
            appstore.message(room, None, {'role':'assistant','content':'Hello'})
            mid = appstore.one('SELECT id FROM messages')['id']
            url = f'/api/rooms/{room}/messages/{mid}/reaction'
            self.assertEqual((await client.post(url,json={'emoji':'👍'})).status,401)
            response=await client.post(url,headers=h,json={'emoji':'👍','actor':'agent'})
            self.assertEqual(response.status,200)
            self.assertEqual(appstore.one('SELECT actor FROM reactions')['actor'],'user')
            job=runtime.schedule(room,'Stretch',time.time()+300)
            response=await client.post(f"/api/schedules/{job['id']}/pause",headers=h,json={'room':room})
            self.assertEqual(response.status,200)
            state=await(await client.get('/api/state',headers=h)).json()
            self.assertEqual(state['schedules'][0]['enabled'],0)
            self.assertIn('schedule_runs',state)
            task=appstore.task(room,'File','test')
            record=appstore.one('SELECT * FROM rooms WHERE id=?',(room,))
            output=await runtime.tools.execute('write_file',{'path':'test.html','content':'<script>alert(1)</script>'},{'id':task},record)
            path=output['output']['url']
            self.assertEqual((await client.get(path)).status,401)
            response=await client.get(path,headers=h)
            self.assertEqual(response.headers['Content-Type'],'application/octet-stream')
            self.assertTrue(response.headers['Content-Disposition'].startswith('attachment;'))
            response=await client.get(path+'?preview=1',headers=h)
            self.assertEqual((await response.json())['content'],'<script>alert(1)</script>')

        finally: await client.close()
