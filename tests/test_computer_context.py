import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from companion.vision import prepare_computer_context
from companion.config import Config
from companion.store import Store
from companion.runtime import Runtime
from test_vision_pipeline import tool_pair


def observation(token='old'):
    return {'performed': 'click', 'observation': {
        'observation_id': token, 'expected_pid': 72, 'artifact': '/artifacts/old.png',
        'capture_bounds': [1, 2, 200, 300], 'accessibility': {'elements': [
            {'role': 'AXButton', 'label': 'Delete', 'bounds': [1, 2, 3, 4]},
            {'role': 'AXTextField', 'label': 'Result', 'value': '56', 'bounds': [1, 2, 3, 4]}]}}}


def action(token='old'):
    pair = tool_pair('same', 'click', result=observation(token))
    pair[0]['content'] = 'Clicking Clear now'
    pair[0]['reasoning_content'] = 'I should repeat those coordinates'
    pair[0]['tool_calls'][0]['function']['arguments'] = json.dumps({
        'action': 'click', 'parameters': {'observation_id': token, 'x': 377, 'y': 371, 'bundle_id': 'com.apple.calculator'}})
    return pair


class ComputerContextTests(unittest.TestCase):
    def test_prior_state_removed_current_latest_retained_and_history_unchanged(self):
        history = [{'role': 'user', 'content': 'Old request'}] + action() + [
            {'role': 'assistant', 'content': 'Verified 56 on screen'},
            {'role': 'user', 'content': 'New request'}] + action('fresh')
        before = deepcopy(history)
        result = prepare_computer_context(history, 'task', 4)
        self.assertEqual(history, before)
        self.assertEqual(result[0], history[0]); self.assertEqual(result[3:5], history[3:5])
        self.assertEqual(result[-1], history[-1])
        old = json.loads(result[2]['content'])
        self.assertEqual(old['performed'], 'click')
        self.assertEqual(old['observation']['observed_values'], [{'label': 'Result', 'value': '56'}])
        self.assertNotIn('old.png', json.dumps(result[:4]))
        self.assertNotIn('observation_id', json.dumps(result[:4]))
        self.assertNotIn('bounds', json.dumps(result[:4]))
        self.assertIsNone(result[1]['content']); self.assertNotIn('reasoning_content', result[1])
        old_args = json.loads(result[1]['tool_calls'][0]['function']['arguments'])
        new_args = json.loads(result[-2]['tool_calls'][0]['function']['arguments'])
        self.assertNotIn('x', old_args['parameters'])
        self.assertEqual(new_args['parameters']['x'], 377)
        self.assertNotIn('observation_id', new_args['parameters'])
        self.assertEqual([m.get('tool_call_id') for m in result], [m.get('tool_call_id') for m in history])

    def test_zero_boundary_and_empty_task_preserve_latest_or_expire_all(self):
        history = action()
        self.assertEqual(prepare_computer_context(history, 'task', 0)[1], history[1])
        all_old = prepare_computer_context(history, 'task', len(history))
        self.assertNotIn('observation_id', json.dumps(all_old))
        self.assertEqual(prepare_computer_context([], 'task', 0), [])

    def test_failed_current_observation_replaces_previous_full_state(self):
        history = action() + tool_pair('failure', 'observe', result={
            'observation': {'error': 'Capture unavailable', 'performed': False}})
        result = prepare_computer_context(history, 'task', 0)
        self.assertEqual(result[-1], history[-1])
        self.assertNotIn('observation_id', result[1]['content'])
        self.assertIn('56', result[1]['content'])

    def test_reused_call_id_does_not_reclassify_earlier_other_tool(self):
        unrelated = tool_pair('same', 'read', tool='read_file', result={'artifact': 'keep', 'bounds': [1,2], 'text': 'code'})
        history = unrelated + action()
        result = prepare_computer_context(history, 'task', len(history))
        self.assertEqual(result[:2], unrelated)
        reverse = action() + unrelated
        result = prepare_computer_context(reverse, 'task', len(reverse))
        self.assertNotIn('observation_id', result[1]['content'])
        self.assertEqual(result[2:], unrelated)

    def test_mixed_tool_turn_and_error_facts_retained(self):
        history = action()
        history[0]['tool_calls'] += tool_pair('file', tool='write_file')[0]['tool_calls']
        history[1]['content'] = json.dumps({'error': 'Outside app window', 'code':'point_outside_app', 'performed': False})
        result = prepare_computer_context(history, 'task', len(history))
        self.assertEqual(result[0]['content'], history[0]['content'])
        self.assertEqual(result[0]['tool_calls'][1], history[0]['tool_calls'][1])
        self.assertEqual(json.loads(result[1]['content'])['error'], 'Outside app window')
        self.assertIs(json.loads(result[1]['content'])['performed'], False)


class RuntimeProjectionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.temp.name) / 'state')
        self.store = Store(self.config.home / 'state.sqlite')
        self.room = self.store.room('Test', Path(self.temp.name))
        self.runtime = Runtime(self.config, self.store, None)

    async def asyncTearDown(self):
        await self.runtime.close(); self.store.close(); self.temp.cleanup()

    async def test_real_store_task_boundary_and_zero_rows(self):
        prior = self.store.task(self.room, 'old', 'test')
        current = self.store.task(self.room, 'new', 'test')
        for message in action(): self.store.message(self.room, prior, message)
        history = self.store.history(self.room)
        raw = self.store.rows('SELECT body FROM messages ORDER BY id')
        payload = self.runtime.vision_context(history, current)
        self.assertNotIn('observation_id', json.dumps(payload))
        for message in [{'role':'user','content':'New request'}] + action('fresh'):
            self.store.message(self.room, current, message)
        history = self.store.history(self.room)
        payload = self.runtime.vision_context(history, current)
        self.assertEqual(payload[-1], history[-1])
        self.assertNotIn('observation_id', payload[1]['content'])
        self.assertEqual(self.store.rows('SELECT body FROM messages ORDER BY id')[:2], raw)

    async def test_raw_ax_does_not_trigger_compaction(self):
        pair = action()
        data = observation(); data['observation']['accessibility']['elements'] *= 1000
        pair[1]['content'] = json.dumps(data)
        for message in pair: self.store.message(self.room, None, message)
        self.config.data['context_chars'] = 3000
        async def fail(_): self.fail('Obsolete AX should not trigger summarizer')
        self.runtime.compact = fail
        await self.runtime.compact_if_needed(self.room)
        self.assertGreater(len(self.store.history(self.room)[1]['content']), 60000)

    async def test_summary_receives_semantic_results_without_raw_observations(self):
        messages = [{'role':'user','content':'Compute'}] + action() + [
            {'role':'assistant','content':'Verified 56'},
            {'role':'user','content':'second'}, {'role':'assistant','content':'Reply'},
            {'role':'user','content':'third'}]
        for message in messages: self.store.message(self.room, None, message)
        seen = []
        class SummaryModel:
            async def complete(self, payload, model):
                seen.extend(payload)
                return {'content':'Verified 56; later conversation continues.'}
        self.runtime.model = SummaryModel()
        raw = self.store.rows('SELECT body FROM messages ORDER BY id')
        result = await self.runtime.compact(self.room)
        self.assertTrue(result['compacted'])
        data = seen[-1]['content']
        self.assertIn('Verified 56', data)
        self.assertNotIn('observation_id', data)
        self.assertNotIn('old.png', data)
        self.assertNotIn('Clicking Clear now', data)
        self.assertEqual(self.store.rows('SELECT body FROM messages ORDER BY id'), raw)
