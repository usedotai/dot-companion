const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../companion/static/app.js'),'utf8');
const start=source.indexOf('async function steerCurrent(){');
const code=source.slice(start,source.indexOf('\n}\n',start)+3);
(async()=>{
 for(const edited of [false,true]){
  let release,calls=0;const gate=new Promise(r=>release=r),input={value:'Shorten this'},drafts=new Map();
  const c=vm.createContext({steering:false,replyTo:null,replyDrafts:drafts,$:()=>input,activeTask:()=>({id:'task'}),renderControls(){},resizeComposer(){},toast(){},api:async()=>{calls++;await gate}});
  vm.runInContext(code,c);const run=c.steerCurrent();await c.steerCurrent();assert.equal(calls,1);
  if(edited)input.value='My next message';release();await run;
  assert.equal(input.value,edited?'My next message':'');assert.equal(c.steering,false);
 }
 console.log('Steering: duplicate submits blocked; newly typed drafts preserved.');
})().catch(error=>{console.error(error);process.exitCode=1});
