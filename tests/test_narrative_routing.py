import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path

from companion.config import Config
from companion.runtime import Runtime
from companion.store import Store


def tool_answer(name='computer', text='Click the control at 200, 300.'):
    return {'role': 'assistant', 'content': text, 'reasoning_content': 'Private model field',
            'tool_calls': [{'id': 'next', 'type': 'function',
                            'function': {'name': name, 'arguments': '{}'}}]}


class StreamingModel:
    def __init__(self, answer):
        self.answer = answer
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.seen = None

    async def complete(self, messages, model, tools, emit):
        self.seen = messages
        emit('assistant.delta', {'text': self.answer['content']})
        emit('assistant.reasoning', {'text': 'Separate reasoning'})
        self.started.set()
        await self.release.wait()
        if isinstance(self.answer.get('error'), Exception):
            raise self.answer['error']
        return self.answer


class NarrativeRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.temp.name) / 'state')
        self.store = Store(self.config.home / 'state.sqlite')
        self.room = self.store.room('Test', self.temp.name)
        self.ident = self.store.task(self.room, 'Calculate', 'test')
        self.task = self.store.one('SELECT * FROM tasks WHERE id=?', (self.ident,))
        self.messages = [{'role': 'user', 'content': 'Calculate'}]

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    def computer_action(self, ident=None):
        return self.store.action(ident or self.ident, 'first', 'computer', {'action': 'status'}, False)

    def events(self, kind):
        return self.store.rows('SELECT * FROM events WHERE task=? AND kind=?', (self.ident, kind))

    async def run_round(self, answer, active=False):
        if active:
            self.computer_action()
        model = StreamingModel(answer)
        runtime = Runtime(self.config, self.store, model)
        future = asyncio.create_task(runtime.model_round(self.task, self.messages, 'System', time.time(), []))
        await model.started.wait()
        return model, future

    async def test_computer_intermediate_is_activity_without_changing_transcript(self):
        answer = tool_answer()
        model, future = await self.run_round(answer, True)
        self.assertEqual(self.events('assistant.delta'), [])
        self.assertEqual(len(self.events('assistant.reasoning')), 1)
        model.release.set()
        await future
        self.assertEqual(self.events('assistant.delta'), [])
        self.assertEqual(json.loads(self.events('assistant.activity')[0]['data'])['text'], answer['content'])
        row = self.store.with_reactions(self.store.rows('SELECT * FROM messages'))[0]
        self.assertTrue(row['activity_only'])
        self.assertEqual(json.loads(row['body']), answer)
        self.assertEqual(self.messages[-1], answer)
        self.assertNotIn('activity_only', self.store.history(self.room)[0])
        self.assertNotIn('activity_only', model.seen[-1])

    async def test_final_and_blocker_remain_public(self):
        answer = {'role': 'assistant', 'content': 'I need you to unlock this app.'}
        model, future = await self.run_round(answer, True)
        self.assertEqual(self.events('assistant.delta'), [])
        model.release.set()
        await future
        self.assertEqual(json.loads(self.events('assistant.delta')[0]['data'])['text'], answer['content'])
        self.assertFalse(self.events('assistant.activity'))
        self.assertFalse(self.store.with_reactions(self.store.rows('SELECT * FROM messages'))[0]['activity_only'])

    async def test_normal_chat_still_streams_immediately_after_prior_computer_task(self):
        old = self.store.task(self.room, 'Prior task', 'test')
        self.computer_action(old)
        model, future = await self.run_round({'role': 'assistant', 'content': 'Hello'})
        self.assertEqual(len(self.events('assistant.delta')), 1)
        model.release.set()
        await future
        self.assertEqual(len(self.events('assistant.delta')), 1)
        self.assertFalse(self.events('assistant.activity'))

    async def test_first_computer_kickoff_reclassified_after_tool_known(self):
        model, future = await self.run_round(tool_answer())
        self.assertEqual(len(self.events('assistant.delta')), 1)
        model.release.set()
        await future
        self.assertEqual(len(self.events('assistant.activity')), 1)
        self.assertTrue(self.store.with_reactions(self.store.rows('SELECT * FROM messages'))[0]['activity_only'])

    async def test_question_tool_is_preserved_when_prose_is_activity(self):
        answer = tool_answer('ask_user', 'Let me ask about the next click.')
        answer['tool_calls'][0]['function']['arguments'] = json.dumps({'question': 'Which account?', 'options': ['Personal', 'Work']})
        model, future = await self.run_round(answer, True)
        model.release.set()
        await future
        self.assertEqual(self.store.history(self.room)[0]['tool_calls'], answer['tool_calls'])
        self.assertEqual(self.events('assistant.delta'), [])

    async def test_failed_computer_round_does_not_flush_partial_prose(self):
        model, future = await self.run_round({'role': 'assistant', 'content': 'Coordinate debugging', 'error': ValueError('Interrupted')}, True)
        model.release.set()
        with self.assertRaisesRegex(ValueError, 'Interrupted'):
            await future
        self.assertFalse(self.events('assistant.delta'))
        self.assertFalse(self.store.rows('SELECT * FROM messages'))

    async def test_legacy_history_metadata_and_paginated_tool_identity(self):
        self.computer_action()
        self.store.message(self.room, self.ident, tool_answer())
        self.store.message(self.room, self.ident, {'role': 'tool', 'tool_call_id': 'first', 'content': '{"artifact":"/api/artifacts/x.png"}'})
        self.store.message(self.room, self.ident, {'role': 'assistant', 'content': '56'})
        rows = self.store.with_reactions(self.store.rows('SELECT * FROM messages'))
        self.assertTrue(rows[0]['activity_only'])
        self.assertEqual(rows[1]['tool_name'], 'computer')
        self.assertFalse(rows[2]['activity_only'])
        self.assertEqual(self.store.with_reactions([self.store.rows('SELECT * FROM messages')[1]])[0]['tool_name'], 'computer')
