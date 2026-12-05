"""Bounded speech transport. Provider credentials remain in the local server."""
import asyncio
import json
from pathlib import Path
from urllib.parse import urlparse

import aiohttp
from .providers import endpoint

MAX_AUDIO_BYTES = 20 * 1024 * 1024
MAX_TRANSCRIPT_CHARS = 32000
MAX_SPEECH_CHARS = 4000
AUDIO_TYPES = {'audio/ogg', 'audio/webm', 'audio/wav', 'audio/x-wav', 'audio/mpeg',
               'audio/mp4', 'audio/flac', 'audio/x-m4a'}


class VoiceError(ValueError):
    """Safe to display: never contains a provider response or credential."""


class Voice:
    def __init__(self, config):
        self.config = config
        self.slots = asyncio.Semaphore(2)

    def connection(self):
        data = self.config.data
        if not data.get('voice_enabled', False):
            raise VoiceError('Enable voice in Advanced first.')
        try:
            base = endpoint(data.get('voice_url', ''))
        except (ValueError, AttributeError):
            raise VoiceError('Set a valid voice API URL in Advanced.') from None
        key = data.get('voice_api_key', '')
        # Never pass the inference credential to a separately configured host or path.
        try:
            if not key and base == endpoint(data.get('base_url', '')):
                key = data.get('api_key', '')
        except ValueError:
            pass
        if not key and urlparse(base).hostname not in {'localhost', '127.0.0.1', '::1'}:
            raise VoiceError('Add an API key for this voice connection.')
        return base, {'Authorization': 'Bearer ' + key} if key else {}

    def status(self):
        try:
            self.connection()
            ready = True
        except VoiceError:
            ready = False
        return {'enabled': bool(self.config.data.get('voice_enabled', False)),
                'transcription': ready and bool(self.config.data.get('transcription_model', '').strip()),
                'speech': ready and bool(self.config.data.get('voice_model', '').strip()),
                'max_audio_bytes': MAX_AUDIO_BYTES, 'max_speech_chars': MAX_SPEECH_CHARS}

    async def request(self, route, *, data=None, payload=None, maximum=MAX_AUDIO_BYTES):
        base, headers = self.connection()
        try:
            async with asyncio.timeout(5):
                await self.slots.acquire()
        except TimeoutError:
            raise VoiceError('Voice is busy. Try again shortly.') from None
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60, connect=10)) as session:
                async with session.post(base + route, headers=headers, data=data, json=payload,
                                        allow_redirects=False) as response:
                    if response.status >= 300:
                        message = {401: 'Voice authentication failed. Check the saved key.',
                                   403: 'This key cannot use the selected voice model.',
                                   402: 'The voice account needs credits.',
                                   413: 'The recording is too large for this provider.',
                                   429: 'Voice is rate limited. Try again later.'}.get(response.status,
                                   'The voice provider could not complete the request.')
                        raise VoiceError(message)
                    if response.content_length is not None and response.content_length > maximum:
                        raise VoiceError('The voice response exceeded the size limit.')
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        body.extend(chunk)
                        if len(body) > maximum:
                            raise VoiceError('The voice response exceeded the size limit.')
                    return bytes(body), response.headers.get('Content-Type', '').split(';', 1)[0].lower()
        except (asyncio.TimeoutError, aiohttp.ClientError):
            raise VoiceError('Voice connection interrupted. Try again.') from None
        finally:
            self.slots.release()

    async def transcribe(self, audio, filename='recording.webm', content_type='audio/webm'):
        if not isinstance(audio, bytes) or not audio or len(audio) > MAX_AUDIO_BYTES:
            raise VoiceError('Choose a recording between 1 byte and 20 MB.')
        content_type = content_type.split(';', 1)[0].lower()
        if content_type not in AUDIO_TYPES:
            raise VoiceError('Choose an Ogg, WebM, WAV, MP3, MP4 or FLAC recording.')
        model = self.config.data.get('transcription_model', '').strip()
        if not model:
            raise VoiceError('Choose a transcription model in Advanced.')
        form = aiohttp.FormData()
        form.add_field('model', model)
        form.add_field('response_format', 'json')
        form.add_field('file', audio, filename=Path(filename).name[:100] or 'recording.webm', content_type=content_type)
        body, _ = await self.request('/audio/transcriptions', data=form, maximum=256 * 1024)
        try:
            text = json.loads(body)['text']
        except (ValueError, KeyError, TypeError):
            raise VoiceError('The transcription provider returned an invalid response.') from None
        if not isinstance(text, str) or not text.strip():
            raise VoiceError('No speech was detected. Try a shorter, clearer recording.')
        if len(text) > MAX_TRANSCRIPT_CHARS:
            raise VoiceError('The transcription exceeded the text limit.')
        return {'text': text.strip()}

    async def speak(self, text, voice=None):
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_SPEECH_CHARS:
            raise VoiceError('Speech text must contain between 1 and 4,000 characters.')
        model = self.config.data.get('voice_model', '').strip()
        if not model:
            raise VoiceError('Choose a speech model in Advanced.')
        selected = voice or self.config.data.get('voice_name', 'alloy')
        if not isinstance(selected, str) or not selected.strip() or len(selected) > 100:
            raise VoiceError('Choose a valid voice name.')
        body, mime = await self.request('/audio/speech', payload={
            'model': model, 'input': text, 'voice': selected, 'response_format': 'mp3'})
        if mime not in {'audio/mpeg', 'audio/mp3', 'application/octet-stream'} or not body:
            raise VoiceError('The speech provider returned an invalid audio response.')
        return {'audio': body, 'content_type': 'audio/mpeg', 'filename': 'reply.mp3'}
