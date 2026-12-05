import base64
import json
import struct
import tempfile
import unittest
import zlib
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from aiohttp import web
from aiohttp.test_utils import TestServer
from companion.model import Model
from companion.vision import attach_latest_observation


def png(width=8, height=4):
    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress((b'\0' + b'\x44\x55\x66' * width) * height)) + chunk(b'IEND', b''))


def tool_pair(ident, action='screenshot', tool='computer', result=None):
    return [{'role': 'assistant', 'content': None, 'tool_calls': [
        {'id': ident, 'type': 'function', 'function': {'name': tool, 'arguments': json.dumps({'action': action})}}]},
        {'role': 'tool', 'tool_call_id': ident, 'content': json.dumps(result or {})}]


class VisionPipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        (self.home / 'artifacts').mkdir()
        self.task = 'a' * 32
        self.name = self.task + '-' + 'b' * 12 + '.png'
        self.data = png()
        (self.home / 'artifacts' / self.name).write_bytes(self.data)
        self.result = {'artifact': '/artifacts/' + self.name, 'display_width': 16, 'display_height': 8,
                       'coordinate_system': 'Main display logical pixels', 'expected_pid': 42, 'capture_scope': 'app'}

    def tearDown(self):
        self.temp.cleanup()

    def hydrate(self, messages):
        return attach_latest_observation(self.home, messages, self.task)

    def test_native_image_dimensions_and_tool_pairing(self):
        messages = tool_pair('shot', result=self.result)
        # A second adjacent tool result must remain adjacent to the call batch.
        messages[0]['tool_calls'] += tool_pair('other', 'status')[0]['tool_calls']
        messages += [{'role': 'tool', 'tool_call_id': 'other', 'content': '{}'}]
        before = deepcopy(messages)
        payload = self.hydrate(messages)
        self.assertEqual(messages, before)
        self.assertEqual(payload[:3], messages)
        content = payload[-1]['content']
        self.assertIn('"image_width": 8', content[0]['text'])
        self.assertIn('"display_width": 16', content[0]['text'])
        self.assertIn('"expected_pid": 42', content[0]['text'])
        self.assertEqual(content[1]['image_url']['detail'], 'high')
        self.assertEqual(base64.b64decode(content[1]['image_url']['url'].split(',')[1]), self.data)

    def test_combined_observation_attaches_after_open_and_input(self):
        for action in ('observe', 'open_app', 'click', 'key', 'type', 'drag', 'scroll'):
            messages = tool_pair('act', action, result={'performed':action,'observation':{**self.result,'observation_id':'fresh'}})
            result = self.hydrate(messages)
            self.assertEqual(len(result),len(messages)+1)
            self.assertIn('"observation_id": "fresh"',result[-1]['content'][0]['text'])
        messages=tool_pair('old', result=self.result)+tool_pair('act','click',result={'performed':'click','observation':{'error':'capture failed'}})
        self.assertEqual(self.hydrate(messages),messages)

    def test_cropped_window_coordinate_mapping_reaches_model(self):
        mapping={'origin_x':343,'origin_y':214,'scale_x':0.5,'scale_y':0.5}
        observed={**self.result,'capture_bounds':[343,214,230,408],'image_to_display':mapping}
        payload=self.hydrate(tool_pair('shot',result=observed))
        self.assertIn('"capture_bounds": [343, 214, 230, 408]',payload[-1]['content'][0]['text'])
        self.assertIn(json.dumps(mapping),payload[-1]['content'][0]['text'])

    def test_previous_task_image_is_not_attached(self):
        messages = tool_pair('shot', result=self.result)
        self.assertEqual(attach_latest_observation(self.home, messages, 'c' * 32), messages)

    def test_restart_epoch_rejects_same_task_old_capture(self):
        import os
        import time
        epoch = time.time()
        path = self.home / 'artifacts' / self.name
        os.utime(path, (epoch - 60, epoch - 60))
        messages = tool_pair('shot', result=self.result)
        self.assertEqual(attach_latest_observation(self.home, messages, self.task, epoch), messages)
        os.utime(path, (epoch + 1, epoch + 1))
        self.assertEqual(len(attach_latest_observation(self.home, messages, self.task, epoch)), len(messages) + 1)

    def test_failed_new_capture_does_not_reuse_old_pixels(self):
        for result in ({'error': 'Capture unavailable'}, {}, {'artifact': '/artifacts/' + self.task + '-cccccccccccc.png'}):
            messages = tool_pair('old', result=self.result) + tool_pair('new', result=result)
            self.assertEqual(self.hydrate(messages), messages)

    def test_intervening_input_invalidates_image(self):
        for tool, actions in [('computer', ['open_app','click','type','key','scroll','drag']), ('browser', ['open','click','fill','press'])]:
            for action in actions:
                messages = tool_pair('shot', result=self.result) + tool_pair('action', action, tool, {'performed': action})
                self.assertEqual(self.hydrate(messages), messages)

    def test_new_image_after_input_is_attached(self):
        messages = tool_pair('click', 'click') + tool_pair('shot', result=self.result)
        self.assertEqual(len(self.hydrate(messages)), len(messages) + 1)

    def test_unrelated_tool_cannot_inject_image(self):
        messages = tool_pair('file', 'screenshot', 'read_file', self.result)
        self.assertEqual(self.hydrate(messages), messages)

    def test_orphaned_tool_result_cannot_inject_image(self):
        messages = tool_pair('shot', result=self.result)[1:]
        self.assertEqual(self.hydrate(messages), messages)

    def test_symlink_traversal_and_non_png_rejected(self):
        path = self.home / 'artifacts' / self.name
        path.unlink()
        target = self.home / 'private.png'; target.write_bytes(self.data)
        path.symlink_to(target)
        for artifact in ('/artifacts/' + self.name, '/artifacts/../private.png'):
            messages = tool_pair('shot', result={'artifact': artifact})
            self.assertEqual(self.hydrate(messages), messages)
        path.unlink(); path.write_bytes(b'not an image')
        messages = tool_pair('shot', result=self.result)
        self.assertEqual(self.hydrate(messages), messages)

    async def test_browser_captures_do_not_overwrite_prior_observations(self):
        import asyncio
        from companion.tools import Tools
        class Page:
            url = 'https://example.test/'
            count = 0
            def is_closed(self): return False
            async def title(self): return 'Fixture'
            def locator(self, selector): return self
            async def inner_text(self): return 'Fixture'
            async def evaluate_all(self, script): return []
            async def screenshot(self, path):
                self.count += 1
                Path(path).write_bytes(png(self.count, 1))
        class Session:
            page = Page()
            def sync_tabs(self): pass
            async def execute(self, args, task): return {'url': self.page.url}
        fixture = SimpleNamespace(config=SimpleNamespace(home=self.home, data={'browser_enabled': True}),
            browser_lock=asyncio.Lock(), playwright=object(), browser_rooms={'r': Session()},
            runtime=SimpleNamespace(store=SimpleNamespace(one=lambda *args: None)))
        first = await Tools.browser(fixture, {'action':'screenshot'}, {'id':self.task}, {'id':'r'})
        second = await Tools.browser(fixture, {'action':'screenshot'}, {'id':self.task}, {'id':'r'})
        self.assertNotEqual(first['artifact'], second['artifact'])
        self.assertEqual((self.home / first['artifact'].lstrip('/')).read_bytes(), png(1, 1))
        self.assertEqual((self.home / second['artifact'].lstrip('/')).read_bytes(), png(2, 1))

    async def test_real_model_http_payload_contains_image(self):
        received = []
        async def handler(request):
            received.append(await request.json())
            return web.json_response({'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': 'Seen'}}]})
        app = web.Application(); app.router.add_post('/chat/completions', handler)
        server = TestServer(app)
        await server.start_server()
        try:
            config = SimpleNamespace(data={'base_url': str(server.make_url('/')).rstrip('/'), 'api_key': '', 'output_tokens': 100})
            model = Model(config)
            await model.complete(self.hydrate(tool_pair('shot', result=self.result)), 'dot-kimi-k2-6')
            self.assertEqual(received[0]['model'], 'dot-kimi-k2-6')
            image = received[0]['messages'][-1]['content'][1]['image_url']['url']
            self.assertEqual(base64.b64decode(image.split(',')[1]), self.data)
        finally:
            await server.close()
