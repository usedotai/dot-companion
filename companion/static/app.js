const $ = s => document.querySelector(s);
const el = (tag, text, cls) => {const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
let state={},room=null,page='chat',source,live=new Map(),eventCursor=0,modelCache=[],historyRender=0,replyTo=null,sending=false,steering=false;
const replyDrafts=new Map();
let profileOpen=false,historyCache=[],historyRoomRendered=null,olderCursor=null,loadingOlder=false;
async function api(path,body,method){const r=await fetch('/api/'+path,{method:method||(body?'POST':'GET'),headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});let d;try{d=await r.json()}catch{throw Error(await Promise.resolve(r.status===401?'Open the local launch link to unlock Companion.':'Request failed'))}if(!r.ok)throw Error(d.error||'Request failed');return d}
function toast(text){$('#toast').textContent=text;$('#toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').hidden=true,6000)}
function button(text,run,cls){const b=el('button',text,cls);b.type='button';b.onclick=()=>Promise.resolve().then(run).catch(e=>toast(e.message));return b}
async function refresh({preservePage=false}={}){state=await api('state');renderNav();renderRequests();renderControls();if(page!=='chat'&&!preservePage)renderPage();if(profileOpen)renderProfile();renderDesktopStatus()}

function renderNav(){const r=(state.rooms||[]).find(x=>x.id===room);$('#room-title').textContent=state.config?.name||'Dot';$('#project-name').textContent='Workspace';$('#connection').textContent=state.config?.connected?'':'Connect your key';const name=state.config?.name||'Dot';$('#companion-name').textContent=name;$('#welcome-title').textContent='Hi. I’m '+name+'.';$('#header-name').textContent=name;$('#profile-toggle').setAttribute('aria-label','Open '+name+'’s profile');$('#input').placeholder='Send a message';document.body.dataset.appearance=state.config?.appearance||'coral';for(const avatar of document.querySelectorAll('#profile-toggle .dot-ring,#home .dot-ring'))restoreAvatar(avatar);}
async function openCompanion(){const d=await api('companion',{});await refresh();await selectRoom(d.id)}

function activeTask(){return state.tasks?.find(t=>t.room===room&&['running','waiting'].includes(t.status))}
function desktopTaskRunning(task){return state.desktop?.jobs?.some(j=>j.task===task&&['queued','running','waiting'].includes(j.status))}
function renderControls(){const t=activeTask();$('#stop').hidden=!t;$('#steer').hidden=!t;$('#steer').disabled=steering||!$('#input').value.trim();$('#send').title=t?'Queue message':'Send message';$('#send').disabled=sending||!$('#input').value.trim();const q=(state.tasks||[]).filter(t=>t.room===room&&t.status==='queued');$('#queue').textContent=q.length?`${q.length} message${q.length>1?'s':''} queued`:''}
async function selectRoom(id,{isCurrent=()=>true}={}){await clearReply(false);if(!isCurrent())return;if(room!==id){historyCache=[];olderCursor=null;historyRoomRendered=null}room=id;window.dotCollectionCleanup?.();page='chat';localStorage.setItem('companion-room',id||'');closeMenus();document.body.classList.remove('in-page','in-collection');$('#page').hidden=true;$('#chat').hidden=false;$('#composer-area').hidden=false;document.body.classList.remove('sidebar-open');await refresh();await renderHistory();renderRequests();renderControls()}
function richMessage(text,role){const box=el('div',undefined,'message '+role);if(role==='user'){const match=text.match(/^Replying to ([^\n]+):\n((?:>[^\n]*\n)+)\n([\s\S]*)$/);if(match){const quote=el('blockquote');quote.append(el('strong',match[1]),richMessage(match[2].replace(/^> ?/gm,'').trim(),'assistant'));box.append(quote,el('span',match[3]));}else box.textContent=text;return box}let code=null,list=null;const inline=(node,line)=>{line=line.replace(/\[([^\]]+)\]\(\/api\/outputs\/[a-f0-9]{32}\)/g,'$1');for(const part of line.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*|\[[^\]]+\]\(https?:\/\/[^\s)]+\))/g)){if(part.startsWith('**')&&part.endsWith('**'))node.append(el('strong',part.slice(2,-2)));else if(part.startsWith('`')&&part.endsWith('`'))node.append(el('code',part.slice(1,-1)));else if(part.startsWith('*')&&part.endsWith('*'))node.append(el('em',part.slice(1,-1)));else if(/^\[[^\]]+\]\(https?:\/\//.test(part)){const m=part.match(/^\[([^\]]+)\]\(([^)]+)\)$/),a=el('a',m[1]);a.href=m[2];a.target='_blank';a.rel='noopener noreferrer';node.append(a)}else node.append(document.createTextNode(part))}};const lines=text.split('\n');for(let lineIndex=0;lineIndex<lines.length;lineIndex++){const line=lines[lineIndex];if(line.startsWith('```')){if(code)code=null;else{const pre=el('pre');code=el('code','');pre.append(code);box.append(pre)}list=null;continue}if(code){code.textContent+=line+'\n';continue}const table=parseMarkdownTable(lines,lineIndex);if(table){box.append(markdownTable(table,inline));lineIndex+=table.length-1;list=null;continue}if(/^\s*(?:---+|\*\*\*+)\s*$/.test(line)){box.append(el('hr'));list=null;continue}const item=line.match(/^(?:[-*]|\d+\.)\s+(.*)$/);if(item){if(!list){list=el(/^\d/.test(line)?'ol':'ul');box.append(list)}const li=el('li');inline(li,item[1]);list.append(li)}else{list=null;if(!line.trim())continue;const media=line.match(/^!?\[([^\]]*)\]\((\/api\/images\/[a-f0-9]{32})\)$/);if(media&&line.startsWith('!')){box.append(imageGallery([{url:media[2],title:media[1]}]));continue}const heading=line.match(/^#{1,4}\s+(.*)$/),p=el(heading?'h3':'p');inline(p,heading?heading[1]:line);box.append(p)}}return box}
async function renderHistory(){
 const generation=++historyRender,requestedRoom=room,box=$('#messages');
 if(!room){historyCache=[];box.replaceChildren();$('#welcome').hidden=false;return}
 const batch=await api(`rooms/${requestedRoom}/history?limit=80`);
 if(generation!==historyRender||room!==requestedRoom||page!=='chat')return;
 const merged=new Map(historyCache.map(m=>[m.id,m]));for(const m of batch.messages)merged.set(m.id,m);const history=[...merged.values()].sort((a,b)=>a.id-b.id);if(!historyCache.length)olderCursor=batch.before;
 const chat=$('#chat'),nearBottom=chat.scrollHeight-chat.scrollTop-chat.clientHeight<100;
 const picker=document.querySelector('.reaction-picker'),pickerMessage=picker?.closest('[data-message-id]')?.dataset.messageId,pickerInReply=!!picker?.closest('.reply-thread'),pickerFocus=picker?.contains(document.activeElement)?document.activeElement.textContent:null;
 const composerFocused=document.activeElement===$('#input'),composerSelection=[$('#input').selectionStart,$('#input').selectionEnd];restoreComposer();box.replaceChildren();live.clear();historyCache=history;$('#welcome').hidden=history.length>0;
 if(olderCursor!==null){const older=button(loadingOlder?'Loading…':'Earlier messages',loadEarlier,'older-messages');older.disabled=loadingOlder;box.append(older)}
 let lastRole=null,lastDay=null,lastTime=null;const questionCalls=new Set();
 for(const m of history){
  const b=JSON.parse(m.body);if(b.role==='user'&&(m.introduction||(state.schedule_runs||[]).some(run=>run.task===m.task)))continue;
  if(['user','assistant'].includes(b.role)&&b.content&&!m.activity_only){
   const date=new Date(m.created*1000),day=date.toDateString();
   if(day!==lastDay||lastTime!==null&&m.created-lastTime>1800){box.append(el('div',dateLabel(date),'date-separator'));lastDay=day;lastRole=null}lastTime=m.created;
   const row=messageRow(b.content,b.role,m.id,m.reactions||[]);
   if(!m.reply_to&&history.some(child=>Number(child.reply_to)===m.id)){const replies=button('View replies',()=>openReply(m.id),'view-replies');row.querySelector('.message-wrap').append(replies)}row.classList.toggle('grouped',lastRole===b.role);row.title=date.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});box.append(row);lastRole=b.role;
  }
  if(b.tool_calls?.some(c=>c.function.name==='harness')){for(const job of state.desktop?.jobs||[]){if(job.task===m.task&&!box.querySelector(`[data-desktop-job="${job.id}"]`))box.append(desktopTaskCard(job));}}
  if(b.tool_calls){for(const c of b.tool_calls){if(c.function.name==='ask_user'){let args;try{args=JSON.parse(c.function.arguments)}catch{}if(args?.question){box.append(messageRow(args.question,'assistant',m.id+'-question'));questionCalls.add(c.id);lastRole='assistant'}}}}
  if(b.role==='tool'){let result;try{result=JSON.parse(b.content)}catch{}if(questionCalls.has(b.tool_call_id)&&result?.answer){box.append(messageRow(String(result.answer),'user',m.id+'-answer'));lastRole='user'}if(appendMessageAttachments(box,m,b))lastRole='assistant'}
 }
 for(const job of state.desktop?.jobs||[]){if(job.room===room&&['queued','running','waiting'].includes(job.status)&&!box.querySelector(`[data-desktop-job="${job.id}"]`))box.append(desktopTaskCard(job));}
 for(const t of state.tasks||[]){if(t.room===room&&['failed','paused'].includes(t.status)){const card=el('div',undefined,'request');card.append(el('p',t.error||'Paused'),button('Resume',async()=>{await api(`tasks/${t.id}/resume`,{});await refresh()}));box.append(card)}}
 for(const t of state.tasks||[]){if(t.room===room&&t.status==='queued'&&!history.some(m=>m.task===t.id)){box.append(messageRow(t.prompt,'user','queued-'+t.id));$('#welcome').hidden=true}}
 if(activeTask()&&activeTask().status!=='waiting'&&!desktopTaskRunning(activeTask().id))box.append(typingIndicator());
 if(!loadingOlder&&(nearBottom||historyRoomRendered!==room))chat.scrollTop=chat.scrollHeight;historyRoomRendered=room;
 renderReply();if(picker&&pickerMessage){const candidates=[...document.querySelectorAll('[data-message-id]')].filter(n=>n.dataset.messageId===pickerMessage);const target=candidates.find(n=>!!n.closest('.reply-thread')===pickerInReply);if(target){target.querySelector('.message-wrap')?.append(picker);if(pickerFocus)[...picker.children].find(n=>n.textContent===pickerFocus)?.focus({preventScroll:true})}}if(composerFocused){$('#input').focus({preventScroll:true});$('#input').setSelectionRange(...composerSelection)}if(profileOpen)renderProfile();renderRequests();
}
function dateLabel(date){const day=date.toDateString()===new Date().toDateString()?'Today':date.toLocaleDateString([],{month:'short',day:'numeric'});return day+' '+date.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})}
function messageRow(text,role,id,reactions=[]){
 const row=el('div',undefined,'message-row '+role),wrap=el('div',undefined,'message-wrap');
 row.dataset.messageId=id;wrap.append(richMessage(text,role));row.append(wrap);
 const actions=el('div',undefined,'message-actions');actions.setAttribute('aria-label','Message actions');
 const reply=button('',()=>openReply(Number(id)),'message-action');reply.hidden=!Number.isInteger(Number(id));reply.title='Reply';reply.setAttribute('aria-label','Reply to message');
 const react=button('',()=>showReactions(wrap,id),'message-action');react.title='React';react.setAttribute('aria-label','Choose a reaction');reply.append(uiIcon('reply'));react.append(uiIcon('react'));actions.append(react,reply);if(role==='assistant'&&state.config?.voice_enabled&&state.config?.voice_model){const speak=button('◖',()=>speakReply(text).catch(e=>toast(e.message)),'message-action');speak.setAttribute('aria-label','Read reply aloud');speak.title='Read aloud';actions.append(speak)}wrap.append(actions);
 if(Number.isInteger(Number(id))){const grouped=new Map();for(const r of reactions){const actors=grouped.get(r.emoji)||[];actors.push(r.actor);grouped.set(r.emoji,actors)}const badges=el('div',undefined,'reaction-badges');for(const [emoji,actors] of grouped)badges.append(reactionBadge(id,emoji,actors));wrap.append(badges)}else react.hidden=true;return row;
}
function reactionBadge(id,emoji,actors){const mine=actors.includes('user'),b=button(emoji+(actors.length>1?' '+actors.length:''),()=>setReaction(id,mine?null:emoji),'reaction-badge');b.setAttribute('aria-label',(mine?'Remove ':'Add ')+emoji+' reaction');b.setAttribute('aria-pressed',String(mine));b.title=actors.map(x=>x==='agent'?state.config.name:'You').join(' and ');return b}
async function setReaction(id,reaction){await api(`rooms/${room}/messages/${id}/reaction`,{emoji:reaction});document.querySelectorAll('.reaction-picker').forEach(x=>x.remove());await renderHistory()}
function showReactions(wrap,id){document.querySelectorAll('.reaction-picker').forEach(x=>x.remove());const picker=el('div',undefined,'reaction-picker');picker.setAttribute('role','group');picker.setAttribute('aria-label','Reactions');for(const emoji of ['❤️','👍','😂','😮','😢','🙏'])picker.append(button(emoji,()=>setReaction(id,emoji)));wrap.append(picker);picker.firstChild.focus()}
function restoreComposer(){const footer=$('#composer-area');if(footer.parentElement!==$('#conversation'))$('#conversation').append(footer)}
function rememberReplyDraft(){replyDrafts.set(replyTo?.id||'main',$('#input').value)}
async function openReply(id){
 const message=historyCache.find(m=>m.id===id);if(!message)return;
 const root=Number(message.reply_to)||id;
 if(replyTo?.id===root){$('#input').focus();return}
 rememberReplyDraft();replyTo={id:root};
 if(!historyCache.some(m=>m.id===root)){const rows=await api(`rooms/${room}/history`);historyCache=rows;}
 $('#input').value=replyDrafts.get(root)||'';await renderHistory();resizeComposer();
 $('#input').focus({preventScroll:true});
}
function renderReply(){
 $('#reply-preview').hidden=true;
 if(!replyTo)return;
 const root=historyCache.find(m=>m.id===replyTo.id);if(!root)return;
 const existing=$('#reply-thread'),oldContent=existing?.querySelector('.reply-thread-messages'),follow=!oldContent||oldContent.scrollHeight-oldContent.scrollTop-oldContent.clientHeight<60,oldTop=oldContent?.scrollTop||0,focused=document.activeElement===$('#input'),selection=[$('#input').selectionStart,$('#input').selectionEnd],thread=existing||el('section',undefined,'reply-thread');thread.id='reply-thread';thread.setAttribute('role','dialog');thread.setAttribute('aria-label','Replies');
 const footer=$('#composer-area');restoreComposer();thread.replaceChildren();
 const bar=el('div',undefined,'reply-thread-bar'),close=button('×',clearReply,'reply-close');close.setAttribute('aria-label','Close replies');bar.append(el('span','Replies'),close);thread.append(bar);
 const content=el('div',undefined,'reply-thread-messages');
 for(const row of [root,...historyCache.filter(m=>Number(m.reply_to)===root.id)]){
  const b=JSON.parse(row.body);
  if(['assistant','user'].includes(b.role)&&b.content&&!row.activity_only){const item=messageRow(b.content,b.role,row.id,row.reactions||[]);item.querySelector('[aria-label="Reply to message"]').hidden=true;content.append(item)}
  appendMessageAttachments(content,row,b);
 }
 const task=activeTask();if(task&&Number(task.reply_to)===root.id&&task.status!=='waiting')content.append(typingIndicator());
 thread.append(content,footer);if(!existing)$('#conversation').append(thread);content.scrollTop=follow?content.scrollHeight:oldTop;if(focused){$('#input').focus({preventScroll:true});$('#input').setSelectionRange(...selection)}
}
async function clearReply(restoreFocus=true){
 if(!replyTo){$('#reply-preview').hidden=true;return}
 const id=replyTo.id;rememberReplyDraft();replyTo=null;restoreComposer();$('#reply-thread')?.remove();$('#reply-preview').hidden=true;
 $('#input').value=replyDrafts.get('main')||'';resizeComposer();if(!restoreFocus)return;await renderHistory();
 const original=document.querySelector(`[data-message-id="${id}"]`);original?.scrollIntoView({block:'center',behavior:'instant'});original?.querySelector('[aria-label="Reply to message"]')?.focus({preventScroll:true});
}
function taskMessages(taskId){const task=state.tasks?.find(t=>t.id===taskId);return replyTo&&Number(task?.reply_to)===replyTo.id?$('#reply-thread .reply-thread-messages')||$('#messages'):$('#messages')}
function resizeComposer(){const input=$('#input');input.style.height='auto';input.style.height=Math.min(160,input.scrollHeight)+'px';renderControls()}


function appendMessageAttachments(container,message,body){
 if(body.role!=='tool')return false;
 let result;try{result=JSON.parse(body.content)}catch{return false}
 let added=false;
 if(result?.desktop_job&&!container.querySelector(`[data-desktop-job="${CSS.escape(result.desktop_job)}"]`)){container.append(desktopTaskCard({id:result.desktop_job,conversation:result.session_id,title:result.title||'Coding task',status:result.status||'review'}));added=true}
 if(result?.images?.length){container.append(imageGallery(result.images));added=true}
 if(result?.output){container.append(outputLink(result.output));added=true}
 if(result?.outputs?.length){for(const output of result.outputs)container.append(outputLink(output));added=true}
 if(!state.desktop?.connected&&message.tool_name==='harness'&&result?.text){const details=el('details',undefined,'tool coding-result');details.append(el('summary','Coding session'),el('pre',result.text));container.append(details);added=true;}
 if(message.tool_name!=='computer'&&screenArtifact(result)){container.append(artifactImage(screenArtifact(result)));added=true}
 return added;
}

function imageGallery(items){
 const images=items.filter(x=>/^\/api\/images\/[a-f0-9]{32}$/.test(x.url||''));
 const row=el('div',undefined,'message-row assistant image-result'),gallery=el('div',undefined,'image-gallery');
 gallery.setAttribute('aria-label','Image results');
 for(const [index,item] of images.entries()){
  const figure=el('figure',undefined,'photo-card'),open=button('',()=>openImageGallery(images,index),'photo-open');
  open.setAttribute('aria-label','Enlarge '+(item.title||'photo'));
  const img=el('img');img.alt=item.title||'Photo';img.decoding='async';img.referrerPolicy='no-referrer';
  open.classList.add('loading');img.onload=()=>{open.classList.remove('loading');if($('#chat').scrollHeight-$('#chat').scrollTop-$('#chat').clientHeight<320)$('#chat').scrollTop=$('#chat').scrollHeight};
  img.onerror=()=>{open.classList.remove('loading');open.classList.add('unavailable');open.replaceChildren(el('span','Preview unavailable'));open.disabled=true};
  img.src=item.url;open.append(img);figure.append(open);
  const caption=el('figcaption');caption.append(el('span',item.title||'Photo','photo-title'));
  const source=photoSource(item);if(source)caption.append(source);figure.append(caption);gallery.append(figure);
 }
 row.append(gallery);return row;
}
function photoSource(item){
 try{const u=new URL(item.source_url);if(!['http:','https:'].includes(u.protocol)||u.username||u.password)return null;const a=el('a',item.credit||u.hostname.replace(/^www\./,''),'photo-source');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a}catch{return null}
}
function openImageGallery(images,index){
 const previous=document.activeElement,dialog=el('dialog',undefined,'image-viewer');dialog.setAttribute('aria-label','Image preview');
 const close=button('×',()=>dialog.close(),'image-close');close.setAttribute('aria-label','Close image preview');
 const toolbar=el('div',undefined,'image-toolbar'),label=el('span','Image','image-viewer-label'),right=el('div',undefined,'image-toolbar-actions');
 const stage=el('div',undefined,'image-stage'),caption=el('div',undefined,'image-caption'),controls=el('div',undefined,'image-controls');
 let zoomed=false;const zoom=button('Fit',()=>{zoomed=!zoomed;stage.classList.toggle('zoomed',zoomed);zoom.textContent=zoomed?'100%':'Fit';zoom.setAttribute('aria-pressed',String(zoomed))});zoom.setAttribute('aria-label','Toggle actual image size');zoom.setAttribute('aria-pressed','false');
 const download=el('a','↓','image-download');download.setAttribute('aria-label','Download image');download.title='Download image';
 right.append(zoom,download,close);toolbar.append(label,right);
 const prev=button('‹',()=>show(index-1)),next=button('›',()=>show(index+1)),position=el('span');prev.setAttribute('aria-label','Previous image');next.setAttribute('aria-label','Next image');controls.append(prev,position,next);
 function show(value){index=(value+images.length)%images.length;const item=images[index],img=el('img');img.src=item.url;img.alt=item.title||'Photo';img.referrerPolicy='no-referrer';stage.replaceChildren(img);caption.replaceChildren(el('span',item.title||'Photo'));const source=photoSource(item);if(source)caption.append(source);position.textContent=(index+1)+' / '+images.length;controls.hidden=images.length<2;download.href=item.url;download.download=(item.title||'photo').replace(/[^a-z0-9 _-]/gi,'').slice(0,80)||'photo'}
 dialog.append(toolbar,stage,caption,controls);document.body.append(dialog);show(index);dialog.showModal();close.focus();
 dialog.onkeydown=e=>{if(e.key==='ArrowRight'){e.preventDefault();show(index+1)}if(e.key==='ArrowLeft'){e.preventDefault();show(index-1)}};
 stage.onclick=e=>{if(e.target===stage)dialog.close()};dialog.onclose=()=>{dialog.remove();previous?.focus()};
}

function screenArtifact(result){return result?.observation?.artifact?result.observation:result?.artifact?result:null}
function artifactImage(result){
 const image=el('img');image.src=result.artifact;image.className='artifact';image.alt='Screen capture';
 const width=Number(result.image_width)||240,height=Number(result.image_height)||160;
 const scale=Math.min(240/width,260/height,1);image.width=Math.round(width*scale);image.height=Math.round(height*scale);
 return image;
}
function addTool(box,name,detail,result=null){if(name==='react')return;const labels={conversation_search:'Search earlier messages',conversation_read:'Read an earlier message',web_fetch:'Read a webpage',web_search:'Search the web',image_search:'Find pictures',show_images:'Show pictures',list_files:'Browse files',read_file:'Read a file',write_file:'Save a file',patch_file:'Edit a file',undo_file:'Restore a file',process:'Manage a process',run_command:'Run a command',schedule:'Schedule a task',remind:'Set a reminder',update_schedule:'Update a reminder',memory_search:'Recall a memory',memory_save:'Save a memory',delegate:'Delegate a task',browser:'Use the browser',computer:'Use the computer',gmail_search:'Search mail',gmail_read:'Read mail',gmail_send:'Send mail',harness:'Work with a coding agent',skill_list:'Find a skill',skill_read:'Read a skill',skill_save:'Save a workflow',plan_read:'Read the task plan',plan_write:'Update the task plan',harness_sessions:'Find a coding session'};let parsed;try{parsed=typeof result==='string'?JSON.parse(result):result}catch{}const d=el('details',undefined,'tool');d.append(el('summary',(labels[name]||name.replaceAll('_',' '))+(parsed?.error?' · Unsuccessful':'')));const body=el('div',undefined,'tool-detail');body.append(el('pre',typeof detail==='string'?detail:JSON.stringify(detail,null,2)));if(result!==null)body.append(el('pre',typeof result==='string'?result:JSON.stringify(result,null,2)));if(screenArtifact(parsed))body.append(artifactImage(screenArtifact(parsed)));d.append(body);box.append(d);return d}
let requestRenderKey='';
function computerTarget(args, scope){
 if(scope?.label)return scope.label;
 const p=args.parameters||{};
 for(const m of [...historyCache].reverse()){
  let b,r;try{b=JSON.parse(m.body);r=b.role==='tool'?JSON.parse(b.content):null}catch{}
  const app=p.expected_pid?(r?.foreground?.pid===p.expected_pid?r.foreground:r?.opened?.pid===p.expected_pid?r.opened:null):null;
  if(app?.name)return app.name;
 }
 return p.bundle_id||'the selected app';
}
function computerRequest(card,body,choices,a,args,decide){
 const scope=a.computer_scope,p=args.parameters||{},target=computerTarget(args,scope);
 card.classList.add('app-approval');card.setAttribute('role','alert');
 const header=el('div',undefined,'approval-heading'),icon=el('span',undefined,'approval-app-icon');icon.append(uiIcon('computer'));
 const label=el('div',undefined,'approval-label');label.append(el('span','Computer access','approval-eyebrow'));
 const title=args.share===true?'Capture and share this screen?':scope?'Allow '+target+'?':({status:'Check computer access?',capabilities:'Check computer capabilities?',apps:'See open apps?',open_app:'Open '+target+'?',observe:'Look at '+target+'?',accessibility:'Read '+target+'?',screenshot:'Capture your screen?',click:'Click in '+target+'?',type:'Type in '+target+'?',key:'Press keys in '+target+'?',scroll:'Scroll in '+target+'?',drag:'Drag in '+target+'?'}[args.action]||'Use your computer?');
 const h=el('h3',title);h.id='request-'+a.id;label.append(h);header.append(icon,label);body.append(header);card.setAttribute('aria-labelledby',h.id);
 if(scope)body.append(el('p','Use this app for the current task.','approval-description'));
 else if(args.action==='type')body.append(el('p',p.text,'approval-description'));
 else if(args.action==='key')body.append(el('p',(p.keys||[]).join(' + '),'approval-description'));
 else if(['screenshot','observe'].includes(args.action))body.append(el('p',args.share===true?'Send this screenshot to your selected model and the paired channel for this conversation.':'Send a screen image to your selected model.','approval-description'));
 const details=el('details',undefined,'approval-details');details.append(el('summary','Details'));
 if(scope)details.append(el('p','Dot can read and control this app until the task ends. App captures are sent to your selected model. Other apps need separate approval.'));
 details.append(el('pre',JSON.stringify(args,null,2)));
 if(scope)details.append(button('Allow once',()=>decide({accept:true}),'approval-once'));
 body.append(details);
 choices.append(button('Decline',()=>decide({accept:false}),'approval-decline'),button(scope?'Allow for this task':'Allow',()=>decide({accept:true,...(scope?{scope:'task_app'}:{})}),'primary'));
}
function renderRequests(){
 const box=$('#requests'),pending=(state.approvals||[]).filter(a=>state.tasks.some(t=>t.id===a.task&&t.room===room));
 const key=JSON.stringify([room,pending.map(a=>[a.id,a.fingerprint,a.computer_scope])]);
 if(key===requestRenderKey)return;requestRenderKey=key;
 const saved=new Map([...box.children].map(card=>{
  const input=card.querySelector('input'),focused=card.contains(document.activeElement);
  return [card.dataset.requestId,{fingerprint:card.dataset.fingerprint,value:input?.value,start:input?.selectionStart,end:input?.selectionEnd,
   inputFocused:focused&&document.activeElement===input,details:[...card.querySelectorAll('details')].map(d=>d.open),scroll:card.querySelector('.request-body')?.scrollTop}];
 }));
 box.replaceChildren();box.hidden=!pending.length;
 for(const a of pending){
  const args=JSON.parse(a.args),card=el('section',undefined,'request'),body=el('div',undefined,'request-body'),choices=el('div',undefined,'options');
  card.dataset.requestId=a.id;card.dataset.fingerprint=a.fingerprint;
  const decide=async value=>{
   const buttons=[...card.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);card.setAttribute('aria-busy','true');
   try{await api('decision',{id:a.id,fingerprint:a.fingerprint,...value});await refresh()}
   catch(error){buttons.forEach(b=>b.disabled=false);card.removeAttribute('aria-busy');throw error}
  };
  if(a.name==='ask_user'){
   body.append(el('h3',args.question));
   const options=el('div',undefined,'question-options');for(const choice of args.options||[])options.append(button(choice,()=>decide({answer:choice})));body.append(options);
   const input=el('input');input.placeholder='Or write your own answer';input.setAttribute('aria-label','Your answer');body.append(input);
   const send=()=>input.value.trim()?decide({answer:input.value}):input.focus();input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();Promise.resolve(send()).catch(e=>toast(e.message))}};
   choices.append(button('Send',send,'primary'));
  }else if(a.name==='computer')computerRequest(card,body,choices,a,args,decide);
  else{
   if(['schedule','remind'].includes(a.name)){const r=args.recurrence,timing=r?(r.frequency==='weekly'?'Weekly '+(r.weekdays||[]).map(d=>['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][d]).join(', '):'Daily')+' at '+r.time+' '+r.timezone:(args.delay_seconds?'In '+args.delay_seconds+' seconds':new Date(args.due*1000).toLocaleString())+(args.interval?' · Every '+args.interval/60+' minutes':' · Once');body.append(el('h3',(a.name==='remind'||args.kind==='reminder')?'Set this reminder?':'Schedule this task?'),el('p',args.message||args.task),el('p',timing,'muted'));if(args.catch_up==='skip')body.append(el('p','Skip if more than '+(args.grace_seconds??300)+' seconds late','muted small'));}
   else{
    if(a.name==='browser'){
     card.classList.add('app-approval');const heading=el('div',undefined,'approval-heading'),icon=el('span',undefined,'approval-app-icon');icon.append(settingIcon('connections'));const label=el('div',undefined,'approval-label');label.append(el('span','Isolated browser','approval-eyebrow'),el('h3',({open:'Open this page?',inspect:'Read this page?',click:'Click this page control?',fill:'Enter this text?',press:'Press a key in this page?',screenshot:'Capture this page?',status:'Check the browser?',handoff:'Continue in the browser?'})[args.action]||'Use the browser?'));heading.append(icon,label);body.append(heading);if(args.url)body.append(el('p',args.url,'approval-description'));if(args.text)body.append(el('p',args.text,'approval-description'));if(args.selector)body.append(el('p',args.selector,'approval-description'));
    }else if(a.name==='harness_action'){body.append(el('h3',(args.agent==='claude'?'Claude Code':'Codex')+' requests approval'),el('p',args.command||args.tool||'Change project files','approval-description'));if(args.cwd)body.append(el('p',args.cwd,'muted small'));}
    else if(a.name==='harness'){body.append(el('h3','Start this coding task?'),el('p',args.task,'approval-description'));}
    else if(a.name==='memory_save'){body.append(el('h3','Remember this?'),el('p',args.value,'approval-description'),el('p',args.scope==='project'?'For this project':'For future conversations','muted small'));}
    else if(a.name==='skill_save'){body.append(el('h3','Save '+args.name+'?'),el('p',args.description,'approval-description'));}
    else if(a.name==='run_command'){body.append(el('h3','Run this command?'),el('pre',args.command,'approval-description'));}
    else if(a.name==='patch_file'){body.append(el('h3','Edit '+args.path+'?'));}
    else if(a.name==='undo_file'){body.append(el('h3','Restore '+args.path+'?'),el('p','Restore the previous version saved by this task.','approval-description'));}
    else if(a.name==='process'){const title=({start:'Start this background command?',write:'Send input to this process?',stop:'Stop this process?'})[args.action]||'Manage this process?';body.append(el('h3',title));if(args.id)body.append(el('p',args.id,'muted small'));if(args.command||args.text)body.append(el('pre',args.command||args.text,'approval-description'));if(args.action==='start')body.append(el('p','Maximum runtime: '+(args.lifetime_seconds||300)+' seconds','muted small'));}
    else if(a.name==='update_schedule'){body.append(el('h3',({pause:'Pause this schedule?',resume:'Resume this schedule?',edit:'Update this schedule?'})[args.action]||'Update this schedule?'));if(args.task)body.append(el('p',args.task,'approval-description'));}

    else body.append(el('h3',a.name==='write_file'?'Save '+args.path+'?':'Allow '+a.name.replaceAll('_',' ')+'?'));
    if(!['undo_file','process'].includes(a.name)){
     let detailText=['write_file','skill_save'].includes(a.name)?args.content:JSON.stringify(args,null,2);
     if(a.name==='patch_file')detailText='Replace:\n'+args.old+'\n\nWith:\n'+args.new;
     if(a.name==='update_schedule'){const r=args.recurrence;detailText=['Schedule: '+args.id,r?(r.frequency==='weekly'?'Weekly '+(r.weekdays||[]).map(d=>['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][d]).join(', '):'Daily')+' at '+r.time+' '+r.timezone:'',args.due?'Next: '+new Date(args.due*1000).toLocaleString():'',args.interval?'Every '+args.interval+' seconds':'',args.clear_recurrence?'Remove calendar recurrence':'',args.catch_up==='skip'?'Skip if more than '+(args.grace_seconds??300)+' seconds late':args.catch_up==='run_once'?'Run once after missed occurrences':''].filter(Boolean).join('\n');}
     const details=el('details');details.append(el('summary',a.name==='write_file'?'View file':a.name==='skill_save'?'Review instructions':a.name==='patch_file'?'Review change':'Details'),el('pre',detailText));body.append(details);
    }
   }
   choices.append(button('Decline',()=>decide({accept:false})),button((a.name==='remind'||(a.name==='schedule'&&args.kind==='reminder'))?'Set reminder':a.name==='schedule'?'Schedule task':'Allow',()=>decide({accept:true}),'primary'));
  }
  card.append(body,choices);box.append(card);
  const previous=saved.get(a.id);
  if(previous?.fingerprint===a.fingerprint){
   const input=card.querySelector('input');
   if(input&&previous.value!==undefined){input.value=previous.value;if(previous.inputFocused){input.focus({preventScroll:true});input.setSelectionRange(previous.start,previous.end)}}
   [...card.querySelectorAll('details')].forEach((d,i)=>d.open=previous.details[i]||false);
   body.scrollTop=previous.scroll||0;
  }
 }
 if(pending.length&&page==='chat')requestAnimationFrame(()=>{$('#chat').scrollTop=$('#chat').scrollHeight});
}
async function loadEarlier(){if(loadingOlder||olderCursor===null||page!=='chat')return;loadingOlder=true;const id=room,chat=$('#chat'),height=chat.scrollHeight,top=chat.scrollTop;try{const batch=await api(`rooms/${id}/history?limit=80&before=${olderCursor}`);if(room!==id)return;olderCursor=batch.before;const merged=new Map([...batch.messages,...historyCache].map(m=>[m.id,m]));historyCache=[...merged.values()].sort((a,b)=>a.id-b.id);await renderHistory();chat.scrollTop=top+chat.scrollHeight-height}catch(e){toast(e.message)}finally{loadingOlder=false;const b=$('.older-messages');if(b){b.disabled=false;b.textContent='Earlier messages'}}}
$('#chat').addEventListener('scroll',()=>{if($('#chat').scrollTop<80&&olderCursor!==null&&!loadingOlder)loadEarlier()});
const chatViewport=$('#chat');let followResize=true,chatViewportWidth=chatViewport.clientWidth;
chatViewport.addEventListener('scroll',()=>{if(chatViewport.clientWidth===chatViewportWidth)followResize=chatViewport.scrollHeight-chatViewport.scrollTop-chatViewport.clientHeight<100});
new ResizeObserver(()=>{chatViewportWidth=chatViewport.clientWidth;if(followResize&&!loadingOlder)chatViewport.scrollTop=chatViewport.scrollHeight}).observe(chatViewport);
async function send(){
 const input=$('#input'),text=input.value.trim();if(!text||sending)return;
 const draftReply=replyTo,prompt=text,submittedDraft=input.value,draftKey=draftReply?.id||'main';
 sending=true;renderControls();
 try{if(!room)await openCompanion();await api('tasks',{room,prompt,reply_to:draftReply?.id||null,model:$('#model').value,request_id:crypto.randomUUID()});if((replyTo?.id||'main')===draftKey&&input.value===submittedDraft)input.value='';if(replyDrafts.get(draftKey)===submittedDraft)replyDrafts.delete(draftKey);resizeComposer();await refresh();await renderHistory()}
 finally{sending=false;renderControls()}
}
$('#composer').onsubmit=e=>{e.preventDefault();send().catch(e=>toast(e.message))};$('#input').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send().catch(e=>toast(e.message))}if(e.key==='Tab'&&e.shiftKey&&activeTask()){e.preventDefault();$('#steer').click()}};
$('#stop').onclick=()=>api(`tasks/${activeTask().id}/cancel`,{}).then(refresh).then(renderHistory).catch(e=>toast(e.message));$('#steer').onclick=steerCurrent;
async function steerCurrent(){
 const task=activeTask(),input=$('#input'),draft=input.value,key=replyTo?.id||'main';
 if(steering||!task||!draft.trim())return;
 steering=true;renderControls();
 try{await api(`tasks/${task.id}/steer`,{text:draft.trim()});if((replyTo?.id||'main')===key&&input.value===draft){input.value='';resizeComposer()}else if(replyDrafts.get(key)===draft)replyDrafts.set(key,'');toast('Direction added at the next tool or model boundary.');}
 catch(e){toast(e.message)}finally{steering=false;renderControls()}
}

document.body.classList.add('dark');$('#input').oninput=resizeComposer;

for(const b of document.querySelectorAll('[data-prompt]'))b.onclick=()=>{$('#input').value=b.dataset.prompt;resizeComposer();$('#input').focus()};
function openPage(which){clearReply(false);$('#output-panel').hidden=true;page=which;closeMenus();toggleProfile(false);document.body.classList.add('in-page');$('#chat').hidden=true;$('#composer-area').hidden=true;$('#page').hidden=false;renderPage();document.body.classList.remove('sidebar-open')}
$('#settings-nav').onclick=()=>toggleMenu('account-menu','settings-nav');$('#memory-nav').onclick=()=>openPage('memory');$('#activity-nav').onclick=()=>openPage('activity');
function field(form,label,name,value,type='text'){const l=el('label',undefined,'field');l.append(el('span',label));const i=el(type==='textarea'?'textarea':'input');if(type!=='textarea')i.type=type;i.name=name;if(type==='checkbox')i.checked=!!value;else i.value=value||'';l.append(i);form.append(l);return i}
function restoreFocus(origin){
 const label=origin?.getAttribute('aria-label'),id=origin?.id;
 const candidates=[origin,id?document.getElementById(id):null,...(label?[...document.querySelectorAll('button')].filter(n=>n.getAttribute('aria-label')===label):[]),$('#settings-nav')];
 candidates.find(n=>n?.isConnected&&n.getClientRects().length)?.focus({preventScroll:true});
}
function memoryEditor(memory=null){
 const form=el('form'),key=field(form,'Name','key',memory?.key||''),value=field(form,'What should your companion remember?','value',memory?.value||'','textarea');
 key.required=true;value.required=true;key.maxLength=120;if(memory)key.readOnly=true;
 const error=el('p','','settings-error');error.setAttribute('role','alert');
 const actions=el('div',undefined,'settings-editor-actions'),save=el('button','Save','primary');save.type='submit';actions.append(button('Cancel',()=>$('#modal').close(),'secondary'),save);form.append(error,actions);
 form.onsubmit=async e=>{e.preventDefault();save.disabled=true;error.textContent='';try{if(!key.value.trim()||!value.value.trim())throw new Error('Enter a name and a memory.');await api('memory',{key:key.value.trim(),value:value.value.trim(),...(memory?{scope:memory.scope,revision:memory.revision}:{})});await refresh();$('#modal').close()}catch(e){error.textContent=e.message}finally{save.disabled=false}};
 settingsDialog(memory?'Edit memory':'New memory',[form]);key.focus();
}
function forgetMemory(memory){
 const description=el('p','Remove this saved memory? Original messages and backups are kept.','muted');
 const actions=el('div',undefined,'settings-editor-actions');actions.append(button('Cancel',()=>$('#modal').close(),'secondary'),button('Forget',async()=>{try{await api('memory',{id:memory.id},'DELETE');await refresh();$('#modal').close()}catch(e){toast(e.message)}},'primary'));settingsDialog('Forget memory',[description,actions]);
}
function renderPage(){
 const root=$('#page');if((page==='settings'||typeof collectionPages!=='undefined'&&collectionPages.has(page))&&root.querySelector('input:focus,textarea:focus'))return;
 if(typeof collectionPages==='undefined'||!collectionPages.has(page))window.dotCollectionCleanup?.();root.classList.remove('settings-page','utility-page','collection-page','scheduled-page','customize-page');root.replaceChildren();document.body.classList.remove('in-collection');if(typeof customizePages!=='undefined'&&customizePages.has(page)){renderCustomize(root);return}if(typeof collectionPages!=='undefined'&&collectionPages.has(page)){renderCollection(root);return}if(page==='settings'){renderSettings(root);return}
 root.classList.add('utility-page');const back=button('Back',()=>selectRoom(room),'settings-back');back.prepend(settingIcon('back'));back.setAttribute('aria-label','Back to chat');root.append(back);
 const heading=el('div',undefined,'utility-heading');heading.append(el('h1',page==='memory'?'Memory':'Activity'));root.append(heading);
 if(page==='memory'){
  heading.append(button('Add a memory',()=>memoryEditor(),'secondary'));
  for(const memory of state.memories){const card=el('article',undefined,'memory-card'),actions=el('div',undefined,'memory-actions');card.append(el('h2',memory.key.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())),el('p',memory.value));actions.append(button('Edit',()=>memoryEditor(memory)),button('Forget',()=>forgetMemory(memory)));card.append(actions);root.append(card)}
  if(!state.memories.length)root.append(el('p','Preferences and facts you choose to keep.','utility-empty'));
 }else{
  const actions=el('div',undefined,'utility-actions');actions.append(button('Compact context',async()=>{if(!room)return;toast('Summarizing older context…');try{const result=await api(`rooms/${room}/compact`,{});toast(result.compacted?'Context compacted. Original history is retained.':result.reason)}catch(e){toast(e.message)}},'secondary'),button('Scheduled',showSchedules,'secondary'));root.append(actions);
  for(const task of state.tasks){const c=button('',()=>showTask(task),'activity-card');c.append(el('span',({done:'Completed',running:'Working',waiting:'Needs your input',cancelled:'Stopped',failed:'Couldn’t finish',queued:'Queued',paused:'Paused'})[task.status]||task.status,'tag'),el('p',taskLabel(task)));root.append(c)}
  if(!state.tasks.length)root.append(el('p','Your tasks will appear here.','utility-empty'));
 }
}
function showModal(title,children,back=null){
 const modal=$('#modal'),root=$('#modal-body');if(!modal.open){const origin=document.activeElement;modal.onclose=()=>restoreFocus(origin)}
 root.replaceChildren();root.classList.remove('settings-dialog');if(back)root.append(button('‹ '+back.label,back.run,'modal-back'));
 const heading=el('h2',title);heading.id='modal-title';root.append(heading,...children);modal.setAttribute('aria-labelledby','modal-title');if(!modal.open)modal.showModal();
 root.querySelector('input:not([type=hidden]),textarea')?.focus();
}
$('#project').onclick=()=>{const r=(state.rooms||[]).find(x=>x.id===room),form=el('form');field(form,'Folder','workspace',r?.workspace||'');const save=el('button','Use folder','primary');save.type='submit';form.append(save);form.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{await api('companion/workspace',Object.fromEntries(new FormData(form)));$('#modal').close();await refresh()}catch(e){toast(e.message)}finally{save.disabled=false}};showModal('Workspace',[form])};

function modelLabel(name){return name.replace(/^dot-/,'').split('-').map(x=>x[0]?.toUpperCase()+x.slice(1)).join(' ').replace('K2 6','K2.6').replace('K2 7','K2.7')}
async function loadModels(){try{const d=await api('models');modelCache=d.data||d.models||[];$('#model').replaceChildren();for(const m of modelCache){const o=el('option',modelLabel(m.name||m.id));o.value=m.id;$('#model').append(o)}$('#model').value=state.config.model;if(!$('#model').value){const o=el('option',state.config.model);o.value=state.config.model;$('#model').prepend(o);$('#model').value=o.value}}catch(e){$('#model').replaceChildren(el('option',state.config.model));toast(e.message)}}
function connectEvents(){source=new EventSource('/api/events?after='+eventCursor);source.onmessage=async e=>{const event=JSON.parse(e.data);eventCursor=event.seq;if(event.kind==='task.status'&&event.room===room&&page!=='chat'){live.delete(event.task);await refresh({preservePage:true})}if(event.room===room&&page==='chat'){if(event.kind==='assistant.delta'){let node=live.get(event.task);if(!node){const row=el('div',undefined,'message-row assistant');node=el('div','','message assistant stream');row.append(node);$('#messages').querySelector('.working')?.remove();taskMessages(event.task).append(row);live.set(event.task,node);$('#welcome').hidden=true}node.textContent+=event.data.text;const scroller=taskMessages(event.task).closest('.reply-thread-messages')||$('#chat');scroller.scrollTop=scroller.scrollHeight}else if(event.kind==='assistant.activity'){live.get(event.task)?.closest('.message-row')?.remove();live.delete(event.task);await renderHistory()}else if(event.kind==='harness.progress'){renderHarnessProgress(event)}else if(event.kind==='tool.started'){live.delete(event.task);if(!taskMessages(event.task).querySelector('.working'))taskMessages(event.task).append(typingIndicator())}else if(event.kind==='tool.result'&&(event.data.result.images?.length||event.data.result.output||event.data.name!=='computer'&&screenArtifact(event.data.result))){await refresh();await renderHistory()}else if(event.kind==='desktop.job'||event.kind==='assistant.final'||event.kind==='task.status'||event.kind==='message.reaction'){live.delete(event.task);await refresh();await renderHistory()}}if(['approval','question','room.created','task.queued','task.delegated','schedule.changed'].includes(event.kind)){if(event.kind==='approval'&&event.room===room&&page==='chat')await renderHistory();await refresh()}};source.onerror=()=>{$('#connection').textContent='Reconnecting…'}}
window.dotCompanionReady=(async()=>{try{if(location.hash.length>1){const token=location.hash.slice(1);history.replaceState(null,'','/');const r=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});if(!r.ok)throw Error('Local unlock link is invalid')}await refresh();eventCursor=state.event_cursor;connectEvents();document.body.classList.remove('booting');if(!state.config.onboarding_complete)startOnboarding();else{CompanionCharacter.restorePortrait();await openCompanion()}if(state.config.api_configured)await loadModels()}catch(e){toast(e.message);$('#connection').textContent='Locked';document.body.classList.remove('booting')}})();

let settingsSection='General';
function settingIcon(kind){
 const paths={memory:'<path d="M6 4h12v16H6zM9 8h6M9 12h6M9 16h3"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',edit:'<path d="m15 4 5 5M4 20l5-1L21 7a2 2 0 0 0-5-5L4 14Z"/>',picture:'<rect x="3" y="3" width="18" height="18" rx="4"/><circle cx="9" cy="9" r="2"/><path d="m4 18 5-5 4 4 4-6 4 6"/>',general:'<circle cx="12" cy="12" r="3"/><path d="m9 3-1 3-3 1 1 3-2 2 2 2-1 3 3 1 1 3h6l1-3 3-1-1-3 2-2-2-2 1-3-3-1-1-3Z"/>',connections:'<path d="M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2"/>',advanced:'<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3"/><circle cx="15" cy="17" r="3"/>',telegram:'<path d="m3 10 18-7-4 18-6-6-4 3 1-7 9-5-6 9"/>',gmail:'<rect x="3" y="5" width="18" height="14" rx="3"/><path d="m4 7 8 6 8-6"/>',computer:'<rect x="3" y="3" width="18" height="14" rx="2"/><path d="M8 21h8m-4-4v4"/>',back:'<path d="m14 6-6 6 6 6"/>'};
 const span=el('span',undefined,'setting-icon');span.setAttribute('aria-hidden','true');span.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'+(paths[kind]||paths.advanced)+'</svg>';return span;
}
function settingsDialog(title,children){delete $('#modal').dataset.computer;showModal(title,children);$('#modal-body').classList.add('settings-dialog');}
function editSettings(title,fields){
 const returnLabel=document.activeElement?.getAttribute('aria-label');
 const form=el('form',undefined,'settings-editor');
 for(const spec of fields){const input=field(form,spec.label,spec.name,spec.type==='password'?'':typeof state.config[spec.name]==='object'?JSON.stringify(state.config[spec.name]):state.config[spec.name],spec.type||'text');input.autocomplete='off';if(spec.placeholder)input.placeholder=spec.placeholder;if(spec.required)input.required=true;if(spec.type==='password')input.autocomplete='new-password';}
 const error=el('p','','settings-error');error.setAttribute('role','alert');error.hidden=true;
 const actions=el('div',undefined,'settings-editor-actions');actions.append(button('Cancel',()=>$('#modal').close(),'secondary'));const save=el('button','Save','primary');save.type='submit';actions.append(save);form.append(error,actions);
 form.onsubmit=async e=>{e.preventDefault();save.disabled=true;error.hidden=true;try{const values=Object.fromEntries(new FormData(form));for(const spec of fields)if(spec.json){try{values[spec.name]=JSON.parse(values[spec.name]);if(!Array.isArray(values[spec.name])||values[spec.name].some(x=>typeof x!=='string'))throw Error()}catch{throw Error('Enter a JSON array of command arguments.')}}await api('settings',values);const current=form.isConnected&&$('#modal').open;if(current)$('#modal').close();await refresh({preservePage:!current});if(fields.some(x=>['api_key','model','base_url'].includes(x.name)))await loadModels();if(current&&!$('#modal').open&&returnLabel)[...$('#page').querySelectorAll('button')].find(x=>x.getAttribute('aria-label')===returnLabel)?.focus();}catch(e){error.textContent=e.message;error.hidden=false;}finally{save.disabled=false;}};
 settingsDialog(title,[form]);
}
function showSearchProvider(){
 editSettings('Search provider',[{label:'Brave Search key',name:'search_key',type:'password',placeholder:state.config.search_key_saved?'Keep saved key':'Paste your key'},{label:'SearXNG URL',name:'search_url',type:'url'}]);
 if(!state.config.search_key_saved)return;
 const form=$('#modal-body .settings-editor'),remove=button('Remove saved Brave key',async()=>{
  remove.disabled=true;try{await api('settings',{clear_search_key:true});await refresh();if(form.isConnected&&$('#modal').open){const key=form.querySelector('[name=search_key]');key.placeholder='Paste your key';if(document.activeElement===remove)key.focus();remove.remove()}}finally{remove.disabled=false}
 },'secondary');form.querySelector('.settings-editor-actions').prepend(remove);
}
function showConnection(kind){showConnectorSetup(kind)}
const connectionLabels={not_connected:'Not connected',checking:'Checking',connected:'Connected',needs_attention:'Needs attention'};
async function testConnection(service){
 const paid=service==='model'||service==='search';
 const body=el('div',undefined,'connection-check');
 body.append(el('p',paid?'This check sends a small request using your configured service. Normal API charges may apply.':'Check this connection.'));
 const result=el('p','','connection-result');result.setAttribute('role','status');body.append(result);
 const check=button('Run check',async()=>{check.disabled=true;result.textContent='Checking…';try{const state=await api('connections/'+service+'/test',{});result.textContent=(connectionLabels[state.status]||state.status)+(state.error?'. '+state.error:'');await refresh();}catch(e){result.textContent=e.message;}finally{check.disabled=false;}},'primary');
 body.append(check);settingsDialog('Test connection',[body]);
}
function connectionInfo(service){const item=state.connections?.[service];if(!item)return 'Not connected';return item.checked?connectionLabels[item.status]+' · '+new Date(item.checked*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):item.configured?'Not tested':'Not connected';}
matchMedia('(max-width:600px)').addEventListener('change',event=>{document.querySelector('.settings-tabs')?.setAttribute('aria-orientation',event.matches?'horizontal':'vertical')});
function renderSettings(root){
 const c=state.config;root.replaceChildren();root.classList.add('settings-page');
 const shell=el('div',undefined,'settings-shell'),nav=el('div',undefined,'settings-navigation'),body=el('div',undefined,'settings-content');root.append(shell);shell.append(nav,body);
 const back=button('Back',()=>selectRoom(room),'settings-back');back.setAttribute('aria-label','Back to chat');back.prepend(settingIcon('back'));nav.append(back,el('h1','Settings'));
 const tabs=el('div',undefined,'settings-tabs');tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Settings');tabs.setAttribute('aria-orientation',matchMedia('(max-width:600px)').matches?'horizontal':'vertical');nav.append(tabs);
 const panels=[];
 function panel(title,icon){const p=el('section',undefined,'settings-panel');p.setAttribute('role','tabpanel');p.id='settings-panel-'+title.toLowerCase();p.append(el('h1',title));body.append(p);panels.push(p);const b=button(title,()=>{settingsSection=title;panels.forEach(x=>x.hidden=x!==p);for(const t of tabs.children){t.setAttribute('aria-selected',String(t===b));t.tabIndex=t===b?0:-1;}});b.prepend(settingIcon(icon));b.setAttribute('role','tab');b.setAttribute('aria-label',title);b.setAttribute('aria-selected',String(title===settingsSection));b.setAttribute('aria-controls',p.id);b.tabIndex=title===settingsSection?0:-1;b.id='settings-tab-'+panels.length;p.setAttribute('aria-labelledby',b.id);b.onkeydown=e=>{const horizontal=matchMedia('(max-width:600px)').matches,next=horizontal?'ArrowRight':'ArrowDown',previous=horizontal?'ArrowLeft':'ArrowUp';if([previous,next,'Home','End'].includes(e.key)){e.preventDefault();const all=[...tabs.children],i=all.indexOf(b),n=e.key==='Home'?0:e.key==='End'?all.length-1:(i+(e.key===next?1:-1)+all.length)%all.length;all[n].click();all[n].focus();}};p.hidden=title!==settingsSection;tabs.append(b);return p;}
 function group(p,title){if(title)p.append(el('h2',title,'settings-group-title'));const g=el('div',undefined,'settings-group');p.append(g);return g;}
 function row(g,title,value,run,options={}){const r=el('div',undefined,'setting-row');if(options.icon)r.append(settingIcon(options.icon));const label=el('div',undefined,'setting-label');label.append(el('span',title,'setting-title'));if(options.description)label.append(el('span',options.description,'setting-description'));r.append(label);const action=button(value,()=>{action.focus();return run();},'setting-action');action.setAttribute('aria-label',title+': '+value);r.append(action);g.append(r);return action;}
 const general=panel('General','general'),identity=group(general,'Companion');
 row(identity,'Name',c.name,showRename);row(identity,'Picture','Change',showAppearance);row(identity,'Instructions',c.instructions?'Edit':'Add',()=>editSettings('Instructions',[{label:'Instructions',name:'instructions',type:'textarea'}]));row(identity,'Introduction','Replay',()=>startOnboarding(true));
 const account=group(general,'Model');row(account,'Provider',currentProvider(c).name,showModelProvider);row(account,'Default model',modelLabel(c.model),showModelProvider);row(account,'Usage','View',showUsage);
 const connections=panel('Connections','connections'),checks=group(connections,'Services');
 for(const [id,title] of [['model','Model'],['search','Web search']])row(checks,title,'Test',()=>testConnection(id),{description:connectionInfo(id)});
 const channels=group(connections,'Apps');
 for(const [id,title,configured] of [['telegram','Telegram',c.telegram_configured],['gmail','Gmail',c.gmail_connected]]){
  const manage=row(channels,title,configured?'Manage':'Connect',()=>showConnection(id),{icon:id,description:connectionInfo(id)});
  if(state.connections?.[id]?.configured){const actions=el('div',undefined,'setting-actions'),test=button('Test',()=>testConnection(id),'setting-action');test.setAttribute('aria-label',title+': Test');manage.replaceWith(actions);actions.append(test,manage);}
 }
 if(state.deliveries?.length){const delivery=group(connections,'Telegram delivery');for(const item of state.deliveries){const r=el('div',undefined,'setting-row'),label=el('div',undefined,'setting-label');label.append(el('span',item.status==='unknown'?'Delivery unconfirmed':'Not delivered','setting-title'),el('span',item.error||'Check Telegram before sending again.','setting-description'));r.append(label);if(item.status==='failed')r.append(button('Retry',async()=>{await api('deliveries/'+item.event+'/retry',{destination:item.destination});await refresh();},'setting-action'));if(item.status==='unknown')r.append(button('Review',()=>reviewDelivery(item),'setting-action'));delivery.append(r);}}
 const advanced=panel('Advanced','advanced'),tools=group(advanced,'Tools');
 row(tools,'Computer access','Manage',showComputer);
 const browserRow=el('div',undefined,'setting-row');browserRow.append(el('span','Isolated browser','setting-title'));const toggle=button('',async()=>{toggle.disabled=true;try{await api('settings',{browser_enabled:!state.config.browser_enabled});await refresh();}finally{toggle.disabled=false;}},'setting-switch');toggle.setAttribute('role','switch');toggle.setAttribute('aria-label','Isolated browser');toggle.setAttribute('aria-checked',String(c.browser_enabled));browserRow.append(toggle);tools.append(browserRow);
 row(tools,'Custom computer executor','Configure',()=>editSettings('Custom computer executor',[{label:'Command arguments',name:'computer_command',json:true}]));row(tools,'Coding agent',c.harness_kind==='custom'?'Configure':c.harness_kind,showCodingAgent);
 row(tools,'Browser connection','Test',()=>testConnection('browser'),{description:connectionInfo('browser')+' · '+(state.browser?.profile||'Isolated profile')});
 row(tools,'Skills','Open',()=>openCustomize('skills'));row(tools,'Command isolation',c.command_sandbox==='docker'?'Docker':'This computer',showExecution);
 const services=group(advanced,'Services');row(services,'Voice',c.voice_enabled?'On':'Off',showVoice);row(services,'Credential storage',c.credential_store==='os'?'OS store':'Local file',()=>settingsDialog('Credential storage',[el('p','To move secrets to your OS store, stop Companion and run: dot-companion credentials secure. Install the secure extra first.','connection-hint')]));row(services,'Model connection','Configure',showModelProvider);row(services,'Search provider','Configure',showSearchProvider);
 const history=group(advanced,'History');row(history,'Earlier conversations','View',()=>{const list=el('div',undefined,'earlier-list');const rooms=(state.rooms||[]).filter(r=>r.id!==state.companion_room);for(const r of rooms)list.append(button(r.title,()=>{$('#modal').close();showEarlier(r);}));if(!rooms.length)list.append(el('p','No earlier conversations.','muted'));settingsDialog('Earlier conversations',[list]);});
}

function closeMenus(){for(const [id,trigger] of [['composer-menu','composer-more'],['account-menu','settings-nav'],['dot-menu','dot-actions']]){$('#'+id).hidden=true;$('#'+trigger).setAttribute('aria-expanded','false')}document.querySelectorAll('.reaction-picker').forEach(x=>x.remove())}
function toggleMenu(id,trigger){const open=$('#'+id).hidden;closeMenus();$('#'+id).hidden=!open;$('#'+trigger).setAttribute('aria-expanded',String(open));if(open)$('#'+id).querySelector('button,select')?.focus()}
$('#dot-actions').onclick=()=>toggleMenu('dot-menu','dot-actions');
$('#dot-rename').onclick=()=>{closeMenus();showRename()};$('#dot-customize').onclick=()=>{closeMenus();showAppearance()};$('#dot-scheduled').onclick=()=>{closeMenus();showSchedules()};$('#dot-connections').onclick=()=>{openPage('settings');[...document.querySelectorAll('.settings-tabs button')].find(x=>x.textContent==='Connections')?.click()};
$('#composer-more').onclick=()=>toggleMenu('composer-menu','composer-more');
$('#account-settings').onclick=()=>openPage('settings');$('#account-memory').onclick=()=>openPage('memory');$('#account-activity').onclick=()=>openPage('activity');
$('#home').onclick=()=>openCompanion().catch(e=>toast(e.message));
$('#profile-toggle').onclick=()=>toggleProfile(!profileOpen);$('#profile-options').onclick=()=>toggleProfile(!profileOpen);
let profileReturnFocus=null;
const profileNarrow=matchMedia('(max-width:800px)');
function syncProfileLayout(){
 const panel=$('#profile-panel'),modal=profileOpen&&profileNarrow.matches;
 $('#profile-scrim').hidden=!modal;
 $('#conversation').inert=modal;$('#sidebar').inert=modal;
 panel.setAttribute('role',modal?'dialog':'region');
 if(modal)panel.setAttribute('aria-modal','true');else panel.removeAttribute('aria-modal');
 if(modal&&!panel.contains(document.activeElement)&&!document.querySelector('dialog[open]'))panel.querySelector('.profile-close')?.focus({preventScroll:true});
}
profileNarrow.addEventListener('change',syncProfileLayout);
$('#profile-scrim').onclick=()=>toggleProfile(false);
$('#profile-panel').addEventListener('keydown',e=>{
 if(e.key!=='Tab'||!profileNarrow.matches||document.querySelector('dialog[open]'))return;
 const items=[...$('#profile-panel').querySelectorAll('button:not(:disabled),a[href],input,select,textarea,[tabindex="0"]')].filter(n=>n.getClientRects().length);
 const first=items[0],last=items.at(-1);
 if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}
 else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}
});
function toggleProfile(open){
 const panel=$('#profile-panel'),wasInside=panel.contains(document.activeElement);
 if(open){$('#output-panel').hidden=true;closeMenus();if(!profileOpen)profileReturnFocus=document.activeElement;}
 profileOpen=open;panel.hidden=!open;document.body.classList.toggle('profile-open',open);
 for(const id of ['profile-toggle','profile-options'])$('#'+id).setAttribute('aria-expanded',String(open));
 if(open)renderProfile();syncProfileLayout();
 if(!open&&wasInside&&profileReturnFocus?.isConnected)profileReturnFocus.focus({preventScroll:true});
}
function renderProfile(){
 const root=$('#profile-panel'),focusIndex=[...root.querySelectorAll('button,a')].indexOf(document.activeElement);root.replaceChildren();const card=el('div',undefined,'profile-card'),head=el('div',undefined,'profile-heading'),avatar=button('',showAppearance,'dot-ring profile-avatar'),identity=el('div');
 restoreAvatar(avatar);avatar.setAttribute('aria-label','Change companion picture');identity.append(el('h2',state.config.name||'Dot'),el('span',activeTask()?activeTask().status==='waiting'?'Waiting for you':'Working':'Ready','muted'));head.append(avatar,identity);card.append(head);
 const close=button('×',()=>toggleProfile(false),'profile-close');close.setAttribute('aria-label','Close profile');card.append(close);
 const actions=el('div',undefined,'profile-actions');actions.append(button('Customize',showAppearance),button('Connections',()=>{openPage('settings');[...document.querySelectorAll('.settings-tabs button')].find(x=>x.textContent==='Connections')?.click()}));card.append(actions);
 const section=(title)=>{const s=el('section');s.append(el('h3',title));card.append(s);return s};
 const computers=section('Computers');const device=button('',showComputer,'profile-device');const info=el('div');info.append(el('span','This computer'),el('span',state.config.computer_enabled?'On':'Connect','muted'));device.append(settingIcon('computer'),info);computers.append(device);
 const browser=button('',()=>{openPage('settings');document.querySelector('#settings-tab-3')?.click()},'profile-device');const bi=el('div');bi.append(el('span','Isolated browser'),el('span',state.config.browser_enabled?'On':'Off','muted'));browser.append(uiIcon('browser'),bi);computers.append(browser);
 const activity=section('Recent activity');activity.querySelector('h3').replaceChildren(button('Recent activity ›',()=>openPage('activity'),'section-link'));const tasks=(state.tasks||[]).filter(t=>t.room===room).slice(0,3);if(!tasks.length)activity.append(el('p','No activity yet','muted'));for(const task of tasks){const item=button('',()=>showTask(task),'profile-task');item.append(el('span',taskLabel(task)),el('small',task.status==='done'?'Completed':task.status));activity.append(item)}
 const reminders=section('Scheduled');reminders.querySelector('h3').replaceChildren(button('Scheduled ›',showSchedules,'section-link'));const jobs=roomSchedules();if(!jobs.length)reminders.append(el('p','Nothing scheduled','muted'));for(const job of jobs.slice(0,3)){const item=button('',()=>showSchedule(job),'profile-task');item.append(el('span',job.prompt),el('small',scheduleLabel(job)));reminders.append(item)}
 const outputs=section('Outputs');outputs.querySelector('h3').replaceChildren(button('Outputs ›',showOutputs,'section-link'));let count=0;const photos=(state.images||[]).filter(i=>i.room===room).slice(0,4).map(i=>({...i,url:'/api/images/'+i.id}));if(photos.length){outputs.append(imageGallery(photos));count+=photos.length;}for(const output of (state.outputs||[]).filter(o=>o.room===room).slice(0,3)){outputs.append(outputLink(output));count++}if(!count)outputs.append(el('p','No outputs yet','muted'));
 root.append(card);const picture=avatar.querySelector('img');if(picture)CompanionGaze.attach(picture);if(focusIndex>=0)root.querySelectorAll('button,a')[focusIndex]?.focus({preventScroll:true});
}
document.addEventListener('keydown',e=>{if(e.key==='Escape'){document.body.classList.remove('sidebar-open');const trigger=!$('#dot-menu').hidden?$('#dot-actions'):!$('#composer-menu').hidden?$('#composer-more'):!$('#account-menu').hidden?$('#settings-nav'):null;closeMenus();if(trigger){trigger.focus();return}if(document.querySelector('dialog[open]'))return;if(profileOpen&&profileNarrow.matches)toggleProfile(false);else if(replyTo)clearReply();else if(profileOpen)toggleProfile(false)}});
document.addEventListener('pointerdown',e=>{if(replyTo&&$('#reply-thread')&&!e.target.closest('#reply-thread,dialog,#account-menu,#settings-nav,#dot-menu,#dot-actions,#profile-panel,#profile-scrim,#profile-toggle,#profile-options,.message-action,.view-replies'))clearReply(false)});
document.addEventListener('click',e=>{if(!e.target.closest('#composer-menu,#composer-more,#account-menu,#settings-nav,#dot-menu,#dot-actions,.reaction-picker,.message-action'))closeMenus()});

function uiIcon(name){
 const paths={calendar:'M8 3v4M16 3v4M7 5h10a3 3 0 0 1 3 3v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a3 3 0 0 1 3-3M8 13l3 3 5-7',compose:'M13 5H6a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-7M10 14l1-4L19 2l3 3-8 8-4 1Z',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',list:'M8 5h13M8 12h13M8 19h13M3 5h.01M3 12h.01M3 19h.01',clock:'M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0',folder:'M3 6h7l2 3h9v12H3z',picture:'M3 3h18v18H3zM3 17l6-6 4 4 3-3 5 5M8 7h.01',download:'M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4',file:'M5 3h9l5 5v13H5zM14 3v6h5M8 13h8M8 17h8',mic:'M9 10V5a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0ZM6 10v1a6 6 0 0 0 12 0v-1M12 17v4M9 21h6',browser:'M3 5h18v14H3zM3 9h18M6 7h.01M9 7h.01',computer:'M3 4h18v13H3zM8 21h8M12 17v4',reply:'M9 10 4 14l5 4M4 14h10a6 6 0 0 0 6-6V5',react:'M8 14a5 5 0 0 0 8 0M8 9h.01M16 9h.01',profile:'M10 5h10M10 12h10M10 19h10',send:'M12 19V5m-6 6 6-6 6 6',memory:'m12 3 9 9-9 9-9-9Z',activity:'M12 7v5l3 2'};
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.5');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');
 const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',paths[name]||'');svg.append(path);
 const circle=(cx,cy,r)=>{const c=document.createElementNS(svg.namespaceURI,'circle');c.setAttribute('cx',cx);c.setAttribute('cy',cy);c.setAttribute('r',r);svg.append(c)};
 if(name==='react'||name==='activity')circle(12,12,9);if(name==='profile')for(const y of [5,12,19])circle(4,y,1.5);return svg;
}
function typingIndicator(){const root=el('div',undefined,'working typing-bubble');root.setAttribute('role','status');root.setAttribute('aria-label','Thinking');const dots=el('div',undefined,'typing-dots');dots.setAttribute('aria-hidden','true');for(let i=0;i<3;i++)dots.append(el('span'));root.append(dots);return root}
$('#dictate').replaceChildren(uiIcon('mic'));$('#profile-options').replaceChildren(uiIcon('profile'));$('#send').replaceChildren(uiIcon('send'));
$('#memory-nav').replaceChildren(uiIcon('memory'),el('span','Memory'));$('#activity-nav').replaceChildren(uiIcon('activity'),el('span','Activity'));

$('#sidebar-scrim').onclick=()=>document.body.classList.remove('sidebar-open');

function restoreAvatar(node){const id=state.config?.avatar||'ember';node.replaceChildren();node.classList.add('has-portrait');const img=el('img');img.src=CompanionCharacter.path(id);img.alt='';node.append(img);CompanionCharacter.selectPreset(id)}
function taskLabel(task){return task.introduction?'Introduction':promptLabel(task.prompt)}
function promptLabel(prompt){return prompt.replace(/^Replying to [^\n]+:\n(?:>[^\n]*\n)+\n/,'')}

async function showTask(task,back=null){
 const rows=await api(`rooms/${task.room}/history`),content=el('div',undefined,'task-transcript');content.append(el('p',taskLabel(task),'task-prompt'));
 for(const row of rows.filter(x=>x.task===task.id)){const b=JSON.parse(row.body);if(b.role==='assistant'&&b.content)content.append(richMessage(b.content,'assistant'));if(b.tool_calls)for(const call of b.tool_calls){const result=rows.find(x=>{try{return JSON.parse(x.body).tool_call_id===call.id}catch{return false}});addTool(content,call.function.name,call.function.arguments,result?JSON.parse(result.body).content:null)}}
 showModal('Activity',[el('p',task.status==='done'?'Completed':task.status,'muted'),content],back);
}
async function showEarlier(r){const rows=await api(`rooms/${r.id}/history`),content=el('div',undefined,'task-transcript');for(const row of rows){const b=JSON.parse(row.body);if(['user','assistant'].includes(b.role)&&b.content&&!row.activity_only&&!(row.introduction&&b.role==='user'))content.append(richMessage(b.content,b.role))}showModal(r.title,[content]);}

function roomSchedules(){return(state.schedules||[]).filter(j=>j.room===room).sort((a,b)=>b.enabled-a.enabled||(a.enabled?a.due-b.due:b.due-a.due))}
function scheduleCompleted(job){return !job.enabled&&!job.interval&&!job.recurrence&&(state.schedule_runs||[]).some(r=>r.schedule===job.id&&r.occurrence===job.due)}
function scheduleLabel(job){if(!job.enabled)return scheduleCompleted(job)?'Completed':job.last_skip?.occurrence===job.due?'Skipped':'Paused';const r=job.recurrence;return new Date(job.due*1000).toLocaleString([],{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})+(r?' · '+(r.frequency==='weekly'?r.weekdays.map(d=>['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][d]).join(', '):'Daily')+' '+r.time+' '+r.timezone:job.interval?' · Repeats':'')}
function showSchedules(){if(state.desktop?.connected){openCollection('scheduled');return}const list=el('div',undefined,'schedule-list');for(const job of roomSchedules()){const row=button('',()=>showSchedule(job),'profile-task');row.append(el('span',job.prompt),el('small',scheduleLabel(job)));list.append(row)}if(!list.children.length)list.append(el('p','Nothing scheduled','muted'));list.append(el('p','Runs while Companion is open.','muted small'));showModal('Scheduled',[list])}
function showSchedule(job,editing=false,resumeAfterSave=false){
 const body=el('div',undefined,'schedule-detail'),completed=scheduleCompleted(job),current=()=>body.isConnected&&$('#modal').open;
 body.append(el('p',job.prompt,'schedule-title'),el('p',scheduleLabel(job),'muted'));
 if(editing){
  const form=el('form'),calendarDays=new Set(job.recurrence?.weekdays||[]);field(form,job.kind==='reminder'?'Reminder':'Task','task',job.prompt,'textarea');
  if(job.recurrence){field(form,'Local time','calendar_time',job.recurrence.time,'time');field(form,'Timezone','calendar_timezone',job.recurrence.timezone);if(job.recurrence.frequency==='weekly'){const days=el('fieldset',undefined,'schedule-weekdays');days.append(el('legend','Repeat on'));for(const [index,name] of ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].entries()){const day=button(name,()=>{calendarDays.has(index)?calendarDays.delete(index):calendarDays.add(index);day.setAttribute('aria-pressed',String(calendarDays.has(index)))},'schedule-weekday');day.setAttribute('aria-pressed',String(calendarDays.has(index)));day.setAttribute('aria-label',['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'][index]);days.append(day)}form.append(days)}}else{
  const date=new Date(Math.max(job.due*1000,Date.now()+60000)),local=new Date(date-date.getTimezoneOffset()*60000).toISOString().slice(0,16);field(form,'When','due',local,'datetime-local');
  const repeat=el('select');repeat.name='interval';repeat.setAttribute('aria-label','Repeat');
  const values=[[0,'Just once'],[3600,'Every hour'],[86400,'Every day'],[604800,'Every week']];if(!values.some(v=>v[0]===job.interval))values.push([job.interval,'Every '+Math.round(job.interval/60)+' minutes']);
  for(const [value,label] of values){const option=el('option',label);option.value=value;option.selected=value===job.interval;repeat.append(option)}const label=el('label','Repeat');label.append(repeat);form.append(label);}
  const catchup=el('select');catchup.name='catch_up';catchup.setAttribute('aria-label','When missed');for(const [value,label] of [['run_once','Run once when back'],['skip','Skip late occurrences']]){const option=el('option',label);option.value=value;option.selected=value===(job.catch_up||'run_once');catchup.append(option)}const catchLabel=el('label','When missed');catchLabel.append(catchup);form.append(catchLabel);const grace=field(form,'Late grace (seconds)','grace_seconds',String(job.grace_seconds??300),'number');grace.min=0;grace.max=86400;grace.closest('label').hidden=catchup.value!=='skip';catchup.onchange=()=>{grace.closest('label').hidden=catchup.value!=='skip'};
  const save=el('button',completed?'Schedule again':resumeAfterSave?'Resume':'Save','primary');save.type='submit';form.append(save,button('Cancel',()=>showSchedule(job)));
  form.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{const d=Object.fromEntries(new FormData(form)),timing=job.recurrence?{recurrence:{...job.recurrence,time:d.calendar_time,timezone:d.calendar_timezone,...(job.recurrence.frequency==='weekly'?{weekdays:[...calendarDays].sort((a,b)=>a-b)}:{})}}:{due:new Date(d.due).getTime()/1000,interval:Number(d.interval)};if(timing.recurrence?.frequency==='weekly'&&!timing.recurrence.weekdays.length)throw Error('Choose at least one weekday');await api(`schedules/${job.id}/edit`,{room:job.room,task:d.task,...timing,catch_up:d.catch_up,grace_seconds:Number(d.grace_seconds)});if(completed||resumeAfterSave)await api(`schedules/${job.id}/resume`,{room:job.room});await refresh();if(current())showSchedule(state.schedules.find(j=>j.id===job.id))}catch(error){toast(error.message)}finally{save.disabled=false}};body.append(form);
 }else{
  const actions=el('div',undefined,'schedule-actions');actions.append(button(completed?'Schedule again':'Edit',()=>showSchedule(job,true)));
  if(!completed)actions.append(button(job.enabled?'Pause':'Resume',async()=>{if(!job.enabled&&job.due*1000<=Date.now()){showSchedule(job,true,true);return}await api(`schedules/${job.id}/${job.enabled?'pause':'resume'}`,{room:job.room});await refresh();if(current())showSchedule(state.schedules.find(j=>j.id===job.id))}));
  actions.append(button(job.kind==='reminder'?'Remind me now':'Run now',async()=>{await api(`schedules/${job.id}/run`,{room:job.room});if(current())$('#modal').close();await refresh()}));body.append(actions);
 }
 const runs=(state.schedule_runs||[]).filter(r=>r.schedule===job.id);if(runs.length){body.append(el('h3','Previous runs'));for(const run of runs){const t=(state.tasks||[]).find(t=>t.id===run.task),row=button(new Date(run.created*1000).toLocaleString()+' · '+(run.status==='done'?'Completed':run.status)+(run.delivery?' · '+run.delivery:''),()=>{if(t)showTask(t,{label:'Reminder',run:()=>showSchedule(job)})},'schedule-run');row.disabled=!t;body.append(row)}}
 body.append(el('p','Runs while Companion is open.','muted small'));showModal(job.kind==='reminder'?'Reminder':'Scheduled task',[body],{label:'Scheduled',run:showSchedules});
}

function outputLink(output){
 const native=state.desktop?.connected&&window.webkit?.messageHandlers?.dotCompanion;
 if(!native){const a=button('',()=>openOutput(output),'output-file');a.setAttribute('aria-label','Open '+output.name);a.append(el('span','▤','file-icon'),el('span',output.name));return a}
 const card=el('div',undefined,'output-file-card'),a=button('',()=>openOutput(output),'output-file');
 a.setAttribute('aria-label','Open '+output.name);a.append(uiIcon(/\.html?$/i.test(output.name)?'browser':'file'),el('span',output.name));card.append(a);
 const save=button('',()=>native.postMessage({action:'saveOutput',output:output.id}),'output-save');
 save.setAttribute('aria-label','Save '+output.name);save.title='Save file';save.append(uiIcon('download'));card.append(save);return card;
}
async function openOutput(output){
 if(state.desktop?.connected&&window.webkit?.messageHandlers?.dotCompanion){window.webkit.messageHandlers.dotCompanion.postMessage({action:'openOutput',output:output.id});return}
 const panel=$('#output-panel'),origin=document.activeElement,loading=el('p','Loading…','muted');toggleProfile(false);panel.hidden=false;panel.replaceChildren(loading);
 try{
  const file=await api('outputs/'+encodeURIComponent(output.id)+'?preview=1'),bar=el('div',undefined,'output-toolbar'),title=el('span',file.name),download=el('a','Download'),close=button('×',()=>{panel.hidden=true;panel.replaceChildren();restoreFocus(origin)},'output-close');close.setAttribute('aria-label','Close output preview');download.href='/api/outputs/'+encodeURIComponent(output.id);download.setAttribute('download',file.name);bar.append(title);if(!loading.isConnected||panel.hidden)return;
  const content=el('div',undefined,'output-body'),source=el('pre',file.content,'output-content');
  if(/\.(md|markdown)$/i.test(file.name)){const preview=richMessage(file.content,'assistant');preview.className='output-markdown';const toggle=button('View source',()=>{const showSource=source.hidden;source.hidden=!showSource;preview.hidden=showSource;toggle.textContent=showSource?'Preview':'View source'});source.hidden=true;bar.append(toggle);content.append(preview)}
  content.append(source);bar.append(download,close);panel.replaceChildren(bar,content);close.focus();
 }catch(e){if(loading.isConnected&&!panel.hidden)panel.replaceChildren(el('p',e.message),button('Close',()=>{panel.hidden=true;restoreFocus(origin)}))}
}

async function showComputer(){
 const pending=el('p','Checking access…','muted');settingsDialog('This computer',[pending]);$('#modal').dataset.computer='true';
 const current=()=>pending.isConnected&&$('#modal').open;
 try{
  const status=await api('computer/status');if(!current())return;const body=el('div',undefined,'computer-setup');
  if(status.custom){body.append(el('p',status.message));}
  else if(status.error||status.supported===false){body.append(el('p',status.error||'Computer control is not available on this system.'));}
  else{
   body.append(el('p','Let '+state.config.name+' work in your apps.','muted'));
   for(const [key,label] of [['screen','See your screen'],['accessibility','Control your apps']]){
    const permissionState=status.permission_states?.[key],granted=!!status.permissions?.[key],row=el('div',undefined,'permission-row');row.append(el('span',label));
    const action=button(granted?'Allowed':permissionState==='denied'||permissionState==='stale_grant'?'Open settings':'Allow',async()=>{action.disabled=true;try{await api('computer/permissions',{permission:key});if(action.isConnected&&$('#modal').open)await showComputer()}finally{action.disabled=false}},granted?'permission-ok':'secondary');action.disabled=granted;row.append(action);body.append(row);
   }
   if(!status.ready){const states=Object.values(status.permission_states||{});body.append(el('p',states.includes('restart_required')?'Quit and reopen Companion after granting access.':states.includes('stale_grant')?'macOS reports access, but screen capture failed. Review Screen Recording and check again.':'Approve access in macOS, then check again.','muted small'));}
  }
  const actions=el('div',undefined,'schedule-actions');actions.append(button('Check again',showComputer));
  const enabled=state.config.computer_enabled;
  const connect=button(enabled?'Disconnect':'Connect',async()=>{await api('settings',{computer_enabled:!enabled});await refresh();if(connect.isConnected&&$('#modal').open)await showComputer()},'primary');connect.disabled=!enabled&&!status.ready&&!status.custom;actions.append(connect);body.append(actions);
  body.append(el('p','Actions still ask for your approval.','muted small'));settingsDialog('This computer',[body]);$('#modal').dataset.computer='true';
 }catch(error){if(current())settingsDialog('This computer',[el('p',error.message),button('Try again',showComputer)])}
}

async function showRename(){
 const form=el('form',undefined,'rename-form'),input=el('input');input.value=state.config.name||'Dot';input.maxLength=40;input.required=true;input.setAttribute('aria-label','Companion name');
 const actions=el('div',undefined,'appearance-actions');actions.append(button('Cancel',()=>$('#modal').close()),button('Save',()=>form.requestSubmit(),'primary'));form.append(input,actions);
 form.onsubmit=async e=>{e.preventDefault();const name=input.value.trim();if(!name)return;try{await api('settings',{name});await refresh();$('#modal').close()}catch(error){toast(error.message)}};
 showModal('Rename',[form]);input.focus();input.select();
}
async function showAppearance(){
 const characters=await CompanionCharacter.catalog,previous=document.activeElement,dialog=el('dialog',undefined,'appearance-dialog');dialog.setAttribute('aria-label','Customize companion');
 let selected=state.config.avatar||'ember';const close=button('×',()=>dialog.close(),'appearance-close');close.setAttribute('aria-label','Close customization');
 const title=el('h2','Customize your companion'),hero=el('div',undefined,'appearance-hero'),portrait=el('img');portrait.alt='Selected character';portrait.src=CompanionCharacter.path(selected);const portraitStage=el('div',undefined,'portrait-stage');portraitStage.append(portrait);hero.append(portraitStage);let disposeGaze=()=>{};requestAnimationFrame(()=>{disposeGaze=CompanionGaze.attach(portrait)});dialog.addEventListener('close',()=>disposeGaze());
 const form=el('form'),label=el('label','Name','sr-only'),name=el('input');name.id='appearance-name';label.htmlFor=name.id;name.value=state.config.name||'Dot';name.maxLength=40;name.required=true;name.autocomplete='off';name.setAttribute('aria-label','Companion name');
 const error=el('p','','settings-error appearance-error');error.id='appearance-name-error';error.setAttribute('role','alert');error.hidden=true;name.setAttribute('aria-describedby',error.id);name.setAttribute('aria-invalid','false');
 const validateName=()=>{const valid=!!name.value.trim();name.setAttribute('aria-invalid',String(!valid));error.hidden=valid;error.textContent=valid?'':'Enter a name for your companion.';return valid};
 name.oninput=()=>{if(name.getAttribute('aria-invalid')==='true')validateName()};name.oninvalid=e=>{e.preventDefault();validateName();name.focus()};
 const grid=el('div',undefined,'avatar-grid');grid.setAttribute('role','group');grid.setAttribute('aria-label','Choose a character');
 for(const c of characters){const pick=button('',()=>{disposeGaze();selected=c.id;portrait.src=c.src;disposeGaze=CompanionGaze.attach(portrait);portrait.alt=c.name;for(const b of grid.children)b.setAttribute('aria-pressed',String(b===pick));if(!matchMedia('(prefers-reduced-motion: reduce)').matches)portrait.animate([{opacity:.4,transform:'scale(.94)'},{opacity:1,transform:'scale(1)'}],{duration:200,easing:'ease-out'})},'avatar-choice');pick.setAttribute('aria-label',c.name);pick.setAttribute('aria-pressed',String(c.id===selected));const img=el('img');img.src=c.src;img.alt='';img.loading='lazy';img.draggable=false;pick.append(img,el('span',c.name));grid.append(pick)}
 const actions=el('div',undefined,'appearance-actions'),cancel=button('Cancel',()=>dialog.close()),save=el('button','Save','primary');save.type='submit';actions.append(cancel,save);const choices=el('section',undefined,'appearance-choices'),preview=el('section',undefined,'appearance-preview');choices.append(title,el('h3','Characters'),grid);preview.append(label,name,error,hero,actions);form.append(choices,preview);dialog.append(close,form);document.body.append(dialog);dialog.showModal();name.focus();
 form.onsubmit=async e=>{e.preventDefault();if(!validateName()){name.focus();return}save.disabled=true;cancel.disabled=true;close.disabled=true;try{await api('settings',{name:name.value.trim(),avatar:selected});await refresh();CompanionCharacter.restorePortrait();dialog.close();toast('Appearance saved')}catch(e){toast(e.message)}finally{save.disabled=false;cancel.disabled=false;close.disabled=false}};
 dialog.oncancel=e=>{if(save.disabled)e.preventDefault()};dialog.onclose=()=>{dialog.remove();restoreFocus(previous)};
}
function showOutputs(){if(state.desktop?.connected){openCollection('artifacts');return}const contents=el('div',undefined,'outputs-library'),files=(state.outputs||[]).filter(o=>o.room===room),images=(state.images||[]).filter(o=>o.room===room).map(i=>({...i,url:'/api/images/'+i.id}));if(files.length){contents.append(el('h3','Files'));for(const file of files)contents.append(button(file.name,()=>{$('#modal').close();openOutput(file)},'output-file'))}if(images.length){contents.append(el('h3','Photos'),imageGallery(images))}if(!files.length&&!images.length)contents.append(el('p','Your files and photos will appear here.','muted'));showModal('Outputs',[contents])}

function markdownTable(data,inline){
 const root=el('div',undefined,'markdown-table'),scroller=el('div',undefined,'table-scroll'),table=el('table');scroller.setAttribute('role','region');scroller.setAttribute('aria-label','Scrollable table');scroller.tabIndex=0;
 const head=el('thead'),body=el('tbody'),row=el('tr');data.headers.forEach((value,i)=>{const cell=el('th');cell.scope='col';cell.style.textAlign=data.align[i];inline(cell,value);row.append(cell)});head.append(row);
 for(const values of data.rows){const row=el('tr');values.forEach((value,i)=>{const cell=el('td');cell.style.textAlign=data.align[i];inline(cell,value);row.append(cell)});body.append(row)}table.append(head,body);scroller.append(table);
 const controls=el('div',undefined,'table-actions');const copy=button('Copy',async()=>{const text=[...table.rows].map(row=>[...row.cells].map(cell=>cell.textContent).join('\t')).join('\n');await navigator.clipboard.writeText(text);copy.textContent='Copied';setTimeout(()=>copy.textContent='Copy',1500)});copy.setAttribute('aria-label','Copy table');
 const expand=button('Expand',()=>{const dialog=el('dialog',undefined,'table-preview');dialog.setAttribute('aria-label','Table preview');const close=button('×',()=>dialog.close(),'table-preview-close');close.setAttribute('aria-label','Close table preview');const content=el('div',undefined,'table-scroll');content.tabIndex=0;content.setAttribute('role','region');content.setAttribute('aria-label','Scrollable table');content.append(table.cloneNode(true));dialog.append(close,content);document.body.append(dialog);dialog.onclose=()=>{dialog.remove();expand.focus()};dialog.showModal()});expand.setAttribute('aria-label','Expand table');controls.append(copy,expand);root.append(scroller,controls);return root;
}

window.addEventListener('focus',()=>{if($('#modal').open&&$('#modal').dataset.computer==='true')showComputer();});

for(const id of ['account-menu','dot-menu','composer-menu']){const menu=$('#'+id);menu.addEventListener('keydown',e=>{if(e.target.closest('.select-control'))return;const items=[...menu.querySelectorAll('button:not(:disabled)')],i=items.indexOf(document.activeElement);if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();items[e.key==='Home'?0:e.key==='End'?items.length-1:(i+(e.key==='ArrowDown'?1:-1)+items.length)%items.length]?.focus();}});}
for(const [id,icon] of [['account-settings','general'],['account-memory','memory'],['account-activity','clock'],['dot-rename','edit'],['dot-customize','picture'],['dot-scheduled','clock'],['dot-connections','connections']])$('#'+id).prepend(settingIcon(icon));

$('#dictate').onclick=toggleDictation;

function renderHarnessProgress(event){
 const box=taskMessages(event.task);let detail=box.querySelector('.coding-progress');
 if(!detail){detail=el('details',undefined,'tool coding-progress');detail.append(el('summary','Coding agent'),el('pre',''));box.append(detail)}
 const data=event.data,summary=detail.querySelector('summary'),text=detail.querySelector('pre');
 if(data.type==='text')text.textContent=(text.textContent+(data.text||'')).slice(-8000);
 if(data.type==='progress')summary.textContent=({commandExecution:'Running a command',fileChange:'Editing project files',agentMessage:'Coding agent'})[data.action]||'Coding agent';
}

function reviewDelivery(item){
 const preview=el('blockquote',item.preview||({'telegram.image':'Image','approval':'Approval request','question':'Question','message.reaction':'Reaction'})[item.kind]||'Task update','delivery-preview');
 const when=el('p',item.created?dateLabel(new Date(item.created*1000)):'','connection-hint');
 const text=el('p','Check your Telegram chat before marking this message as received. This will not send it again.','connection-hint');
 const error=el('p','','settings-error');error.setAttribute('role','alert');
 const confirm=button('It arrived',async()=>{confirm.disabled=true;try{await api('deliveries/'+item.event+'/confirm',{destination:item.destination,received:true});if(confirm.isConnected&&$('#modal').open)$('#modal').close();await refresh()}catch(e){if(confirm.isConnected)error.textContent=e.message}finally{confirm.disabled=false}},'primary');
 const actions=el('div',undefined,'settings-editor-actions');actions.append(button('Keep unconfirmed',()=>$('#modal').close()),confirm);
 settingsDialog('Did this message arrive?',[when,preview,text,error,actions]);
}

async function showUsage(){
 const body=el('div',undefined,'usage-history');body.append(el('p','Loading…','connection-hint'));settingsDialog('Model usage',[body]);
 try{const data=await api('usage');if(!body.isConnected)return;body.replaceChildren();body.append(el('p','Recent model requests. Unreported tokens stay unknown.','connection-hint'));
 if(!data.requests.length)body.append(el('p','No requests yet.'));
 for(const item of data.requests){const r=el('div',undefined,'setting-row'),label=el('div',undefined,'setting-label');label.append(el('span',item.model,'setting-title'),el('span',new Date(item.created*1000).toLocaleString()+' · '+item.status+' · '+item.seconds+'s','setting-description'));r.append(label,el('span',(item.input_tokens??'?')+' in / '+(item.output_tokens??'?')+' out','muted'));body.append(r);}
 }catch(error){if(body.isConnected)body.replaceChildren(el('p',error.message,'settings-error'));}
}

function desktopTaskCard(job){
 const labels={queued:'Preparing coding session',running:'Working',waiting:'Needs your input',done:'Completed',review:'Review result',failed:'Couldn’t finish',cancelled:'Stopped',interrupted:'Needs review'};
 const card=button('',()=>{if(job.conversation)window.webkit?.messageHandlers?.dotCompanion?.postMessage({action:'openTask',job:job.id,conversation:job.conversation})},'desktop-task-card');
 card.dataset.desktopJob=job.id;card.disabled=!job.conversation;card.title=labels[job.status]||job.status;
 card.setAttribute('aria-label',(labels[job.status]||job.status)+': '+job.title);
 const mark=el('span',job.status==='done'?'✓':['failed','interrupted'].includes(job.status)?'!':'','desktop-task-mark');if(['queued','running'].includes(job.status))mark.classList.add('spinning');
 card.append(mark,el('span',job.title,'desktop-task-title'),el('span','›','desktop-task-chevron'));return card;
}
function renderDesktopStatus(){
 if(!state.desktop?.connected)return;
 document.body.classList.add('desktop-embedded');
 let status=$('#desktop-status');if(!status){status=el('div',undefined,'desktop-status');status.id='desktop-status';status.setAttribute('role','status');$('#profile-toggle').after(status)}
 const job=(state.desktop.jobs||[]).find(j=>j.room===room&&['queued','running','waiting'].includes(j.status));
 const label=job?({queued:'Preparing coding session',running:job.activity||'Working on your task',waiting:'Needs your input'})[job.status]:'';
 if(status.textContent!==label){status.textContent=label;status.classList.toggle('shimmer',job?.status!=='waiting');if(!matchMedia('(prefers-reduced-motion: reduce)').matches&&label)status.animate([{opacity:0,transform:'translate(-50%,3px)'},{opacity:1,transform:'translate(-50%,0)'}],{duration:250,easing:'ease-out'})}
 status.hidden=!label;
 window.webkit?.messageHandlers?.dotCompanion?.postMessage({action:'profile',onboarding_complete:state.config.onboarding_complete===true,name:state.config.name,avatar:state.config.avatar});
}
