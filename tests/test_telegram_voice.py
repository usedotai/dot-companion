import unittest
from unittest.mock import AsyncMock
import test_runtime as fixtures
from companion.telegram import Telegram, telegram_excerpt, utf16_length
from companion.voice import VoiceError


class TelegramVoiceTests(unittest.IsolatedAsyncioTestCase):
    wait = fixtures.RuntimeTests.wait
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown

    async def asyncSetUp(self):
        await fixtures.RuntimeTests.asyncSetUp(self)
        self.tg = Telegram(self.runtime)
        self.tg.api = AsyncMock(return_value={'message_id': 1})
        self.tg.download_voice = AsyncMock(return_value=b'fixture')
        self.tg.voice.transcribe = AsyncMock(return_value={'text': 'First open music. Then play jazz.'})
        self.config.data.update(voice_enabled=True, voice_url='http://127.0.0.1:8123/v1',
                                transcription_model='fixture', voice_model='fixture')
        await self.tg.handle(self.message(text=self.tg.pairing()['command']))

    def message(self, user=7, chat_type='private', text=None):
        message = {'chat': {'id': 7, 'type': chat_type}, 'from': {'id': user}}
        message.update({'text': text} if text is not None else {'voice': {'file_id': 'fixture', 'duration': 2, 'file_size': 20}})
        return {'update_id': 101, 'message': message}

    async def test_paired_voice_submits_transcript_once(self):
        self.model.replies = [{'role': 'assistant', 'content': 'All right.'}]
        await self.tg.handle(self.message())
        task = self.store.one('SELECT * FROM tasks')
        self.assertEqual(task['prompt'], 'First open music. Then play jazz.')
        await self.tg.handle(self.message())
        self.tg.voice.transcribe.assert_awaited_once()
        self.assertEqual(len(self.store.rows('SELECT * FROM tasks')), 1)
        await self.wait(task['id'], {'done'})

    async def test_wrong_user_and_groups_never_download(self):
        await self.tg.handle(self.message(user=8))
        await self.tg.handle(self.message(chat_type='group'))
        self.tg.download_voice.assert_not_awaited()

    async def test_voice_disabled_never_downloads(self):
        self.config.data['voice_enabled'] = False
        with self.assertRaisesRegex(ValueError, 'Enable voice'):
            await self.tg.handle(self.message())
        self.tg.download_voice.assert_not_awaited()

    async def test_transcription_does_not_execute_bot_commands(self):
        self.tg.voice.transcribe.return_value = {'text': '/project malicious'}
        self.model.replies = [{'role': 'assistant', 'content': 'A normal task.'}]
        before = self.store.one('SELECT room FROM channels')['room']
        await self.tg.handle(self.message())
        self.assertEqual(self.store.one('SELECT room FROM channels')['room'], before)
        await self.wait(self.store.one('SELECT id FROM tasks')['id'], {'done'})

    async def test_spoken_reply_opt_in_and_safe_failure(self):
        self.tg.voice.speak = AsyncMock(side_effect=VoiceError('The voice account needs credits.'))
        await self.tg.handle(self.message(text='/voice on'))
        await self.tg.deliver('7', {'kind': 'assistant.final'}, {'text': 'Hello'})
        self.assertEqual(self.tg.api.call_args.args[0], 'sendMessage')
        self.assertIn('Hello', self.tg.api.call_args.args[1]['text'])
        self.assertIn('credits', self.tg.api.call_args.args[1]['text'])
        self.tg.voice.speak.assert_awaited_once()

    async def test_spoken_attachment_no_double_text(self):
        self.tg.put('spoken:7', True)
        self.tg.voice.speak = AsyncMock(return_value={'audio': b'ID3fixture'})
        self.tg.audio = AsyncMock(return_value={'message_id': 2})
        self.tg.api.reset_mock()
        await self.tg.deliver('7', {'kind': 'assistant.final'}, {'text': 'Hello'})
        self.tg.audio.assert_awaited_once()
        self.tg.api.assert_not_awaited()

    async def test_unicode_bounds_and_menu_available(self):
        self.assertEqual(utf16_length('😀'), 2)
        self.assertLessEqual(utf16_length(telegram_excerpt('😀' * 4000, 4000)), 4000)
        await self.tg.deliver('7', {'kind': 'assistant.final'}, {'text': 'Hello'})
        self.assertIn('reply_markup', self.tg.api.call_args.args[1])

    async def test_download_metadata_rejects_oversize_and_unsafe_path(self):
        self.tg.api.reset_mock()
        for voice in [{'file_id': 'x', 'duration': 121}, {'file_id': 'x', 'file_size': 21 * 1024 * 1024}]:
            with self.assertRaises(ValueError):
                await Telegram.download_voice(self.tg, voice)
        self.tg.api.assert_not_awaited()
        for path in ['../secret', '/absolute', 'voice/../../secret', 'https://other.invalid/file', 'voice/file?token=x']:
            self.tg.api.return_value = {'file_path': path}
            with self.assertRaisesRegex(ValueError, 'invalid voice file'):
                await Telegram.download_voice(self.tg, {'file_id': 'x'})

    async def test_transcript_reused_after_submission_failure(self):
        original = self.runtime.submit
        def fail(*args, **kwargs): raise ValueError('fixture failure')
        self.runtime.submit = fail
        with self.assertRaises(ValueError): await self.tg.handle(self.message())
        self.runtime.submit = original
        self.model.replies = [{'role': 'assistant', 'content': 'All right.'}]
        await self.tg.handle(self.message())
        self.tg.voice.transcribe.assert_awaited_once()
        await self.wait(self.store.one('SELECT id FROM tasks')['id'], {'done'})

    async def test_uncertain_audio_delivery_not_replayed(self):
        import asyncio
        self.tg.put('spoken:7', True)
        self.tg.voice.speak = AsyncMock(return_value={'audio': b'ID3fixture'})
        self.tg.audio = AsyncMock(side_effect=asyncio.TimeoutError())
        room = self.store.one('SELECT room FROM channels')['room']
        self.store.event(room, None, 'assistant.final', {'text': 'Hello'})
        await self.tg.outbox()
        await self.tg.outbox()
        self.tg.audio.assert_awaited_once()
        self.assertEqual(self.store.one('SELECT status FROM deliveries')['status'], 'unknown')
