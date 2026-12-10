const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../companion/static/app.js'), 'utf8');
function extract(start, end) { return source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start))); }
function context(values, code) { const result=vm.createContext(values); vm.runInContext(code,result); return result; }

async function checkDraft(mode) {
  let release;
  const request = new Promise(resolve => { release=resolve; });
  const input={value:'First message'}, drafts=new Map(), sent=[];
  const c=context({room:'conversation',replyTo:null,sending:false,replyDrafts:drafts,
    $:selector=>selector==='#input'?input:{value:'chosen-model'},crypto:{randomUUID:()=> 'test-request'},
    renderControls(){},resizeComposer(){},refresh:async()=>{},renderHistory:async()=>{},
    api:async(path,payload)=>{sent.push(payload);await request;}
  },extract('async function send(){', "$('#composer').onsubmit"));
  const pending=c.send();
  if(mode==='edited') input.value='Next message';
  if(mode==='reply-switch'){drafts.set('main','First message');c.replyTo={id:42};input.value='Reply draft';}
  if(mode==='reply-switch-edited'){drafts.set('main','Edited main draft');c.replyTo={id:42};input.value='Reply draft';}
  release(); await pending;
  assert.equal(sent[0].prompt,'First message');
  assert.equal(sent[0].model,'chosen-model');
  assert.equal(input.value,mode==='unchanged'?'':mode==='edited'?'Next message':'Reply draft');
  assert.equal(drafts.has('main'),mode==='reply-switch-edited');
}

class Node {
  constructor(tag,text,cls){this.tag=tag;this.textContent=text;this.className=cls;this.children=[];this.hidden=false;this.dataset={};this.isConnected=true;}
  append(...nodes){for(const node of nodes)if(node&&typeof node==='object')node.parent=this;this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  setAttribute(name,value){this[name]=value;}
  querySelector(){return {hidden:false};}
  closest(tag){let node=this;while(node&&node.tag!==tag)node=node.parent;return node;}
}
function flatten(node){return [node,...node.children.flatMap(flatten)];}
function checkReplyAttachments(){
  const roots=new Map([['#reply-preview',new Node('div')],['#input',{selectionStart:0,selectionEnd:0}],['#composer-area',new Node('footer')],['#conversation',new Node('main')]]);
  const root={id:1,body:JSON.stringify({role:'assistant',content:'What would you like?'})};
  const tool=(id,tool_name,result)=>({id,reply_to:1,tool_name,body:JSON.stringify({role:'tool',content:JSON.stringify(result)})});
  const c=context({state:{},replyTo:{id:1},historyCache:[root,
    {id:2,reply_to:1,body:JSON.stringify({role:'assistant',content:'Here they are.'})},
    tool(3,'image_search',{images:[{url:'/api/images/'+ 'a'.repeat(32)}]}),
    tool(4,'write_file',{output:{id:'file',name:'guide.md'}}),
    tool(5,'browser',{artifact:'/capture.png'}),
    tool(6,'computer',{artifact:'/private-desktop.png'})],
    $:selector=>roots.get(selector),document:{activeElement:null},el:(...args)=>new Node(...args),button:(text)=>new Node('button',text),
    restoreComposer(){},clearReply(){},activeTask:()=>null,messageRow:(text)=>new Node('message',text),
    imageGallery:images=>new Node('gallery',images[0].url),outputLink:file=>new Node('output',file.name),
    screenArtifact:result=>result?.artifact?result:null,artifactImage:result=>new Node('capture',result.artifact)
  },extract('function renderReply(){','async function clearReply(')+extract('function appendMessageAttachments(','function imageGallery('));
  c.renderReply();
  const rendered=flatten(roots.get('#conversation'));
  assert.deepEqual(rendered.filter(n=>['message','gallery','output','capture'].includes(n.tag)).map(n=>n.tag),['message','message','gallery','output','capture']);
  assert.ok(rendered.some(n=>n.textContent==='guide.md'));
  assert.ok(!rendered.some(n=>n.textContent==='/private-desktop.png'));
}

async function checkSchedule(resumeIntent){
  const job={id:'reminder',room:'room',kind:'reminder',prompt:'Stretch',due:1,enabled:0,interval:0};
  const calls=[];let modal;
  const c=context({state:{schedules:[job],schedule_runs:[]},Date,Number,Math,
    el:(...args)=>new Node(...args),button:(text,run)=>{const n=new Node('button',text);n.run=run;return n;},
    field:(form,label,name,value)=>{form.values||={};form.values[name]=value;const wrapper=new Node('label'),input=new Node('input');wrapper.append(input);form.append(wrapper);return input;},
    FormData:class{constructor(form){return Object.entries({...form.values,due:'2099-01-01T10:00',interval:'0'});}},
    scheduleCompleted:()=>false,scheduleLabel:()=> 'Paused',showSchedules(){},showTask(){},$:()=>({open:true}),
    showModal:(title,nodes)=>{modal=nodes[0];},refresh:async()=>{},toast:error=>{throw Error(error);},
    api:async(path,data)=>{calls.push(path);if(path.endsWith('/resume'))job.enabled=1;return job;}
  },extract('function showSchedule(', 'function outputLink('));
  c.showSchedule(job);
  await flatten(modal).find(n=>n.tag==='button'&&n.textContent===(resumeIntent?'Resume':'Edit')).run();
  const form=flatten(modal).find(n=>n.tag==='form');
  await form.onsubmit({preventDefault(){}});
  assert.deepEqual(calls,resumeIntent?['schedules/reminder/edit','schedules/reminder/resume']:['schedules/reminder/edit']);
  assert.equal(job.enabled,resumeIntent?1:0);
}

async function checkConnectionDialog(mode,telegram=true){
  let release, entered, body;const gate=new Promise(resolve=>release=resolve), ready=new Promise(resolve=>entered=resolve);
  const calls=[],dialogs=[],modal={open:true};
  const c=context({state:{config:{name:'Dot'}},Object,window:{},setTimeout(){},Date,Number,Math,
    el:(...args)=>{const n=new Node(...args);n.insertBefore=(child)=>n.children.unshift(child);n.focus=()=>{};n.querySelectorAll=()=>flatten(n).filter(x=>x.tag==='button');return n;},
    button:text=>new Node('button',text),settingIcon:()=>new Node('icon'),
    field:(form,label,name,value)=>{const input=new Node('input');input.value=value||'fixture';input.focus=()=>{};form.append(input);return input;},
    $:()=>modal,refresh:async()=>{},settingsDialog:(title,nodes)=>{dialogs.push(title);body=nodes[0];},
    api:async(path)=>{calls.push(path);if((mode==='closed-before-save'&&path==='settings')||(mode!=='closed-before-save'&&path!=='settings')){entered();await gate;}return {command:'/start fixture',url:'https://accounts.google.com/fixture'};}
  },fs.readFileSync(require.resolve('../companion/static/customize.js'),'utf8'));
  c.connectorMark=()=>new Node('icon');c.connectorItems=()=>[{id:'telegram',name:'Telegram'},{id:'gmail',name:'Gmail'}];
  if(telegram)c.telegramTokenStep();else c.gmailClientStep();
  const original=body,form=flatten(body).find(n=>n.tag==='form');
  const pending=form.onsubmit({preventDefault(){}});await ready;
  if(mode==='closed-before-save'||mode==='closed'){modal.open=false;original.isConnected=false;}
  if(mode==='replaced'){original.isConnected=false;dialogs.push('Unrelated dialog');}
  release();await pending;
  assert.equal(dialogs.length,mode==='replaced'||mode==='current'?2:1);
  assert.equal(calls.length,mode==='closed-before-save'?1:2);
  if(mode==='replaced')assert.equal(dialogs.at(-1),'Unrelated dialog');
  if(mode==='current')assert.equal(dialogs.at(-1),telegram?'Pair your account':'Sign in with Google');
}
async function checkTaskNavigation(){
 let reads=0,pages=0,controls=0;
 const c=context({room:'room',page:'settings',eventCursor:0,source:null,profileOpen:false,live:new Map(),state:{tasks:[{id:'task',status:'running'}]},
  EventSource:class{},api:async()=>{reads++;return {tasks:[{id:'task',status:'done'}]};},
  renderNav(){},renderRequests(){},renderControls(){controls++;},renderPage(){pages++;},renderProfile(){},renderDesktopStatus(){},
 },extract('async function refresh(', 'function renderNav(')+extract('function connectEvents(){','window.dotCompanionReady='));
 c.connectEvents();
 await c.source.onmessage({data:JSON.stringify({seq:1,room:'room',task:'task',kind:'assistant.delta',data:{text:'Hello'}})});
 assert.equal(reads,0);assert.equal(pages,0);
 await c.source.onmessage({data:JSON.stringify({seq:2,room:'room',task:'task',kind:'task.status',data:{status:'done'}})});
 assert.equal(reads,1);assert.equal(pages,0);assert.equal(controls,1);assert.equal(c.state.tasks[0].status,'done');
 const node={hidden:false};let refreshes=0,renders=0;
 const nav=context({window:{},room:'room',page:'settings',historyCache:[],olderCursor:null,historyRoomRendered:null,
  clearReply:async()=>{},localStorage:{setItem(){}},closeMenus(){},document:{body:{classList:{remove(){}}}},$:()=>node,
  refresh:async()=>{refreshes++;},renderHistory:async()=>{assert.equal(refreshes,1);renders++;},renderRequests(){},renderControls(){},
 },extract('async function selectRoom(', 'function richMessage('));
 await nav.selectRoom('room');assert.equal(refreshes,1);assert.equal(renders,1);assert.equal(nav.page,'chat');
}
async function checkSettingsCompletion(mode){
 let form,release,closes=0;const gate=new Promise(resolve=>release=resolve),modal={open:true,close(){closes++;this.open=false;}};
 const refreshes=[];
 const c=context({state:{config:{instructions:'Saved'}},document:{activeElement:null},Object,
  el:(...args)=>new Node(...args),button:text=>new Node('button',text),
  field:(form,label,name,value)=>{const input=new Node('input');form.append(input);return input;},
  FormData:class{constructor(){return [['instructions','Edited']];}},$:()=>modal,
  settingsDialog:(title,nodes)=>{form=nodes[0];},api:()=>gate,refresh:async options=>{refreshes.push(options);},loadModels:async()=>{},
 },extract('function editSettings(', 'function showSearchProvider('));
 c.editSettings('Instructions',[{label:'Instructions',name:'instructions'}]);
 const pending=form.onsubmit({preventDefault(){}});
 if(mode!=='current'){form.isConnected=false;if(mode==='closed')modal.open=false;}
 release({ok:true});await pending;
 assert.equal(closes,mode==='current'?1:0);assert.equal(refreshes[0].preservePage,mode!=='current');
}
async function checkScheduleCompletion(mode){
 let modalBody,release,shows=0;const gate=new Promise(resolve=>release=resolve),modal={open:true};
 const job={id:'reminder',room:'room',kind:'reminder',prompt:'Stretch',due:1,enabled:0,interval:0};
 const c=context({state:{schedules:[job],schedule_runs:[]},Date,Number,Math,
  el:(...args)=>new Node(...args),button:(text,run)=>{const n=new Node('button',text);n.run=run;return n;},
  field:(form,label,name,value)=>{form.values||={};form.values[name]=value;const wrapper=new Node('label'),input=new Node('input');wrapper.append(input);form.append(wrapper);return input;},
  FormData:class{constructor(form){return Object.entries({...form.values,due:'2099-01-01T10:00',interval:'0'});}},
  scheduleCompleted:()=>false,scheduleLabel:()=> 'Paused',showSchedules(){},showTask(){},$:()=>modal,
  showModal:(title,nodes)=>{modalBody=nodes[0];shows++;},refresh:async()=>{},toast:error=>{throw Error(error);},api:()=>gate,
 },extract('function showSchedule(', 'function outputLink('));
 c.showSchedule(job,true);const form=flatten(modalBody).find(n=>n.tag==='form');
 const pending=form.onsubmit({preventDefault(){}});
 if(mode!=='current'){modalBody.isConnected=false;if(mode==='closed')modal.open=false;}
 release(job);await pending;assert.equal(shows,mode==='current'?2:1);
}
async function checkSearchRemovalKeepsDraft(){
 let release,remove,editCalls=0;const gate=new Promise(resolve=>release=resolve);
 const key={value:'new-unsaved-key',placeholder:'Keep saved key',focus(){}},url={value:'https://search.example/unsaved'};
 const form={isConnected:true,querySelector:selector=>selector==='[name=search_key]'?key:{prepend(node){remove=node;}}};
 const c=context({state:{config:{search_key_saved:true}},document:{activeElement:null},
  editSettings(){editCalls++;},$:selector=>selector==='#modal-body .settings-editor'?form:{open:true},
  button:(text,run)=>({run,removed:false,remove(){this.removed=true;}}),api:()=>gate,
  refresh:async()=>{c.state.config.search_key_saved=false;}
 },extract('function showSearchProvider(){','function showConnection(kind){'));
 c.showSearchProvider();const pending=remove.run();url.value='https://search.example/edited-while-removing';release({ok:true});await pending;
 assert.equal(editCalls,1);assert.equal(url.value,'https://search.example/edited-while-removing');
 assert.equal(key.value,'new-unsaved-key');assert.equal(key.placeholder,'Paste your key');assert.equal(remove.removed,true);
}
async function checkProviderCompletion(mode){
 const provider=fs.readFileSync(require.resolve('../companion/static/providers.js'),'utf8');
 let release,saved=0;const gate=new Promise(resolve=>release=resolve),form={isConnected:true};
 const c=context({form,save:{},find:{},error:{},key:{value:'temporary'},values:()=>({model:'model'}),
  api:()=>gate,refresh:async()=>{},onSave:async()=>{saved++;}
 },provider.slice(provider.indexOf('form.onsubmit=async'),provider.indexOf('return form;')));
 const pending=form.onsubmit({preventDefault(){}});if(mode==='replaced')form.isConnected=false;
 release({ok:true});await pending;assert.equal(saved,mode==='current'?1:0);
}
function checkAppearanceValidation(){
 const name={value:' ',attrs:{},setAttribute(key,value){this.attrs[key]=value;}},error={};
 const c=context({name,error},extract('const validateName=()=>','name.oninput=')+'globalThis.validateName=validateName;');
 assert.equal(c.validateName(),false);assert.equal(name.attrs['aria-invalid'],'true');assert.equal(error.hidden,false);
 name.value='Mochi';assert.equal(c.validateName(),true);assert.equal(name.attrs['aria-invalid'],'false');assert.equal(error.hidden,true);
}

async function checkCalendarWeekdayChoices(){
 let body,payload;
 const job={id:'calendar',room:'room',kind:'reminder',prompt:'Review',due:Date.now()/1000+3600,enabled:1,interval:0,recurrence:{frequency:'weekly',timezone:'Europe/Warsaw',time:'09:00',weekdays:[0,4]}};
 const c=context({state:{schedules:[job],schedule_runs:[]},Date,Number,Math,
  el:(...args)=>new Node(...args),button:(text,run)=>{const n=new Node('button',text);n.run=run;return n;},
  field:(form,label,name,value)=>{form.values||={};form.values[name]=value;const wrapper=new Node('label'),input=new Node('input');wrapper.append(input);form.append(wrapper);return input;},
  FormData:class{constructor(form){return Object.entries({...form.values,catch_up:'skip',grace_seconds:'120'});}},
  scheduleCompleted:()=>false,scheduleLabel:()=> 'Weekly',showSchedules(){},showTask(){},$:()=>({open:true}),
  showModal:(title,nodes)=>{body=nodes[0];},refresh:async()=>{},toast:error=>{throw Error(error);},api:async(path,data)=>{payload=data;return job;},
 },extract('function showSchedule(', 'function outputLink('));
 c.showSchedule(job,true);
 const nodes=flatten(body),form=nodes.find(n=>n.tag==='form'),days=nodes.filter(n=>n['aria-pressed']!==undefined);
 assert.equal(days.length,7);assert.equal(days[0]['aria-label'],'Monday');assert.equal(days[0]['aria-pressed'],'true');assert.equal(days[1]['aria-pressed'],'false');
 await days[0].run();await days[1].run();
 assert.equal(days[0]['aria-pressed'],'false');assert.equal(days[1]['aria-pressed'],'true');
 await form.onsubmit({preventDefault(){}});
 assert.deepEqual(Array.from(payload.recurrence.weekdays),[1,4]);assert.equal(payload.recurrence.timezone,'Europe/Warsaw');assert.equal(payload.catch_up,'skip');
}

function checkOutputLinkText(){
 const c=context({el:(...args)=>new Node(...args),document:{createTextNode:text=>new Node('text',text)},parseMarkdownTable:()=>null},extract('function richMessage(', 'async function renderHistory('));
 const id='a'.repeat(32),label='[weekend.txt](/api/outputs/'+id+')';
 const reply=flatten(c.richMessage('Created '+label+' for you.','assistant'));
 assert.equal(reply.filter(n=>n.tag==='text').map(n=>n.textContent).join(''),'Created weekend.txt for you.');
 const raw=c.richMessage(label,'user');assert.equal(raw.textContent,label);
 const code=flatten(c.richMessage('```\n'+label+'\n```','assistant')).find(n=>n.tag==='code');assert.equal(code.textContent,label+'\n');
 const hostile=flatten(c.richMessage('[file](javascript:alert(1)) [file](/api/outputs/../../settings)','assistant'));
 assert.equal(hostile.filter(n=>n.tag==='a').length,0);
 const external=flatten(c.richMessage('[Source](https://example.com)','assistant')).find(n=>n.tag==='a');assert.equal(external.href,'https://example.com');
}

(async()=>{
  for(const mode of ['unchanged','edited','reply-switch','reply-switch-edited']) await checkDraft(mode);
  checkReplyAttachments();checkOutputLinkText();
  await checkSchedule(true);await checkSchedule(false);await checkCalendarWeekdayChoices();
  for(const mode of ['closed-before-save','closed','replaced','current']) await checkConnectionDialog(mode);
  await checkConnectionDialog('current',false);checkAppearanceValidation();
  await checkSearchRemovalKeepsDraft();await checkProviderCompletion('current');await checkProviderCompletion('replaced');
  await checkTaskNavigation();for(const mode of ['current','closed','replaced']){await checkSettingsCompletion(mode);await checkScheduleCompletion(mode);}
  console.log('Interaction regressions: pending sends preserve new drafts, replies retain media, overdue Resume activates the saved reminder without activating ordinary edits; late connection responses leave closed/replaced dialogs alone; blank names get inline errors; task completion refreshes across navigation without resetting settings, and late editors preserve replacement dialogs and clearing a saved search key preserves unsaved fields.');
})().catch(error=>{console.error(error);process.exitCode=1;});
