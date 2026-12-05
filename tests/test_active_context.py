import json
import time
import unittest
import test_runtime as fixtures
from companion.context_budget import compact_active, request_size
from companion.store import encode


class ActiveContextTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.RuntimeTests.asyncSetUp
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown

    def checkpoint(self):
        ident = self.store.task(self.room,'Keep my project intact','test')
        task = self.store.one('SELECT * FROM tasks WHERE id=?',(ident,))
        messages=[{'role':'user','content':task['prompt']}]
        for i in range(5):
            messages.extend([fixtures.call('read_file',{'path':'x'},str(i)), {'role':'tool','tool_call_id':str(i),'content':'x'*4000}])
        for m in messages:self.store.message(self.room,ident,m)
        self.store.run('UPDATE tasks SET checkpoint=? WHERE id=?',(encode(messages),ident))
        self.config.data['context_chars']=16000
        return task,messages

    async def test_compacts_active_checkpoint_without_deleting_history_or_pair(self):
        task,messages=self.checkpoint();raw=self.store.rows('SELECT * FROM messages')
        self.store.run('INSERT INTO steering(task,body,consumed) VALUES(?,?,1)',(task['id'],'Keep the blue theme'))
        self.model.replies=[{'role':'assistant','content':'Read x successfully; more work remains.'}]*20
        await compact_active(self.runtime,task,messages,'system',[],time.time())
        self.assertEqual(self.store.rows('SELECT * FROM messages'),raw)
        self.assertEqual(messages[-2]['tool_calls'][0]['id'],messages[-1]['tool_call_id'])
        self.assertIn('Keep the blue theme',messages[1]['content'])
        self.assertLessEqual(request_size(messages,'system',[]),16000)
        saved=json.loads(self.store.one('SELECT checkpoint FROM tasks WHERE id=?',(task['id'],))['checkpoint'])
        self.assertEqual(saved,messages)

    async def test_oversized_latest_result_fails_before_model_or_checkpoint_change(self):
        task,messages=self.checkpoint();messages[-1]['content']='x'*30000
        before=self.store.one('SELECT checkpoint FROM tasks WHERE id=?',(task['id'],))['checkpoint']
        with self.assertRaisesRegex(ValueError,'latest tool result'):
            await compact_active(self.runtime,task,messages,'system',[],time.time())
        self.assertEqual(self.model.seen,[])
        self.assertEqual(self.store.one('SELECT checkpoint FROM tasks WHERE id=?',(task['id'],))['checkpoint'],before)

    async def test_bad_summary_does_not_replace_checkpoint(self):
        task,messages=self.checkpoint();before=encode(messages)
        self.model.replies=[{'role':'assistant','content':''}]
        with self.assertRaisesRegex(ValueError,'bounded summary'):
            await compact_active(self.runtime,task,messages,'system',[],time.time())
        self.assertEqual(encode(messages),before)

    async def test_schemas_and_system_prompt_count_toward_budget(self):
        task,messages=self.checkpoint();self.config.data['context_chars']=100000
        self.model.context_limits={'test':10000}
        with self.assertRaisesRegex(ValueError,'context budget'):
            await compact_active(self.runtime,task,messages,'system'*1000,[{'schema':'x'*5000}],time.time())
        self.assertEqual(self.model.seen,[])

    async def test_small_round_does_not_call_compactor(self):
        task,messages=self.checkpoint();messages[:]=[{'role':'user','content':'Hello'}]
        await compact_active(self.runtime,task,messages,'system',[],time.time())
        self.assertEqual(self.model.seen,[])
