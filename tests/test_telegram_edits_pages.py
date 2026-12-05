import asyncio
import time
import unittest
from unittest.mock import AsyncMock
import test_runtime as fixtures
from companion.telegram import Telegram, utf16_length
from companion.telegram_media import hydrate_task_media
from companion.telegram_pages import pages


class EditsPagesTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown
    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.runtime.pump_task.cancel();await asyncio.gather(self.runtime.pump_task,return_exceptions=True)
        self.tg=Telegram(self.runtime);self.tg.api=AsyncMock(return_value={'message_id':44})
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)',('telegram:7','7',self.room,time.time()))
    def update(self,text,edit=False,ident=1):
        return {'update_id':ident,'edited_message' if edit else 'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'message_id':90,'text':text,'edit_date':ident}}

    async def test_edit_pending_burst_changes_original_without_new_task(self):
        self.tg.intake.offer(self.update('Original'),now=1)
        await self.tg.handle(self.update('Corrected',True,2))
        self.tg.intake.flush(now=3)
        self.assertEqual(self.store.one('SELECT prompt FROM tasks')['prompt'],'Corrected')
        self.tg.api.assert_not_awaited()

    async def test_queued_edit_is_projected_without_rewriting_history(self):
        await self.tg.handle(self.update('Original'))
        await self.tg.handle(self.update('Corrected',True,2))
        task=self.store.one('SELECT * FROM tasks')
        self.assertEqual(task['prompt'],'Original')
        self.assertIn('Corrected',hydrate_task_media(self.store,self.config,[{'role':'user','content':'Original'}],task['id'])[0]['content'][0]['text'])
        self.assertEqual(len(self.store.rows('SELECT * FROM tasks')),1)

    async def test_running_edit_steers_once_and_does_not_replay_commands(self):
        await self.tg.handle(self.update('Original'));task=self.store.one('SELECT id FROM tasks')['id']
        self.store.set_status(task,'running')
        update=self.update('Corrected',True,2)
        await self.tg.handle(update);await self.tg.handle(update)
        self.assertEqual(len(self.store.rows('SELECT * FROM steering')),1)
        await self.tg.handle(self.update('/stop',True,3))
        self.assertEqual(self.store.one('SELECT status FROM tasks')['status'],'running')

    async def test_edit_other_owner_rejected_and_completed_task_not_replayed(self):
        await self.tg.handle(self.update('Original'));task=self.store.one('SELECT id FROM tasks')['id']
        update=self.update('Malicious',True,2);update['edited_message']['from']['id']=8
        await self.tg.handle(update);self.assertFalse(self.tg.kv('queued-edit:'+task))
        self.store.set_status(task,'done');await self.tg.handle(self.update('Correction',True,3))
        self.assertEqual(len(self.store.rows('SELECT * FROM tasks')),1)
        self.assertIn('new message',self.tg.api.call_args.args[1]['text'])

    async def test_edit_cannot_target_another_bot_route(self):
        await self.tg.handle(self.update('Original'))
        task=self.store.one('SELECT id FROM tasks')['id']
        self.store.set_status(task,'running')
        self.config.data['telegram_token']='another-fixture-bot'
        await self.tg.handle(self.update('Changed on a different bot',True,2))
        self.assertEqual(self.store.rows('SELECT * FROM steering'),[])
        self.assertIn('new message',self.tg.api.call_args.args[1]['text'])

    async def test_long_reply_pages_edit_same_message_and_enforce_chat_owner(self):
        task=self.store.task(self.room,'Test','test')
        event={'seq':50,'kind':'assistant.final','room':self.room,'task':task}
        await self.tg.deliver('7',event,{'text':'First sentence. '*800})
        payload=self.tg.api.call_args.args[1]
        self.assertLessEqual(utf16_length(payload['text']),4096)
        command=payload['reply_markup']['inline_keyboard'][0][-1]['callback_data']
        callback={'update_id':2,'callback_query':{'id':'callback','from':{'id':7},'data':command,'message':{'message_id':44,'chat':{'id':7,'type':'private'}}}}
        await self.tg.handle(callback)
        self.assertEqual(self.tg.api.call_args.args[0],'editMessageText')
        self.assertEqual(self.tg.api.call_args.args[1]['message_id'],44)
        before=self.tg.api.await_count
        callback['callback_query']['from']['id']=8
        await self.tg.handle(callback);self.assertEqual(self.tg.api.await_count,before)

    def test_unicode_pagination_preserves_text_within_platform_limit(self):
        text='🌞word '*3000
        chunks=pages(text)
        self.assertTrue(all(utf16_length(c)<=3400 for c in chunks))
        self.assertEqual(''.join(chunks).replace(' ',''),text.replace(' ',''))
