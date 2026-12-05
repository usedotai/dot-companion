import asyncio
import json
import time
from unittest.mock import AsyncMock
import unittest
import test_runtime as fixtures
from test_runtime import call
from companion.telegram import Telegram
from companion.bridge import Bridge

class ChannelTests(unittest.IsolatedAsyncioTestCase):
 wait = fixtures.RuntimeTests.wait
 asyncTearDown = fixtures.RuntimeTests.asyncTearDown
 async def asyncSetUp(self):
  await fixtures.RuntimeTests.asyncSetUp(self);self.tg=Telegram(self.runtime);self.tg.api=AsyncMock(return_value={});self.tg.document=AsyncMock();self.counter=0
  await self.message(self.tg.pairing()['command'])
 def roomid(self):return self.store.one('SELECT room FROM channels')['room']
 async def message(self,text):
  self.counter+=1
  await self.tg.handle({'update_id':self.counter,'message':{'chat':{'id':7,'type':'private'},'from':{'id':7},'text':text}})
 async def test_commands_models_projects_context(self):
  for command in ['/menu','/projects','/models','/tasks','/memory','/compact','/help']:await self.message(command)
  await self.message('/model test-model');self.assertEqual(self.tg.kv('model:7'),'test-model')
  original=self.roomid();await self.message('/project Launch');self.assertNotEqual(self.roomid(),original)
  await self.message('/use '+original);self.assertEqual(self.roomid(),original)
  other=self.store.room('Unpaired',self.workspace)
  with self.assertRaises(ValueError):await self.message('/use '+other)
  self.model.replies=[{'role':'assistant','content':'Response from the agent.'}]
  await self.message('Plan a launch');t=self.store.one('SELECT * FROM tasks ORDER BY created DESC LIMIT 1');await self.wait(t['id'],{'done'})
  await self.tg.outbox();self.assertTrue(any(x.args[1].get('text')=='Response from the agent.' for x in self.tg.api.call_args_list))
  before=self.tg.api.call_count;await self.tg.outbox();self.assertEqual(before,self.tg.api.call_count)
 async def test_code_delivered_as_document(self):
  self.store.event(self.roomid(),None,'assistant.final',{'text':'```python\n'+'print(42)\n'*200+'```'})
  await self.tg.outbox();self.tg.document.assert_awaited_once()
 async def test_question_and_approval_remove_message(self):
  self.model.replies=[call('ask_user',{'question':'Format?','options':['Checklist','Timeline']}),{'role':'assistant','content':'Checklist'}]
  await self.message('Ask me');t=self.store.one('SELECT * FROM tasks');await self.wait(t['id'],{'waiting'})
  await self.tg.outbox();await self.message('/answer Checklist');await self.wait(t['id'],{'done'})
  self.model.replies=[call('write_file',{'path':'hello','content':'test'},'c2'),{'role':'assistant','content':'Saved'}]
  await self.message('Write');t=self.store.one('SELECT * FROM tasks ORDER BY created DESC LIMIT 1');await self.wait(t['id'],{'waiting'});await self.tg.outbox()
  sent=next(x.args[1] for x in reversed(self.tg.api.call_args_list) if x.args[0]=='sendMessage' and 'reply_markup' in x.args[1] and x.args[1]['reply_markup']['inline_keyboard'][0][0]['text']=='Allow once')
  callback=sent['reply_markup']['inline_keyboard'][0][0]['callback_data']
  await self.tg.handle({'update_id':90,'callback_query':{'id':'callback','from':{'id':7},'data':callback,'message':{'message_id':99,'chat':{'id':7,'type':'private'}}}})
  await self.wait(t['id'],{'done'});self.assertTrue(any(x.args[0]=='deleteMessage' for x in self.tg.api.call_args_list))
 async def test_child_task_returns_and_links(self):
  self.model.replies=[call('delegate',{'task':'Give one title'}),{'role':'assistant','content':'Launch day'}, {'role':'assistant','content':'The child suggested Launch day.'}]
  t=self.runtime.submit(self.room,'Delegate a title');await self.wait(t,{'done','failed'})
  child=self.store.one('SELECT * FROM tasks WHERE parent=?',(t,));self.assertEqual(child['status'],'done');self.assertNotEqual(child['room'],self.room)
  self.assertIn('Launch day',self.store.history(self.room)[-1]['content'])
 async def test_scheduled_once_and_restart_storage(self):
  self.model.replies=[{'role':'assistant','content':'Reminder'}]
  self.runtime.schedule(self.room,'Remind me',time.time()+.15)
  for _ in range(100):
   t=self.store.one('SELECT * FROM tasks')
   if t and t['status']=='done':break
   await asyncio.sleep(.02)
  self.assertEqual(len(self.store.rows('SELECT * FROM tasks')),1);self.assertEqual(self.store.one('SELECT enabled FROM schedules')['enabled'],0)
 async def test_bridge_protocol(self):
  b=Bridge(self.config.home,8734);b.api=AsyncMock(return_value={'id':'fixture'})
  r=await b.request({'id':1,'method':'initialize'});self.assertIn('tools',r['result']['capabilities'])
  r=await b.request({'id':2,'method':'tools/list'});self.assertEqual(len(r['result']['tools']),5)
  r=await b.request({'id':3,'method':'tools/call','params':{'name':'companion_task','arguments':{'room':self.room,'prompt':'test'}}});self.assertNotIn('isError',r['result'])
  r=await b.request({'id':4,'method':'tools/call','params':{'name':'companion_cancel','arguments':{'task':'../../settings'}}});self.assertTrue(r['result']['isError'])
