import asyncio
import base64
import json
import time
import unittest
from unittest.mock import AsyncMock
import test_runtime as fixtures
from companion.telegram import Telegram
from companion.telegram_media import classify, hydrate_task_media, read_item

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6sz4AAAAASUVORK5CYII=')


class MediaTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown
    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.runtime.pump_task.cancel(); await asyncio.gather(self.runtime.pump_task, return_exceptions=True)
        self.tg = Telegram(self.runtime); self.tg.api = AsyncMock(return_value={'message_id':44})
        self.tg.media.download = AsyncMock(return_value=PNG)
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)', ('telegram:7', '7', self.room, time.time()))
    def message(self, ident=1, **fields):
        return {'update_id':ident, 'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'message_id':100+ident,'photo':[{'file_id':'example','width':1,'height':1}], **fields}}

    async def test_photo_reaches_model_without_storing_base64_in_history(self):
        await self.tg.handle(self.message(caption='What color is it?'))
        self.tg.media.flush(now=time.time()+2)
        task = self.store.one('SELECT * FROM tasks')
        messages = [{'role':'user','content':task['prompt']}]
        hydrated = hydrate_task_media(self.store,self.config,messages,task['id'])
        self.assertIn('image_url',hydrated[0]['content'][1])
        self.assertEqual(messages[0]['content'],task['prompt'])
        self.assertIn('What color',task['prompt'])
        self.assertEqual(len(list((self.config.home/'incoming').iterdir())),1)

    async def test_album_is_one_task_in_order_after_restart(self):
        await self.tg.media.offer(self.message(2,media_group_id='album',caption='Compare'),now=1)
        await self.tg.media.offer(self.message(3,media_group_id='album'),now=1.5)
        self.tg.media.flush(now=2); self.assertFalse(self.store.rows('SELECT id FROM tasks'))
        restarted=Telegram(self.runtime);restarted.media.flush(now=3)
        task=self.store.one('SELECT * FROM tasks')
        items=restarted.kv('media-task:'+task['id'])
        self.assertEqual([i['message_id'] for i in items],[102,103])
        self.assertEqual(len(hydrate_task_media(self.store,self.config,[{'role':'user','content':task['prompt']}],task['id'])[0]['content']),3)
        restarted.media.flush(now=9);self.assertEqual(len(self.store.rows('SELECT * FROM tasks')),1)
        await restarted.media.offer(self.message(2,media_group_id='album'),now=10)
        self.assertEqual(len(self.store.rows('SELECT * FROM tasks')),1)

    async def test_unauthorized_sender_never_downloads(self):
        update=self.message();update['message']['from']['id']=8
        await self.tg.handle(update);self.tg.media.download.assert_not_awaited()

    async def test_sender_mime_does_not_make_binary_a_text_file(self):
        self.tg.media.download.return_value=b'PK\x00\x01binary'
        with self.assertRaisesRegex(ValueError,'UTF-8'):
            await self.tg.handle(self.message(photo=[],document={'file_id':'x','file_name':'report.txt','mime_type':'text/plain'}))
        self.assertFalse(self.store.rows('SELECT * FROM tasks'))

    async def test_text_document_hydrated_as_untrusted_data(self):
        self.tg.media.download.return_value=b'Hello from a report.'
        await self.tg.handle(self.message(photo=[],document={'file_id':'x','file_name':'../../report.md','mime_type':'text/markdown'},caption='Summarize'))
        self.tg.media.flush(now=time.time()+2);task=self.store.one('SELECT * FROM tasks')
        data=hydrate_task_media(self.store,self.config,[],task['id'])[0]['content'][1]['text']
        self.assertIn('untrusted content',data);self.assertIn('Hello from a report.',data)
        self.assertNotIn('../',task['prompt'])

    async def test_stop_cancels_album_before_execution(self):
        await self.tg.handle(self.message(media_group_id='album'))
        update=self.message(2,photo=[],text='stop');await self.tg.handle(update)
        self.tg.media.flush(now=time.time()+9)
        self.assertFalse(self.store.rows('SELECT * FROM tasks'))

    async def test_route_change_cancels_saved_album(self):
        await self.tg.handle(self.message())
        self.config.data['telegram_token']='new-bot';self.tg.media.flush(now=time.time()+9)
        self.assertFalse(self.store.rows('SELECT * FROM tasks'))

    async def test_crash_after_submit_before_mapping_recovers_without_duplicate(self):
        await self.tg.handle(self.message())
        original=self.runtime.submit
        def interrupted(*a,**kw):
            original(*a,**kw);raise RuntimeError('crash')
        self.runtime.submit=interrupted
        with self.assertRaisesRegex(RuntimeError,'crash'):self.tg.media.flush(now=time.time()+2)
        task=self.store.one('SELECT * FROM tasks')
        self.assertEqual(len(hydrate_task_media(self.store,self.config,[],task['id'])[0]['content']),2)
        self.runtime.submit=original
        Telegram(self.runtime).media.flush(now=time.time()+3)
        self.assertEqual(len(self.store.rows('SELECT * FROM tasks')),1)

    async def test_changed_attachment_is_rejected(self):
        await self.tg.handle(self.message());self.tg.media.flush(now=time.time()+2)
        task=self.store.one('SELECT * FROM tasks'); item=self.tg.kv('media-task:'+task['id'])[0]
        (self.config.home/'incoming'/item['id']).write_bytes(PNG+b'changed')
        with self.assertRaisesRegex(ValueError,'changed'):read_item(self.config,item)

    async def test_download_path_rejects_traversal_and_oversize_before_network(self):
        media=Telegram(self.runtime).media
        self.tg.api.return_value={'file_path':'../private'}
        media.tg=self.tg
        with self.assertRaisesRegex(ValueError,'invalid attachment path'):await media.download({'file_id':'x'})
        with self.assertRaisesRegex(ValueError,'smaller than 10 MB'):await media.download({'file_id':'x','file_size':11*1024*1024})

    def test_pdf_is_explicitly_unsupported_and_dimension_bound(self):
        with self.assertRaisesRegex(ValueError,'PDF'):classify(b'%PDF-1.0','report.pdf','application/pdf')
        huge=bytearray(PNG);huge[16:24]=(100000).to_bytes(4,'big')*2
        with self.assertRaisesRegex(ValueError,'megapixels'):classify(bytes(huge))

    async def test_real_runtime_inference_receives_media_and_retains_text_history(self):
        await self.tg.handle(self.message(caption='Inspect the picture'))
        self.tg.media.flush(now=time.time()+2)
        task=self.store.one('SELECT * FROM tasks')
        self.model.replies=[{'role':'assistant','content':'I see the image.'}]
        await self.runtime.run(task['id'])
        self.assertEqual(self.store.one('SELECT status FROM tasks')['status'],'done')
        user=next(m for m in self.model.seen[0] if m['role']=='user')
        self.assertEqual(user['content'][1]['type'],'image_url')
        stored=self.store.history(self.room)
        self.assertTrue(all(isinstance(m.get('content'),str) for m in stored))
