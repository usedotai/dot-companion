const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../companion/static/platform.js'),'utf8');
const code=source.slice(source.indexOf('function platformEditor('),source.indexOf('function showCodingAgent('));
(async()=>{
 for(const mode of ['current','closed','replaced','late-error']){
  let form,release,reject,closes=0;const promise=new Promise((a,b)=>{release=a;reject=b});
  const modal={open:true,close(){this.open=false;closes++}},refreshes=[];
  const context=vm.createContext({el:()=>({append(){},setAttribute(){},isConnected:true}),
   $:()=>modal,api:()=>promise,refresh:async options=>refreshes.push(options),
   settingsDialog:(title,nodes)=>form=nodes[0]});vm.runInContext(code,context);
  context.platformEditor('Fixture',()=>()=>({model:'fixture'}));
  const pending=form.onsubmit({preventDefault(){}});
  if(mode==='closed')modal.open=false;
  if(mode==='replaced'||mode==='late-error')form.isConnected=false;
  if(mode==='late-error')reject(Error('Late error'));else release({});
  await pending;
  assert.equal(closes,mode==='current'?1:0,mode);
  if(mode!=='late-error')assert.equal(refreshes[0].preservePage,mode!=='current');
 }
 console.log('Platform settings: late saves and failures preserve replacement dialogs.');
})().catch(error=>{console.error(error);process.exitCode=1});

{
 const execution=source.slice(source.indexOf('function showExecution('),source.indexOf('function showVoice('));
 let mode,network,networkField={hidden:false},imageField={hidden:false},info;
 const context=vm.createContext({state:{config:{}},
  platformEditor:(title,build)=>build({append(){}}),
  choiceField:(form,label,name,value)=>{const input={value,parentElement:{hidden:false},closest:()=>networkField};if(name==='command_sandbox')mode=input;else network=input;return input;},
  field:()=>({parentElement:imageField}),el:()=>info={hidden:false}});
 vm.runInContext(execution,context);context.showExecution();
 assert.equal(networkField.hidden,true);
 // The custom dropdown inserts a wrapper after initial render.
 network.parentElement={hidden:false};mode.value='docker';mode.onchange();
 assert.equal(networkField.hidden,false);assert.equal(imageField.hidden,false);assert.equal(info.hidden,false);
 mode.value='host';mode.onchange();assert.equal(networkField.hidden,true);
 console.log('Command settings: network row survives custom-select wrapping.');
}
