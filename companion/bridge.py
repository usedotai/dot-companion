"""Stdio bridge for coding agents. Uses the same local authorization and task engine."""
import argparse
import asyncio
import json
import sys
from pathlib import Path
import aiohttp

SCHEMA = {'type':'object','properties':{'room':{'type':'string'},'prompt':{'type':'string'},'model':{'type':'string'}},'required':['room','prompt']}
TOOL_LIST = [
 {'name':'companion_state','description':'List Companion projects, task status and pending user approvals.','inputSchema':{'type':'object','properties':{}}},
 {'name':'companion_project','description':'Create an isolated Companion project, optionally using an existing workspace.','inputSchema':{'type':'object','properties':{'title':{'type':'string'},'workspace':{'type':'string'}}}},
 {'name':'companion_task','description':'Submit a task. Effects still wait for approval in the Companion UI. Returns a durable task ID.','inputSchema':SCHEMA},
 {'name':'companion_history','description':'Read the conversation and tool results for a room.','inputSchema':{'type':'object','properties':{'room':{'type':'string'}},'required':['room']}},
 {'name':'companion_cancel','description':'Cancel a Companion task.','inputSchema':{'type':'object','properties':{'task':{'type':'string'}},'required':['task']}},
]

class Bridge:
 def __init__(self,home,port):
  config=json.loads((Path(home).expanduser()/'config.json').read_text())
  if config.get('_credential_revision'):
   from .credentials import read
   config.update(read(Path(home).expanduser().resolve(), config['_credential_revision']))
  self.token=config['local_token'];self.base=f'http://127.0.0.1:{port}/api/'
 async def api(self,path,body=None):
  async with aiohttp.ClientSession(headers={'Authorization':'Bearer '+self.token},timeout=aiohttp.ClientTimeout(total=30)) as s:
   async with s.request('POST' if body is not None else 'GET',self.base+path,json=body) as r:
    if r.status>=400: raise ValueError(f'Companion request failed ({r.status})')
    return await r.json()
 async def call(self,name,args):
  definition=next((x for x in TOOL_LIST if x['name']==name),None)
  if not definition or not isinstance(args,dict):raise ValueError('Invalid tool request')
  schema=definition['inputSchema']
  if any(k not in args for k in schema.get('required',[])) or any(k not in schema['properties'] or not isinstance(v,str) for k,v in args.items()):raise ValueError('Invalid tool arguments')
  if name=='companion_state':
   state=await self.api('state')
   return {k:state[k] for k in ('rooms','tasks','approvals')}
  if name=='companion_project':return await self.api('rooms',args)
  if name=='companion_task':return await self.api('tasks',args)
  if name in {'companion_history','companion_cancel'}:
   value=args['room' if name.endswith('history') else 'task']
   if len(value)!=32 or any(c not in '0123456789abcdef' for c in value):raise ValueError('Invalid identifier')
   return await self.api('rooms/'+value+'/history') if name.endswith('history') else await self.api('tasks/'+value+'/cancel',{})
  raise ValueError('Unknown tool')
 async def request(self,req):
  if not isinstance(req,dict):return {'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid request'}}
  ident=req.get('id');method=req.get('method');params=req.get('params',{})
  if not isinstance(params,dict):return {'jsonrpc':'2.0','id':ident,'error':{'code':-32602,'message':'Invalid parameters'}}
  if ident is None:return None
  try:
   if method=='initialize':result={'protocolVersion':'2024-11-05','capabilities':{'tools':{}},'serverInfo':{'name':'dot-companion','version':'0.1.0a7'}}
   elif method=='ping':result={}
   elif method=='tools/list':result={'tools':TOOL_LIST}
   elif method=='tools/call':
    try: result={'content':[{'type':'text','text':json.dumps(await self.call(params['name'],params.get('arguments',{})),ensure_ascii=False)}]}
    except (ValueError,KeyError,TypeError,aiohttp.ClientError,asyncio.TimeoutError) as e:result={'isError':True,'content':[{'type':'text','text':str(e).replace(self.token,'[redacted]')}]}
   else:return {'jsonrpc':'2.0','id':ident,'error':{'code':-32601,'message':'Method not found'}}
   return {'jsonrpc':'2.0','id':ident,'result':result}
  except (ValueError,KeyError,TypeError):return {'jsonrpc':'2.0','id':ident,'error':{'code':-32602,'message':'Invalid parameters'}}

async def serve(args):
 bridge=Bridge(args.home,args.port)
 while True:
  line=await asyncio.to_thread(sys.stdin.readline,1024*1024+1)
  if not line:break
  try:
   if len(line)>1024*1024:raise ValueError('Request too large')
   response=await bridge.request(json.loads(line))
  except (ValueError,TypeError):response={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Invalid request'}}
  if response is not None:print(json.dumps(response,ensure_ascii=False),flush=True)

def main():
 p=argparse.ArgumentParser(description='Dot Companion stdio tool server');p.add_argument('--home',default=str(Path.home()/'.dot-companion'));p.add_argument('--port',type=int,default=8734)
 asyncio.run(serve(p.parse_args()))
if __name__=='__main__':main()
