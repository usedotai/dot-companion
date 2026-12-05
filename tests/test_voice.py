import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from aiohttp import web
from companion.config import Config
from companion.voice import Voice, VoiceError, MAX_AUDIO_BYTES


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.temp.name))
        self.calls = []
        self.mode = 'ok'
        self.gate = asyncio.Event()
        app = web.Application()
        app.router.add_post('/v1/audio/transcriptions', self.transcript)
        app.router.add_post('/v1/audio/speech', self.speech)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, '127.0.0.1', 0)
        await self.site.start()
        self.base = 'http://127.0.0.1:' + str(self.site._server.sockets[0].getsockname()[1]) + '/v1'
        self.config.data.update(voice_enabled=True, voice_url=self.base, voice_api_key='voice-only',
                                voice_name='fixture', transcription_model='transcribe-test', voice_model='speech-test')
        self.voice = Voice(self.config)

    async def asyncTearDown(self):
        self.gate.set()
        await self.runner.cleanup()
        self.temp.cleanup()

    async def transcript(self, request):
        values = await request.post()
        self.calls.append({'auth': request.headers.get('Authorization'), 'model': values['model'],
                           'audio': values['file'].file.read(), 'filename': values['file'].filename})
        if self.mode == 'gate': await self.gate.wait()
        if self.mode == 'bad': return web.Response(text='secret-token private provider body', status=401)
        if self.mode == 'redirect': return web.Response(status=307, headers={'Location': self.base + '/audio/speech'})
        if self.mode == 'empty': return web.json_response({'text': ''})
        if self.mode == 'invalid': return web.Response(text='not-json')
        return web.json_response({'text': 'First open music. Then play jazz.'})

    async def speech(self, request):
        self.calls.append({'auth': request.headers.get('Authorization'), 'body': await request.json()})
        return web.Response(body=b'ID3fixture-audio', content_type='audio/mpeg')

    async def test_transcription_is_ordered_and_server_authenticated(self):
        result = await self.voice.transcribe(b'fixture', '../input.ogg', 'audio/ogg')
        self.assertEqual(result['text'], 'First open music. Then play jazz.')
        self.assertEqual(self.calls[0], {'auth': 'Bearer voice-only', 'model': 'transcribe-test', 'audio': b'fixture', 'filename': 'input.ogg'})

    async def test_speech_transport(self):
        result = await self.voice.speak('Hello')
        self.assertEqual(result['audio'], b'ID3fixture-audio')
        self.assertEqual(result['content_type'], 'audio/mpeg')
        self.assertEqual(self.calls[0]['body'], {'model': 'speech-test', 'input': 'Hello', 'voice': 'fixture', 'response_format': 'mp3'})

    async def test_off_by_default_no_requests(self):
        self.config.data['voice_enabled'] = False
        self.assertFalse(self.voice.status()['transcription'])
        with self.assertRaisesRegex(VoiceError, 'Enable voice'):
            await self.voice.transcribe(b'x')
        self.assertEqual(self.calls, [])

    async def test_separate_endpoint_never_receives_model_key(self):
        self.config.data.update(voice_api_key='', api_key='model-secret', base_url='https://inference.example/v1')
        await self.voice.speak('Hi')
        self.assertIsNone(self.calls[0]['auth'])
        self.config.data['voice_url'] = 'https://voice.example/v1'
        with self.assertRaisesRegex(VoiceError, 'Add an API key'):
            self.voice.connection()

    async def test_exact_endpoint_can_reuse_key(self):
        self.config.data.update(voice_api_key='', api_key='model-secret', base_url=self.base)
        await self.voice.speak('Hi')
        self.assertEqual(self.calls[0]['auth'], 'Bearer model-secret')

    async def test_errors_are_sanitized_and_redirects_not_followed(self):
        for mode in ['bad', 'redirect', 'invalid', 'empty']:
            self.mode = mode
            with self.assertRaises(VoiceError) as error:
                await self.voice.transcribe(b'x')
            self.assertNotIn('secret', str(error.exception))
            self.assertNotIn('private provider', str(error.exception))
        self.assertEqual(len(self.calls), 4)

    async def test_input_bounds_and_types(self):
        for audio in [b'', b'x' * (MAX_AUDIO_BYTES + 1), 'text']:
            with self.assertRaises(VoiceError): await self.voice.transcribe(audio)
        with self.assertRaises(VoiceError): await self.voice.transcribe(b'x', content_type='text/html')
        for text in ['', 'x' * 4001, None]:
            with self.assertRaises(VoiceError): await self.voice.speak(text)
        self.assertEqual(self.calls, [])

    async def test_cancel_releases_capacity(self):
        self.mode = 'gate'
        task = asyncio.create_task(self.voice.transcribe(b'x'))
        for _ in range(50):
            if self.calls: break
            await asyncio.sleep(.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertEqual(self.voice.slots._value, 2)
        self.gate.set()

    async def test_response_bound(self):
        with self.assertRaisesRegex(VoiceError, 'size limit'):
            await self.voice.request('/audio/speech', payload={}, maximum=4)
