const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../companion/static/providers.js'),'utf8');
const code=source.slice(source.indexOf('function showProviderProfiles()'));
(async()=>{
 for(const mode of ['current','closed','replaced','late-error']){
  let body,resolve,reject,calls=0;const controls=[],refreshes=[];
  const pending=new Promise((yes,no)=>{resolve=yes;reject=no});
  const modal={open:true},node=()=>({children:[],isConnected:true,append(...children){this.children.push(...children)},setAttribute(){}});
  const context=vm.createContext({el:node,field:()=>node(),button:(label,click)=>{const n=node();n.label=label;n.onclick=click;controls.push(n);return n;},state:{config:{model_profiles:[{id:'one',name:'Local',model:'test',active:false}]}},
   $:()=>modal,api:()=>pending,refresh:async opts=>refreshes.push(opts),loadModels:async()=>{},showModelProvider(){},
   settingsDialog:(title,children)=>{body=children[0];calls++;}});
  vm.runInContext(code,context);context.showProviderProfiles();
  const task=controls.find(c=>c.label==='Use').onclick();
  if(mode==='closed')modal.open=false;
  if(mode==='replaced'||mode==='late-error')body.isConnected=false;
  if(mode==='late-error')reject(Error('Late error'));else resolve({});
  await task;
  assert.equal(calls,mode==='current'?2:1,mode);
  if(mode!=='late-error')assert.equal(refreshes[0].preservePage,mode!=='current');
 }
 console.log('Saved connections preserve closed and replacement dialogs during async changes.');
})().catch(error=>{console.error(error);process.exitCode=1});
