import asyncio
import time
import unittest
from unittest.mock import AsyncMock, patch
import test_runtime as fixtures
from companion.telegram import Telegram, TelegramRateLimited
from companion.telegram_replies import rich_text


class TelegramUXTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown

    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.runtime.pump_task.cancel()
        await asyncio.gather(self.runtime.pump_task, return_exceptions=True)
        self.tg=Telegram(self.runtime)
        self.tg.api=AsyncMock(return_value={'message_id':44})
        self.store.run('INSERT INTO channels VALUES(?,?,?,?)',('telegram:7','7',self.room,time.time()))
        self.task=self.store.task(self.room,'Explain something','test')
        self.store.set_status(self.task,'running')
        self.clock=patch('companion.telegram_replies.time.time',return_value=time.time()+2)
        self.now=self.clock.start();self.addCleanup(self.clock.stop)

    def emit(self,kind,data):self.store.event(self.room,self.task,kind,data)
    def start(self,text='A useful answer'):
        self.emit('telegram.stream.start',{'round':'r'})
        self.emit('telegram.stream.delta',{'round':'r','text':text})
        self.advance()
    def advance(self,n=2):self.now.return_value+=n
    def calls(self,method):return [c.args[1] for c in self.tg.api.call_args_list if c.args[0]==method]
    def msg(self,text,callback=False,user=7,update=1):
        msg={'chat':{'id':7,'type':'private'},'from':{'id':user},'message_id':80,'text':text}
        return {'update_id':update,**({'callback_query':{'id':'q','from':{'id':user},'message':msg,'data':text}} if callback else {'message':msg})}

    async def test_stream_updates_one_message_then_finalizes_in_place(self):
        self.start();await self.tg.outbox()
        self.assertEqual(len(self.calls('sendMessage')),1)
        self.emit('telegram.stream.delta',{'round':'r','text':' with more detail'})
        self.advance();await self.tg.outbox()
        self.assertEqual(self.calls('editMessageText')[-1]['message_id'],44)
        self.emit('telegram.stream.end',{'round':'r','tools':False})
        self.emit('assistant.final',{'text':'**A useful answer** with more detail'})
        self.store.set_status(self.task,'done');await self.tg.outbox()
        self.assertEqual(len(self.calls('sendMessage')),1)
        final=self.calls('editMessageText')[-1]
        self.assertEqual(final['text'],'<b>A useful answer</b> with more detail')
        self.assertEqual(final['reply_markup']['inline_keyboard'],self.tg.footer())
        count=self.tg.api.call_count;await self.tg.outbox();self.assertEqual(count,self.tg.api.call_count)

    async def test_fast_tool_round_has_no_command_or_progress_message(self):
        self.start('Let me run a command')
        self.emit('telegram.stream.end',{'round':'r','tools':True})
        await self.tg.outbox()
        self.assertFalse(self.calls('sendMessage'))

    async def test_visible_tool_preamble_is_removed(self):
        self.start('Checking the answer');await self.tg.outbox()
        self.emit('telegram.stream.end',{'round':'r','tools':True})
        await self.tg.outbox()
        self.assertEqual(self.calls('deleteMessage')[-1]['message_id'],44)
        self.assertFalse(self.tg.kv(self.tg.replies.key('7',self.task)).get('message_id'))

    async def test_ambiguous_first_send_not_replayed_after_restart(self):
        async def fail(method,data):
            if method=='sendMessage':raise asyncio.TimeoutError()
            return {}
        self.tg.api.side_effect=fail;self.start();await self.tg.outbox()
        self.tg=Telegram(self.runtime);self.tg.api=AsyncMock(return_value={'message_id':45})
        self.emit('assistant.final',{'text':'Final answer'});self.store.set_status(self.task,'done')
        await self.tg.outbox();await self.tg.outbox()
        self.assertFalse(self.calls('sendMessage'))
        self.assertEqual(self.store.one("SELECT status FROM deliveries WHERE event=(SELECT seq FROM events WHERE kind='assistant.final')")['status'],'unknown')

    async def test_edit_timeout_retries_same_identity(self):
        self.start();await self.tg.outbox()
        self.tg.api.side_effect=lambda method,data: (_ for _ in ()).throw(asyncio.TimeoutError()) if method=='editMessageText' else {}
        self.emit('telegram.stream.delta',{'round':'r','text':' plus more'});self.advance();await self.tg.outbox()
        self.tg.api.side_effect=None;self.advance(5);await self.tg.outbox()
        self.assertEqual(len(self.calls('sendMessage')),1)
        self.assertTrue(all(c['message_id']==44 for c in self.calls('editMessageText')))

    async def test_rate_limit_defers_without_spamming(self):
        async def rate(method,data):
            if method=='sendMessage':raise TelegramRateLimited(8)
            return {}
        self.tg.api.side_effect=rate;self.start();await self.tg.outbox()
        self.advance();await self.tg.outbox();self.assertEqual(len(self.calls('sendMessage')),1)
        self.tg.api.side_effect=None;self.advance(9);await self.tg.outbox()
        self.assertEqual(len(self.calls('sendMessage')),2)

    async def test_cancel_stops_preview_and_waiting_stops_typing(self):
        self.start();await self.tg.outbox();self.store.set_status(self.task,'waiting')
        before=len(self.calls('sendChatAction'));self.advance(5);await self.tg.outbox()
        self.assertEqual(before,len(self.calls('sendChatAction')))
        self.store.set_status(self.task,'cancelled');await self.tg.outbox()
        self.assertEqual(len(self.calls('deleteMessage')),1)
        self.emit('telegram.stream.delta',{'round':'r','text':' stale'});self.advance();await self.tg.outbox()
        self.assertFalse(self.calls('editMessageText'))

    async def test_known_preview_survives_restart_for_final_edit(self):
        self.start();await self.tg.outbox()
        self.tg=Telegram(self.runtime);self.tg.api=AsyncMock(return_value={'message_id':44})
        self.emit('assistant.final',{'text':'Complete'});self.store.set_status(self.task,'done');await self.tg.outbox()
        self.assertFalse(self.calls('sendMessage'));self.assertEqual(self.calls('editMessageText')[-1]['message_id'],44)

    async def test_menu_navigation_edits_panel_and_model_choice_has_no_command_list(self):
        await self.tg.handle(self.msg('/menu'))
        self.assertNotIn('/model',self.calls('sendMessage')[-1]['text'])
        await self.tg.handle(self.msg('cmd:/models',True))
        panel=self.calls('editMessageText')[-1]
        self.assertEqual(panel['message_id'],80);self.assertEqual(panel['text'],'Choose a model')
        choice=panel['reply_markup']['inline_keyboard'][0][0]['callback_data']
        await self.tg.handle(self.msg(choice,True,user=9));self.assertIsNone(self.tg.kv('model:7'))
        await self.tg.handle(self.msg(choice,True));self.assertEqual(self.tg.kv('model:7'),'test-model')
        self.assertEqual(len(self.calls('sendMessage')),1)

    async def test_project_creation_accepts_name_without_command(self):
        await self.tg.handle(self.msg('cmd:/project',True))
        await self.tg.handle(self.msg('Summer plans',update=2))
        room=self.store.one('SELECT room FROM channels')['room']
        self.assertEqual(self.store.one('SELECT title FROM rooms WHERE id=?',(room,))['title'],'Summer plans')

    async def test_plain_reply_steers_once(self):
        msg=self.msg('Make it shorter',update=3)
        await self.tg.handle(msg);await self.tg.handle(msg)
        self.assertEqual(len(self.store.rows('SELECT * FROM steering')),1)
        self.assertFalse(self.calls('sendMessage'))

    async def test_plain_reply_answers_pending_question(self):
        a=self.store.action(self.task,'ask','ask_user',{'question':'Which color?'},True)
        self.store.set_status(self.task,'waiting')
        await self.tg.handle(self.msg('Red',update=4))
        self.assertEqual(self.store.one('SELECT status FROM actions WHERE id=?',(a['id'],))['status'],'approved')
        self.assertFalse(self.calls('sendMessage'))

    async def test_short_code_is_readable_inline(self):
        await self.tg.deliver('7',{'kind':'assistant.final','task':self.task},{'text':'```python\nprint(42)\n```'})
        self.assertIn('<pre>',self.calls('sendMessage')[-1]['text'])

    def test_formatting_escapes_html_and_untrusted_urls(self):
        text=rich_text('<script>x</script> **Hello** `a<b` [safe](https://example.com?a=1&b=2) [bad](javascript:alert)')
        self.assertNotIn('<script>',text);self.assertIn('<b>Hello</b>',text)
        self.assertIn('<code>a&lt;b</code>',text);self.assertNotIn('href="javascript:',text)

    async def test_model_labels_and_voice_back_navigation(self):
        from companion.telegram import model_label
        self.assertEqual(model_label({'id':'dot-kimi-k2-6'}),'Kimi K2.6')
        self.assertEqual(model_label({'id':'custom-id','name':'My Local Model'}),'My Local Model')
        await self.tg.handle(self.msg('cmd:/voice',True))
        self.assertEqual(self.calls('editMessageText')[-1]['reply_markup']['inline_keyboard'][-1],self.tg.footer()[0])

    async def test_resolved_control_already_deleted_is_successful(self):
        class Response:
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            async def json(self): return {'ok':False,'error_code':400,'description':'Bad Request: message to delete not found'}
        class Session:
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            def post(self,*args,**kwargs): return Response()
        with patch('companion.telegram.aiohttp.ClientSession',return_value=Session()):
            self.assertTrue(await Telegram.api(self.tg,'deleteMessage',{'chat_id':7,'message_id':44}))
