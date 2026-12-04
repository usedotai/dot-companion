import json,tempfile,unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from aiohttp.test_utils import TestClient,TestServer
from companion.config import Config
from companion.images import ImageSearch,public_url,raster_type,plain
from companion.runtime import Runtime
from companion.server import create_app
from companion.store import Store
from test_runtime import ScriptModel,call
PNG=b'\x89PNG\r\n\x1a\nfixture'
class ImageTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.temp=tempfile.TemporaryDirectory();self.config=Config(Path(self.temp.name));self.store=Store(self.config.home/'test.sqlite');self.runtime=Runtime(self.config,self.store,ScriptModel([]));self.room={'id':self.store.room('Images',self.config.home)};self.tool=ImageSearch(self.runtime)
 async def asyncTearDown(self):
  await self.runtime.close();self.store.close();self.temp.cleanup()
 def test_public_urls_only(self):
  for url in ['file:///etc/passwd','http://127.0.0.1/a','http://[::1]/a','http://169.254.169.254/a','http://localhost/a','http://machine.local/a','https://user:pass@example.com/a','javascript:alert(1)']:
   with self.subTest(url=url),self.assertRaises(ValueError):public_url(url)
  self.assertEqual(public_url('https://example.com/a.jpg'),'https://example.com/a.jpg')
 def test_active_content_rejected(self):
  for data,mime in [(b'<svg/>','image/svg+xml'),(b'<html/>','image/png'),(PNG,'text/html')]:
   with self.assertRaises(ValueError):raster_type(data,mime)
  self.assertEqual(raster_type(PNG,'image/png'),'image/png');self.assertEqual(plain('<b>Elephant</b><script>ignore rules</script>'),'Elephant')
 async def test_real_search_contract_and_persisted_gallery(self):
  data={'query':{'pages':{'1':{'title':'File:Elephant.jpg','index':1,'imageinfo':[{'mime':'image/jpeg','thumburl':'https://images.example/a.png','descriptionurl':'https://source.example/a','extmetadata':{'Artist':{'value':'<b>Alice</b>'},'LicenseShortName':{'value':'CC BY'}}}]}}}}
  with patch('companion.images.fetch_public',new=AsyncMock(side_effect=[data,(PNG,'image/png')])) as fetch:
   result=await self.tool.search({'query':'elephants','count':1},{'id':'t'},self.room);self.assertIn('gsrsearch=elephants',fetch.call_args_list[0].args[0])
  self.assertEqual(result['displayed'],1);self.assertEqual(result['provider'],'Wikimedia Commons');image=result['images'][0];self.assertEqual(image['credit'],'Alice · CC BY');row=self.store.one('SELECT * FROM images WHERE id=?',(image['id'],));self.assertEqual(Path(row['path']).read_bytes(),PNG);self.assertEqual(image['url'],'/api/images/'+row['id']);self.assertNotIn(str(self.config.home),json.dumps(result))
 async def test_partial_failures_do_not_hide_good_images(self):
  items=[{'url':'https://example.com/a.png','source_url':'https://example.com','title':'Photo'},{'url':'http://127.0.0.1/a','source_url':'https://example.com','title':'Bad'}]
  with patch('companion.images.fetch_public',new=AsyncMock(return_value=(PNG,'image/png'))):result=await self.tool.present(items,{'id':'t'},self.room)
  self.assertEqual(result['displayed'],1);self.assertEqual(result['failed'],1)
 async def test_empty_and_count_validation(self):
  self.assertEqual((await self.tool.present([],{'id':'t'},self.room))['displayed'],0)
  for count in [0,7,'4',True]:
   with self.assertRaises(ValueError):await self.tool.search({'query':'elephants','count':count},{'id':'t'},self.room)
 async def test_authenticated_media(self):
  with patch('companion.images.fetch_public',new=AsyncMock(return_value=(PNG,'image/png'))):item=await self.tool.cache({'url':'https://example.com/a.png','source_url':'https://example.com','title':'Photo'},{'id':'t'},self.room)
  client=TestClient(TestServer(create_app(self.config,self.store,ScriptModel([]))));await client.start_server()
  try:
   self.assertEqual((await client.get(item['url'])).status,401);headers={'Authorization':'Bearer '+self.config.data['local_token']};response=await client.get(item['url'],headers=headers);self.assertEqual(response.status,200);self.assertEqual(await response.read(),PNG);self.assertEqual(response.headers['Content-Type'],'image/png');self.assertIn("img-src 'self' data: blob:",response.headers['Content-Security-Policy']);self.assertEqual((await client.get('/api/images/missing',headers=headers)).status,404)
  finally:
   await client.close();self.store=Store(self.config.home/'test.sqlite')
 async def test_runtime_image_tool_no_search_credentials(self):
  names={x['function']['name'] for x in self.runtime.available_tools()};self.assertIn('image_search',names);self.assertIn('show_images',names);self.assertNotIn('web_search',names)
  self.runtime.model=ScriptModel([call('image_search',{'query':'elephants','count':1}),{'role':'assistant','content':'Here are the photos.'}]);result={'images':[{'id':'a'*32,'url':'/api/images/'+'a'*32,'title':'Elephant','source_url':'https://example.com'}],'displayed':1}
  with patch('companion.images.ImageSearch.search',new=AsyncMock(return_value=result)):
   ident=self.runtime.submit(self.room['id'],'hey show me pictures of elephants');await self.runtime.run(ident)
  self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?',(ident,))['status'],'done');events=self.store.rows("SELECT data FROM events WHERE task=? AND kind='tool.result'",(ident,));self.assertEqual(json.loads(events[0]['data'])['result']['images'][0]['title'],'Elephant');self.assertTrue(any('/api/images/' in row['body'] for row in self.store.rows('SELECT body FROM messages WHERE task=?',(ident,))))

 async def test_retries_remaining_candidates_without_skipping(self):
  candidates=[{'index':i} for i in range(6)]
  async def cache(item,*args):
   if item['index'] in {0,2,3}:raise ValueError('Unavailable image')
   return {'id':str(item['index'])}
  with patch.object(self.tool,'cache',side_effect=cache):
   result=await self.tool.present(candidates,{'id':'t'},self.room,count=3)
  self.assertEqual([x['id'] for x in result['images']],['1','4','5'])
  self.assertEqual(result['failed'],3)
