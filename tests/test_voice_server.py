import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer
from companion.config import Config
from companion.server import create_app
from test_runtime import ScriptModel

class VoiceServerTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.config=Config(Path(self.tmp.name)/'state')
  self.client=TestClient(TestServer(create_app(self.config,model=ScriptModel([]))))
  await self.client.start_server();self.headers={'Authorization':'Bearer '+self.config.data['local_token']}
 async def asyncTearDown(self):
  await self.client.close();self.tmp.cleanup()
 async def test_authorization_and_origin(self):
  self.assertEqual((await self.client.post('/api/voice/speech',json={'text':'hi'})).status,401)
  self.assertEqual((await self.client.post('/api/voice/speech',json={'text':'hi'},headers={**self.headers,'Origin':'https://else.example'})).status,403)
 async def test_recording_and_speech(self):
  form=FormData();form.add_field('file',b'fixture',filename='a.webm',content_type='audio/webm')
  with patch('companion.voice.Voice.transcribe',new_callable=AsyncMock,return_value={'text':'Hello'}) as fn:
   r=await self.client.post('/api/voice/transcribe',data=form,headers=self.headers)
   self.assertEqual(r.status,200);self.assertEqual(await r.json(),{'text':'Hello'})
   fn.assert_awaited_once_with(b'fixture','a.webm','audio/webm')
  with patch('companion.voice.Voice.speak',new_callable=AsyncMock,return_value={'audio':b'ID3fixture','content_type':'audio/mpeg'}):
   r=await self.client.post('/api/voice/speech',json={'text':'Hello'},headers=self.headers)
   self.assertEqual(await r.read(),b'ID3fixture');self.assertEqual(r.headers['Cache-Control'],'no-store')
 async def test_invalid_upload_and_disabled(self):
  r=await self.client.post('/api/voice/transcribe',json={'text':'no'},headers=self.headers)
  self.assertEqual(r.status,400)
  r=await self.client.post('/api/voice/speech',json={'text':'Hi'},headers=self.headers)
  self.assertEqual(r.status,400)
 async def test_only_one_file(self):
  form=FormData()
  for name in ('one','two'):form.add_field('file',b'x',filename=name+'.webm',content_type='audio/webm')
  with patch('companion.voice.Voice.transcribe',new_callable=AsyncMock) as fn:
   r=await self.client.post('/api/voice/transcribe',data=form,headers=self.headers)
   self.assertEqual(r.status,400);fn.assert_not_called()
