import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock
from aiohttp.test_utils import TestClient,TestServer
from companion.config import Config
from companion.server import create_app
from companion.telegram import Telegram
from companion.telegram_route import ensure_route


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.config=Config(self.temp.name)
        self.app=create_app(self.config);self.client=TestClient(TestServer(self.app));await self.client.start_server()
        self.tg=self.app['telegram'];self.store=self.app['store'];self.runtime=self.app['runtime']
        self.tg.worker.cancel();self.runtime.pump_task.cancel()
        await asyncio.gather(self.tg.worker,self.runtime.pump_task,return_exceptions=True)
        self.tg.api=AsyncMock(return_value={'message_id':99})
        self.auth={'Authorization':'Bearer '+self.config.data['local_token']}
        self.room=self.store.room('Keep this project',Path(self.temp.name))
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)',('telegram:7','7',self.room,time.time()))
    async def asyncTearDown(self):await self.client.close();self.temp.cleanup()

    async def change(self,token='new-fixture-bot'):
        return await self.client.post('/api/settings',json={'telegram_token':token},headers=self.auth)

    async def test_change_revokes_transport_preserves_history_and_original_receipts(self):
        task=self.store.task(self.room,'Keep original task','fixture')
        self.store.message(self.room,task,{'role':'user','content':'Keep original message'})
        seq=self.store.event(self.room,task,'assistant.final',{'text':'Original reply'})
        event=self.store.one('SELECT MAX(seq) AS n FROM events')['n']
        self.store.run("INSERT INTO deliveries VALUES(?,?,'sent',44,NULL,?)",('7',event,time.time()))
        self.tg.put('offset',8000);self.tg.put('approval:old',{'id':'old','fingerprint':'old'})
        self.tg.put('pair',{'hash':'old','expires':time.time()+300})
        self.tg.put('media-task:'+task,[{'id':'test-preserved'}]);self.tg.put('queued-edit:'+task,'Original correction')
        response=await self.change();self.assertEqual(response.status,200)
        self.assertEqual(self.store.rows('SELECT * FROM channels'),[])
        self.assertIsNone(self.tg.kv('approval:old'));self.assertIsNone(self.tg.kv('pair'))
        self.assertEqual(self.tg.kv('offset',0),0)
        self.assertEqual(self.tg.kv('event_cursor'),event)
        self.assertEqual(self.store.rows('SELECT * FROM deliveries'),[])
        archived=self.store.rows("SELECT value FROM kv WHERE key LIKE 'telegram-retired:%:delivery:%'")
        self.assertEqual(len(archived),1)
        self.assertEqual(json.loads(archived[0]['value'])['message_id'],44)
        self.assertEqual(self.store.one('SELECT prompt FROM tasks WHERE id=?',(task,))['prompt'],'Keep original task')
        self.assertEqual(self.store.history(self.room)[0]['content'],'Keep original message')
        self.assertTrue(self.tg.kv('media-task:'+task));self.assertEqual(self.tg.kv('queued-edit:'+task),'Original correction')
        await self.tg.handle({'update_id':1,'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'message_id':44,'text':'hello'}})
        self.tg.api.assert_not_awaited()

    async def test_change_blocked_during_delivery_or_incoming_processing(self):
        await self.tg.outbox_lock.acquire()
        try:self.assertEqual((await self.change()).status,400)
        finally:self.tg.outbox_lock.release()
        self.tg.handling_updates=1
        try:self.assertEqual((await self.change()).status,400)
        finally:self.tg.handling_updates=0
        self.assertEqual(self.config.data['telegram_token'],'')
        self.assertIsNotNone(self.store.one('SELECT id FROM channels'))

    async def test_restart_finishes_reset_after_config_saved_before_state_transition(self):
        self.tg.put('offset',123)
        self.config.update({'telegram_token':'replacement-fixture'})
        replacement=Telegram(self.runtime)
        self.assertEqual(replacement.kv('offset',0),0)
        self.assertEqual(self.store.rows('SELECT * FROM channels'),[])
        count=len(self.store.rows("SELECT key FROM kv WHERE key LIKE 'telegram-retired:%:metadata'"))
        self.assertFalse(ensure_route(replacement))
        self.assertEqual(len(self.store.rows("SELECT key FROM kv WHERE key LIKE 'telegram-retired:%:metadata'")),count)

    async def test_poll_discards_results_from_retired_bot(self):
        entered=asyncio.Event();finish=asyncio.Event();calls=0
        async def old_poll(method,data):
            nonlocal calls
            calls+=1
            if calls>1:await asyncio.Event().wait()
            entered.set();await finish.wait()
            return [{'update_id':999,'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'message_id':4,'text':'old message'}}]
        self.config.update({'telegram_token':'first-fixture'});ensure_route(self.tg)
        self.tg.api=old_poll
        loop=asyncio.create_task(self.tg.poll_loop())
        await entered.wait()
        self.config.update({'telegram_token':'second-fixture'});ensure_route(self.tg)
        finish.set();await asyncio.sleep(.02);loop.cancel();await asyncio.gather(loop,return_exceptions=True)
        self.assertEqual(self.tg.kv('offset',0),0)
        self.assertEqual(self.store.rows('SELECT * FROM tasks'),[])
