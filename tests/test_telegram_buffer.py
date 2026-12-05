import asyncio
import time
import unittest
from unittest.mock import AsyncMock
import test_runtime as fixtures
from companion.telegram import Telegram


class BufferTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown=fixtures.RuntimeTests.asyncTearDown
    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.runtime.pump_task.cancel();await asyncio.gather(self.runtime.pump_task,return_exceptions=True)
        self.tg=Telegram(self.runtime);self.tg.api=AsyncMock(return_value={'message_id':44})
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)',('telegram:7','7',self.room,time.time()))
    def update(self,ident,text):
        return {'update_id':ident,'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'message_id':ident+100,'text':text}}
    async def test_short_burst_is_one_durable_turn_after_restart(self):
        self.assertTrue(self.tg.intake.offer(self.update(1,'Build a timer'),now=1))
        self.assertTrue(self.tg.intake.offer(self.update(2,'make it purple'),now=1.2))
        self.tg.intake.flush(now=1.5);self.assertFalse(self.store.rows('SELECT id FROM tasks'))
        restarted=Telegram(self.runtime);restarted.intake.flush(now=2)
        task=self.store.one('SELECT * FROM tasks');self.assertEqual(task['prompt'],'Build a timer\n\nmake it purple')
        restarted.intake.flush(now=3);self.assertEqual(len(self.store.rows('SELECT id FROM tasks')),1)
        self.assertTrue(restarted.intake.offer(self.update(2,'make it purple'),now=4))
        self.assertFalse(restarted.intake.pending())
    async def test_crash_after_submit_before_receipt_does_not_duplicate(self):
        self.tg.intake.offer(self.update(1,'Hello'),now=1)
        original=self.runtime.submit
        def interrupted(*a,**kw):
            original(*a,**kw);raise RuntimeError('simulated crash')
        self.runtime.submit=interrupted
        with self.assertRaises(RuntimeError): self.tg.intake.flush(now=2)
        self.runtime.submit=original
        Telegram(self.runtime).intake.flush(now=3)
        self.assertEqual(len(self.store.rows('SELECT id FROM tasks')),1)
    async def test_stop_cancels_buffer_before_task_start(self):
        self.tg.intake.offer(self.update(1,'Do this later'),now=1)
        await self.tg.handle(self.update(2,'stop'))
        self.tg.intake.flush(now=3)
        self.assertFalse(self.store.rows('SELECT id FROM tasks'))
    async def test_new_owner_or_token_cannot_inherit_buffer(self):
        self.tg.intake.offer(self.update(1,'Private task'),now=1)
        self.config.data['telegram_token']='another-bot'
        self.tg.intake.flush(now=3)
        self.assertFalse(self.store.rows('SELECT id FROM tasks'))
    async def test_pending_question_and_active_task_bypass_collection(self):
        task=self.store.task(self.room,'question','test');self.store.set_status(task,'waiting')
        self.assertFalse(self.tg.intake.offer(self.update(1,'Blue'),now=1))
    async def test_route_switch_never_sends_buffer_to_new_project(self):
        self.tg.intake.offer(self.update(1,'Old project task'),now=1)
        other=self.store.room('Other',self.workspace)
        self.tg.put('owned:7',[self.room]);self.store.run('UPDATE channels SET room=?',(other,))
        self.tg.intake.flush(now=2)
        self.assertEqual(self.store.one('SELECT room FROM tasks')['room'],self.room)
    async def test_collection_bound_and_unauthorized_sender(self):
        for i in range(20):self.tg.intake.offer(self.update(i,'Hi'),now=1)
        with self.assertRaisesRegex(ValueError,'pending messages'):self.tg.intake.offer(self.update(30,'overflow'),now=1)
        bad=self.update(31,'unauthorized');bad['message']['from']['id']=8
        self.assertFalse(self.tg.intake.offer(bad,now=1))

    async def test_replayed_buffered_input_is_not_steered_after_task_starts(self):
        update=self.update(1,'Hello')
        self.tg.intake.offer(update,now=1)
        task=self.store.task(self.room,'Other task','test');self.store.set_status(task,'running')
        self.assertTrue(self.tg.intake.offer(update,now=2))
        self.assertFalse(self.store.rows('SELECT * FROM steering'))
    async def test_sealed_batches_count_toward_intake_limit(self):
        for i in range(20):self.runtime.submit(self.room,str(i))
        for i in range(20):self.tg.intake.offer(self.update(i,'Next '+str(i)),now=1)
        self.tg.intake.flush(now=2)
        self.assertFalse(self.tg.intake.pending())
        with self.assertRaisesRegex(ValueError,'pending messages'):
            self.tg.intake.offer(self.update(99,'More'),now=3)

    async def test_poll_accepts_burst_and_stop_without_starting_work(self):
        self.config.data['telegram_token']='fixture-bot'
        self.tg.api=AsyncMock(side_effect=[[self.update(1,'Build a timer'),self.update(2,'make it purple'),self.update(3,'stop')],{'message_id':9}])
        with __import__('unittest.mock',fromlist=['patch']).patch('companion.telegram.asyncio.sleep',side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):await self.tg.poll_loop()
        self.assertEqual(self.tg.kv('offset'),4)
        self.tg.intake.flush(now=time.time()+5)
        self.assertFalse(self.store.rows('SELECT id FROM tasks'))
        self.assertEqual(self.tg.api.call_args_list[-1].args[1]['text'],'Stopped.')

    async def test_poll_flushes_before_model_command_and_preserves_selection(self):
        self.config.data['telegram_token']='fixture-bot'
        self.tg.put('model:7','original-model')
        self.tg.api=AsyncMock(side_effect=[[self.update(1,'Start a task'),self.update(2,'/model test-model')],{'message_id':9}])
        with __import__('unittest.mock',fromlist=['patch']).patch('companion.telegram.asyncio.sleep',side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):await self.tg.poll_loop()
        self.assertEqual(self.store.one('SELECT model FROM tasks')['model'],'original-model')
        self.assertEqual(self.tg.kv('model:7'),'test-model')

    async def test_failed_intake_remains_visible_after_poll_recovery(self):
        self.tg.intake.offer(self.update(1,'Hello'),now=1)
        self.runtime.submit=lambda *a,**kw: (_ for _ in ()).throw(ValueError('Invalid request'))
        self.tg.intake.flush(now=2)
        self.tg.last_error=None
        self.assertIn('could not start',Telegram(self.runtime).intake.error())
