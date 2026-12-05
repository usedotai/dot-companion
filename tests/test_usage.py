import tempfile
import time
import unittest
import asyncio
from pathlib import Path
from companion.usage import report, save, recent
from companion.store import Store
import test_runtime as fixtures

class UsageTests(unittest.TestCase):
    def test_only_reported_bounded_counters(self):
        events=[]
        report(lambda kind,data:events.append((kind,data)),{'prompt_tokens':14,'completion_tokens':9,'total_tokens':23,'cost':42,'secret':'hidden'})
        self.assertEqual(events,[('model.usage',{'input_tokens':14,'output_tokens':9,'total_tokens':23})])
        report(lambda *args:events.append(args),{'prompt_tokens':True,'completion_tokens':-1,'total_tokens':10**20})
        self.assertEqual(len(events),1)
    def test_missing_is_unknown_and_reload(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'state.sqlite';store=Store(path)
            save(store,'r1','task','model','ollama',time.monotonic(),{},'failed')
            store.close();store=Store(path)
            rows=recent(store)
            self.assertFalse(rows[0]['reported']);self.assertNotIn('input_tokens',rows[0]);self.assertEqual(rows[0]['status'],'failed')
            store.close()


class UsageIntegrationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.RuntimeTests.asyncSetUp
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown
    wait = fixtures.RuntimeTests.wait

    async def test_cumulative_stream_usage_is_not_summed_and_protocol_is_pinned(self):
        async def complete(messages, model, tools=None, emit=None):
            report(emit, {'input_tokens': 12, 'output_tokens': 1, 'cache_read_input_tokens': 4})
            report(emit, {'output_tokens': 3})
            report(emit, {'output_tokens': 7})
            self.config.data['api_protocol'] = 'ollama'
            return {'role': 'assistant', 'content': 'Done'}
        self.model.complete = complete
        task = self.runtime.submit(self.room, 'Count usage')
        await self.wait(task, {'done'})
        record = recent(self.store)[0]
        self.assertEqual(record['input_tokens'], 12)
        self.assertEqual(record['output_tokens'], 7)
        self.assertEqual(record['cache_read_tokens'], 4)
        self.assertEqual(record['protocol'], 'chat_completions')
        self.assertEqual(record['status'], 'completed')
        self.assertNotIn('total_tokens', record)

    async def test_cancelled_and_failed_streams_preserve_reported_partial_usage(self):
        entered = asyncio.Event()
        async def complete(messages, model, tools=None, emit=None):
            report(emit, {'prompt_tokens': 9})
            entered.set()
            await asyncio.sleep(30)
        self.model.complete = complete
        task = self.runtime.submit(self.room, 'Cancel this')
        await asyncio.wait_for(entered.wait(), 5)
        self.runtime.cancel(task)
        for _ in range(100):
            if recent(self.store): break
            await asyncio.sleep(.02)
        record = recent(self.store)[0]
        self.assertEqual(record['status'], 'cancelled')
        self.assertEqual(record['input_tokens'], 9)
        self.assertNotIn('output_tokens', record)
        async def fail(messages, model, tools=None, emit=None):
            report(emit, {'prompt_tokens': 11})
            raise ValueError('Interrupted fixture stream')
        self.model.complete = fail
        failed = self.runtime.submit(self.room, 'Failed request')
        await self.wait(failed, {'failed'})
        self.assertEqual(recent(self.store)[0]['status'], 'failed')
        self.assertEqual(recent(self.store)[0]['input_tokens'], 11)
