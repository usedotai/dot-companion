import asyncio
import json
import time
import unittest
from unittest.mock import AsyncMock
import test_runtime as fixtures
from companion.telegram import Telegram, DeliveryRejected


class ReactionTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown

    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.runtime.pump_task.cancel(); await asyncio.gather(self.runtime.pump_task,return_exceptions=True)
        self.tg = Telegram(self.runtime); self.tg.api = AsyncMock(return_value={'message_id':88})
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)',('telegram:7','7',self.room,time.time()))

    async def input(self):
        await self.tg.handle({'update_id':12,'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'message_id':90,'text':'Thanks!'}})
        task = self.store.one('SELECT * FROM tasks')
        self.store.message(self.room,task['id'],{'role':'user','content':'Thanks!'})
        return task, self.store.one('SELECT id FROM messages')['id']

    async def test_native_reaction_only_answer_delivered_once(self):
        task, message = await self.input()
        self.store.react(self.room,message,'agent','❤️')
        self.store.event(self.room,task['id'],'assistant.final',{'text':''})
        await self.tg.outbox(); await self.tg.outbox()
        calls=[c for c in self.tg.api.call_args_list if c.args[0]=='setMessageReaction']
        self.assertEqual(len(calls),1);self.assertEqual(calls[0].args[1]['message_id'],90)
        self.assertFalse([c for c in self.tg.api.call_args_list if c.args[0]=='sendMessage'])

    async def test_unsupported_emoji_falls_back_to_one_message(self):
        task,message=await self.input();self.store.react(self.room,message,'agent','🌱')
        await self.tg.outbox()
        self.assertEqual(self.tg.api.call_args.args[0],'sendMessage')
        self.assertEqual(self.tg.api.call_args.args[1]['text'],'🌱')

    async def test_uncertain_reaction_is_not_replayed_or_fallback_sent(self):
        task,message=await self.input();self.store.react(self.room,message,'agent','👍')
        self.tg.api.side_effect=asyncio.TimeoutError()
        await self.tg.outbox();await self.tg.outbox()
        self.assertEqual(self.tg.api.await_count,1)
        self.assertEqual(self.store.one('SELECT status FROM deliveries')['status'],'unknown')

    async def test_definitive_rejection_uses_text_acknowledgment(self):
        task,message=await self.input();self.store.react(self.room,message,'agent','👍')
        self.tg.api.side_effect=[DeliveryRejected('not supported'),{'message_id':91}]
        await self.tg.outbox()
        self.assertEqual([x.args[0] for x in self.tg.api.call_args_list],['setMessageReaction','sendMessage'])

    async def test_incoming_reactions_authorized_and_removed_without_inference(self):
        task,_=await self.input();self.store.message(self.room,task['id'],{'role':'assistant','content':'Welcome'})
        local=self.store.one('SELECT max(id) AS id FROM messages')['id']
        event=self.store.event(self.room,task['id'],'assistant.final',{'text':'Welcome'})
        self.store.run("INSERT INTO deliveries VALUES(?,?,'sent',?,NULL,?)",('7',event,61,time.time()))
        def update(ident,user,values):
            return {'update_id':ident,'message_reaction':{'chat':{'id':7,'type':'private'},'user':{'id':user},'message_id':61,'new_reaction':values}}
        reaction=[{'type':'emoji','emoji':'👍'}]
        await self.tg.handle(update(14,8,reaction));self.assertFalse(self.store.rows('SELECT * FROM reactions'))
        await self.tg.handle(update(15,7,reaction));await self.tg.handle(update(15,7,reaction))
        self.assertEqual(self.store.one('SELECT message FROM reactions')['message'],local)
        await self.tg.handle(update(16,7,[]));self.assertFalse(self.store.rows('SELECT * FROM reactions'))
        self.assertEqual(self.model.seen,[]);self.tg.api.assert_not_called()

    async def test_steering_cannot_bind_local_task_to_wrong_remote_message(self):
        task=self.store.task(self.room,'Local request','test');self.store.set_status(task,'running')
        await self.tg.handle({'update_id':12,'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'message_id':90,'text':'Change direction'}})
        self.assertIsNone(self.tg.kv('origin:'+task))
