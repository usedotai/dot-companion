import asyncio
import unittest
from unittest.mock import AsyncMock
import test_runtime as fixtures
from companion.telegram import Telegram
from companion.telegram_approvals import summary, timing


class SummaryTests(unittest.TestCase):
    def test_patch_and_undo_show_path_and_exact_changes(self):
        text=summary('patch_file',{'path':'src/title.txt','old':'Previous title','new':'New title'})
        self.assertIn('src/title.txt',text)
        self.assertIn('Replace:\nPrevious title',text)
        self.assertIn('With:\nNew title',text)
        self.assertNotIn('{',text)
        self.assertIn('src/title.txt',summary('undo_file',{'path':'src/title.txt'}))

    def test_process_discloses_command_input_and_bounded_lifetime(self):
        self.assertIn('Maximum runtime: 300 seconds',summary('process',{'action':'start','command':'npm run dev'}))
        self.assertIn('npm run dev',summary('process',{'action':'start','command':'npm run dev','lifetime_seconds':60}))
        self.assertIn('60 seconds',summary('process',{'action':'start','command':'npm run dev','lifetime_seconds':60}))
        self.assertIn('hello\nworld',summary('process',{'action':'write','id':'abc','text':'hello\nworld'}))
        self.assertEqual(summary('process',{'action':'stop','id':'abc'}),'Stop process abc?')

    def test_skill_replacement_keeps_instructions_visible(self):
        text=summary('skill_save',{'name':'Shipping','description':'Release a package','content':'Run checks then build','expected_digest':'abc'})
        self.assertTrue(text.startswith('Replace Shipping?'))
        self.assertIn('Run checks then build',text)

    def test_calendar_summary_retains_timezone_and_catchup_policy(self):
        args={'task':'Check progress','recurrence':{'frequency':'weekly','weekdays':[0,4],'time':'09:00','timezone':'Europe/Warsaw'},'catch_up':'skip','grace_seconds':600}
        text=summary('schedule',args)
        for part in ('Check progress','Weekly Mon, Fri','09:00','Europe/Warsaw','600 seconds late'):
            self.assertIn(part,text)
        self.assertIn('Remove calendar recurrence',timing({'clear_recurrence':True}))

    def test_browser_handoff_and_targets_have_readable_details(self):
        self.assertEqual(summary('browser',{'action':'handoff'}),'Hand browser control to you?')
        text=summary('browser',{'action':'fill','ref':'e1','text':'hello'})
        self.assertIn('Ref: e1',text)
        self.assertIn('Text: hello',text)


class DeliveryApprovalTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown=fixtures.RuntimeTests.asyncTearDown
    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.runtime.pump_task.cancel()
        await asyncio.gather(self.runtime.pump_task,return_exceptions=True)
        self.tg=Telegram(self.runtime)
        self.tg.api=AsyncMock(return_value={'message_id':44})

    async def approval(self,name,args):
        task=self.store.task(self.room,'Test','test')
        action=self.store.action(task,'call',name,args,True)
        await self.tg.deliver('7',{'kind':'approval','room':self.room,'task':task},{**action,'name':name,'args':args})
        return self.tg.api.call_args.args[1]

    async def test_short_patch_has_explicit_action_buttons(self):
        sent=await self.approval('patch_file',{'path':'file.txt','old':'before','new':'after'})
        self.assertIn('Replace:',sent['text'])
        buttons=sent['reply_markup']['inline_keyboard'][0]
        self.assertEqual([x['text'] for x in buttons],['Allow once','Decline'])

    async def test_large_patch_has_no_incomplete_approval(self):
        sent=await self.approval('patch_file',{'path':'file.txt','old':'x'*3500,'new':'after'})
        self.assertIn('Review this action in Companion',sent['text'])
        self.assertNotIn('reply_markup',sent)
