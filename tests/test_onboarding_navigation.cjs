const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const overlay={hidden:false,dataset:{step:'name'}},aside={inert:true},main={inert:true},classes=new Set(['introducing']);
const nodes={'#onboarding':overlay,aside,main,'#intro-close':{},'#modal':{close(){}}};
const calls=[];
const context=vm.createContext({
 $:selector=>nodes[selector],state:{config:{onboarding_complete:false}},
 matchMedia:()=>({matches:true}),localStorage:{getItem:()=>null},window:{dotCompanionReady:Promise.resolve()},
 document:{body:{classList:{toggle(name,on){on?classes.add(name):classes.delete(name)}}}},
 api:async()=>{calls.push('api');return{id:'companion'}},refresh:async()=>{},selectRoom:async()=>calls.push('chat'),
 Set,Date,URL,Intl,
});
for(const name of ['onboarding','collections'])vm.runInContext(fs.readFileSync(require.resolve('../companion/static/'+name+'.js'),'utf8'),context);
vm.runInContext("const customizePages=new Set(['skills','connectors'])",context);
context.openCustomize=async page=>calls.push(page);context.openCollection=async page=>calls.push(page);
(async()=>{
 for(const page of ['skills','connectors','scheduled','artifacts','projects']){
  await context.window.dotDesktopNavigate(page);
  assert.equal(overlay.hidden,true);assert.equal(main.inert,false);assert.equal(aside.inert,false);
  assert.equal(classes.has('introducing'),false);assert.equal(calls.at(-1),page);
 }
 await context.window.dotDesktopNavigate('chat');
 assert.equal(overlay.hidden,false);assert.equal(main.inert,true);assert.equal(classes.has('introducing'),true);
 assert.equal(overlay.dataset.step,'name');assert.equal(context.state.config.onboarding_complete,false);
 assert.equal(calls.includes('api'),false);
 await context.window.dotDesktopNavigate('skills');
 context.state.config.onboarding_complete=true;overlay.dataset.step='ready';
 await context.window.dotDesktopNavigate('chat');assert.equal(overlay.hidden,false);assert.equal(overlay.dataset.step,'ready');
 vm.runInContext('introSuspended=false',context);overlay.hidden=true;
 await context.window.dotDesktopNavigate('chat');assert.equal(calls.at(-1),'chat');
 let starts=0;context.startOnboarding=()=>starts++;context.state.config.onboarding_complete=false;
 await context.window.dotDesktopNavigate('chat');assert.equal(starts,1);
 console.log('PASS: all sidebar pages escape onboarding, preserve its draft, resume setup and route completed chat');
})().catch(error=>{console.error(error);process.exitCode=1});
