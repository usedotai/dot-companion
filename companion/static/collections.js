let collectionQuery='',collectionFilter='all',collectionView=localStorage.getItem('artifact-view')||'grid',collectionItems=[],desktopCatalog={projects:[],items:[]},collectionSelection=null,collectionRequest=0,collectionLayoutCleanup=null,projectSort='updated',projectAscending=false;
const collectionPages=new Set(['scheduled','artifacts','projects']);
function hostAction(action,data={}){window.webkit?.messageHandlers?.dotCompanion?.postMessage({action,...data})}
function collectionIcon(name){return uiIcon(({scheduled:'calendar',artifacts:'file',projects:'folder',image:'picture',link:'browser',file:'file'})[name]||name)}
function collectionDate(seconds){return new Date(seconds*1000).toLocaleDateString([],{month:'short',day:'numeric'})}
async function openCollection(which){
 if(!collectionPages.has(which))return;
 collectionQuery='';collectionFilter='all';collectionSelection=null;
 openPage(which);hostAction('catalog');
 if(which==='artifacts')await loadCollection();
}
async function loadCollection(){const ticket=++collectionRequest;try{const result=await api('library');if(ticket!==collectionRequest)return;collectionItems=result.items||[];if(page==='artifacts')renderPage()}catch(e){if(page==='artifacts')toast(e.message)}}
let desktopNavigation=0;
window.dotDesktopNavigate=async which=>{
 const ticket=++desktopNavigation;await window.dotCompanionReady;if(ticket!==desktopNavigation)return;
 $('#modal').close();
 if(which!=='chat'){
  suspendOnboarding();
  if(typeof customizePages!=='undefined'&&customizePages.has(which))return openCustomize(which);
  return openCollection(which);
 }
 if(resumeOnboarding())return;
 const companion=await api('companion',{});if(ticket!==desktopNavigation)return;
 await refresh();if(ticket!==desktopNavigation)return;
 return selectRoom(companion.id,{isCurrent:()=>ticket===desktopNavigation});
};
window.dotDesktopCatalog=data=>{desktopCatalog=data;if(collectionPages.has(page))renderPage()};
function filteredCollection(items){const query=collectionQuery.trim().toLocaleLowerCase();return items.filter(item=>(collectionFilter==='all'||item.kind===collectionFilter)&&(!query||[item.name,item.origin,item.url].filter(Boolean).join(' ').toLocaleLowerCase().includes(query)))}
function collectionSearch(root,label){const search=el('input');search.type='search';search.placeholder='Search';search.value=collectionQuery;search.setAttribute('aria-label',label);search.className='collection-search';search.oninput=()=>{collectionQuery=search.value;renderCollectionContents(root);if(page==='scheduled'){const replacement=root.querySelector('.collection-search');replacement?.focus()}};return search}
function renderCollection(root){
 collectionLayoutCleanup?.();collectionLayoutCleanup=null;
 root.classList.remove('utility-page','settings-page');root.classList.add('collection-page');document.body.classList.add('in-collection');
 root.classList.toggle('scheduled-page',page==='scheduled');
 if(page==='scheduled'){root.append(el('div',undefined,'collection-contents'));renderCollectionContents(root);return}
 const header=el('div',undefined,'collection-heading');header.append(el('h1',({scheduled:'Scheduled tasks',artifacts:'Artifacts',projects:'Projects'})[page]));
 if(page==='scheduled')header.append(button('New task',()=>scheduleEditor(),'collection-primary'));
 if(page==='projects')header.append(collectionSearch(root,'Search projects'),button('+ Create',()=>hostAction('newProject'),'collection-primary')); 
 root.append(header);
 const toolbar=el('div',undefined,'collection-toolbar'),tabs=el('div',undefined,'collection-tabs');tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label',page==='artifacts'?'Artifact types':'Filter '+page);
 const choices=page==='artifacts'?[['all','All'],['file','Files'],['image','Images'],['link','Links']]:page==='scheduled'?[['all','All'],['active','Active'],['paused','Paused'],['completed','Completed']]:[['all','All projects']];
 for(const [id,title] of choices){const b=button(title,()=>{collectionFilter=id;if(id==='image')collectionView='grid';renderPage()});b.setAttribute('role','tab');b.setAttribute('aria-selected',String(collectionFilter===id));tabs.append(b)}
 toolbar.append(tabs,collectionSearch(root,'Search '+page));
 if(page==='artifacts'){const views=el('div',undefined,'collection-views');for(const [id,label] of [['grid','Grid view'],['list','List view']]){const b=button('',()=>{collectionView=id;localStorage.setItem('artifact-view',id);renderPage()});b.append(uiIcon(id));b.setAttribute('aria-label',label);b.setAttribute('aria-pressed',String(collectionView===id));views.append(b)}toolbar.append(views)}
 if(page!=='projects')root.append(toolbar);root.append(el('div',undefined,'collection-contents'));renderCollectionContents(root);
}
function collectionEmpty(root,title,description,icon){const empty=el('div',undefined,'collection-empty');empty.append(collectionIcon(icon),el('h2',title),el('p',description));root.append(empty);return empty}
function renderCollectionContents(root){
 const contents=root.querySelector('.collection-contents');if(!contents)return;collectionLayoutCleanup?.();collectionLayoutCleanup=null;contents.replaceChildren();
 if(page==='scheduled'){renderScheduleCollection(contents);return}
 if(page==='projects'){renderProjectCollection(contents);return}
 const items=filteredCollection([...collectionItems,...desktopCatalog.items].sort((a,b)=>b.created-a.created));
 if(!items.length){collectionEmpty(contents,collectionQuery?'No matches':'Your work, in one place',collectionQuery?'Try a different search.':'Files, images and links from your conversations appear here.','artifacts');return}
 const imageOnly=collectionFilter==='image'&&collectionView==='grid';
 const list=el('div',undefined,'artifact-collection '+collectionView+(imageOnly?' image-masonry':''));list.setAttribute('aria-label','Artifacts');
 for(const item of items){const card=el('article',undefined,'artifact-item'+(item.kind==='image'?' is-image':'')),open=button('',()=>openLibraryItem(item),'artifact-open');open.setAttribute('aria-label','Open '+item.name);
  const visual=el('span',undefined,'artifact-visual');if(item.thumbnail){const image=el('img');image.src=item.thumbnail;image.alt='';image.loading='lazy';image.onerror=()=>{visual.replaceChildren(collectionIcon('picture'));visual.classList.add('image-unavailable');visual.setAttribute('aria-label','Image unavailable')};visual.append(image)}else visual.append(collectionIcon(item.kind));
  const copy=el('span',undefined,'artifact-copy');copy.append(el('strong',item.name),el('small',item.kind==='link'?new URL(item.url).hostname:(item.origin||'Companion')));open.append(visual,copy);card.append(open,el('time',collectionDate(item.created)));
  const more=button('⋯',()=>libraryItemMenu(item,more),'artifact-more');more.setAttribute('aria-label','Actions for '+item.name);card.append(more);list.append(card)
 }contents.append(list);if(imageOnly)collectionLayoutCleanup=mountImageMasonry(list); 
}
function openLibraryItem(item){
 if(item.native){hostAction('openLibraryItem',{id:item.id});return}
 if(item.kind==='file'){openOutput({id:item.output,name:item.name});return}
 if(item.kind==='image'){const images=filteredCollection(collectionItems).filter(i=>i.kind==='image');const selected=images.findIndex(i=>i.id===item.id);const ordered=selected<0?[item]:images;openImageGallery(ordered.map(i=>({url:i.thumbnail,title:i.name,source_url:i.source_url,credit:i.credit})),Math.max(0,selected));return}
 if(item.kind==='link'){const a=el('a');a.href=item.url;a.target='_blank';a.rel='noopener noreferrer';a.click()}
}
function libraryItemMenu(item,anchor){const actions=el('div',undefined,'library-actions');actions.append(button('Open',()=>{closeCollectionMenu();$('#modal').close();openLibraryItem(item)}));
 if(item.output&&state.desktop?.connected)actions.append(button('Save file…',()=>{hostAction('saveOutput',{output:item.output});closeCollectionMenu();$('#modal').close()}));
 if(item.native)actions.append(button('Open source chat',()=>{closeCollectionMenu();$('#modal').close();hostAction('openLibraryChat',{id:item.id})}));
 else if(item.room)actions.append(button('Open source chat',()=>openArtifactChat(item)));
 if(anchor)collectionMenu(anchor,actions);else showModal(item.name,[actions]);}
async function openArtifactChat(item){const ticket=++desktopNavigation;closeCollectionMenu();$('#modal').close();await selectRoom(item.room,{isCurrent:()=>ticket===desktopNavigation});if(ticket!==desktopNavigation)return;hostAction('companionChatSelected');const task=state.tasks.find(t=>t.id===item.task);if(task)showTask(task)}
function scheduleKind(job){return job.enabled?'active':scheduleCompleted(job)?'completed':'paused'}
const scheduleExamples=[
 {icon:'📖',title:'Find weekend reads',detail:'A few great articles for Saturday morning.',prompt:'Find three thoughtful articles for my weekend reading. Include a short summary and a link for each.',frequency:'weekly',day:5,time:'09:00'},
 {icon:'🎟️',title:'Find concerts',detail:'Keep an eye out for live music near me.',prompt:'Find upcoming concerts in my city that match my music interests. Include dates, venues and official ticket links. Ask me for my city and music preferences if you do not know them.',frequency:'weekly',day:3,time:'17:00'},
 {icon:'🎉',title:'Plan my weekend',detail:'Fresh ideas for places to go and things to do.',prompt:'Suggest three things to do this weekend near me, using my preferences. Include opening times and official links. Ask for my city if you do not know it.',frequency:'weekly',day:3,time:'17:00'},
 {icon:'🌱',title:'Check on my plants',detail:'A little reminder to help them thrive.',prompt:'Check whether your plants need water and a little care.',kind:'reminder',frequency:'weekly',day:6,time:'10:00'},
 {icon:'☕',title:'Take a breather',detail:'A gentle nudge to step away from the screen.',prompt:'Take a short break, stretch and rest your eyes.',kind:'reminder',frequency:'weekdays',time:'15:00'},
 {icon:'🗂️',title:'Review my projects',detail:'Pick up where I left off each Monday.',prompt:'Review my project conversations and summarize unfinished work and the next useful step for each.',frequency:'weekly',day:0,time:'09:00'}
];
function scheduleLanding(){
 const landing=el('section',undefined,'schedule-landing'),intro=el('div',undefined,'schedule-landing-intro');
 intro.append(collectionIcon('scheduled'),el('h1','Schedule a task'),el('p','Let Dot take care of ongoing tasks for you.'));landing.append(intro);
 const examples=el('div',undefined,'schedule-examples');for(const example of scheduleExamples){const b=button('',()=>scheduleEditor(example.prompt,example.kind||'task',example));const icon=el('span',example.icon,'schedule-example-icon');icon.setAttribute('aria-hidden','true');const copy=el('span',undefined,'schedule-example-copy');copy.append(el('strong',example.title),el('span',example.detail));b.append(icon,copy);examples.append(b)}landing.append(examples);return landing;
}
function renderScheduleCollection(contents){
 const jobs=filteredCollection((state.schedules||[]).map(j=>({...j,name:j.prompt,originalKind:j.kind,kind:scheduleKind(j)})));
 const layout=el('div',undefined,'schedule-workspace'),list=el('aside',undefined,'schedule-index'),detail=el('section',undefined,'schedule-inspector');
 const title=button('Scheduled',()=>{collectionSelection=null;renderCollectionContents($('#page'))},'schedule-home');list.append(title,button('+ New task',()=>scheduleEditor(),'schedule-new'),collectionSearch($('#page'),'Search scheduled tasks'));
 const filters=el('div',undefined,'schedule-filters');for(const [id,label] of [['all','All'],['active','Active'],['paused','Paused'],['completed','Completed']]){const b=button(label,()=>{collectionFilter=id;collectionSelection=null;renderCollectionContents($('#page'))});b.setAttribute('aria-pressed',String(collectionFilter===id));filters.append(b)}list.append(filters);
 const selected=jobs.find(j=>j.id===collectionSelection);
 for(const job of jobs){const b=button('',()=>{collectionSelection=job.id;renderCollectionContents($('#page'))},'schedule-index-row');b.setAttribute('aria-pressed',String(selected?.id===job.id));const copy=el('span',undefined,'schedule-row-copy');copy.append(el('span',job.prompt),el('small',scheduleLabel(job)));b.append(copy);list.append(b)}
 if(!jobs.length&&(collectionQuery||collectionFilter!=='all'))list.append(el('p','No tasks found','collection-muted'));
 if(!selected){detail.classList.add('showing-landing');detail.append(scheduleLanding())}else{
 detail.append(el('span',selected.originalKind==='reminder'?'Reminder':'Scheduled task','collection-eyebrow'),el('h2',selected.prompt),el('p',scheduleLabel(selected),'collection-muted'));
 const actions=el('div',undefined,'collection-detail-actions');actions.append(button('Edit',()=>showSchedule({...selected,kind:selected.originalKind},true)));
 if(selected.kind!=='completed')actions.append(button(selected.enabled?'Pause':'Resume',async()=>{if(!selected.enabled&&selected.due*1000<=Date.now()){showSchedule({...selected,kind:selected.originalKind},true,true);return}await api(`schedules/${selected.id}/${selected.enabled?'pause':'resume'}`,{room:selected.room});await refresh()}));
 actions.append(button(selected.originalKind==='reminder'?'Remind me now':'Run now',async()=>{await api(`schedules/${selected.id}/run`,{room:selected.room});await refresh()}));detail.append(actions);
 detail.append(el('h3','Previous runs'));const runs=(state.schedule_runs||[]).filter(r=>r.schedule===selected.id);if(!runs.length)detail.append(el('p','No runs yet','collection-muted'));
 for(const run of runs){const row=button('',()=>{const t=state.tasks.find(t=>t.id===run.task);if(t)showTask(t)},'schedule-history');row.disabled=!state.tasks.some(t=>t.id===run.task);row.append(el('span',new Date(run.created*1000).toLocaleString()),el('small',run.status==='done'?'Completed':run.status));if(run.delivery)row.append(el('small',run.delivery));if(run.error)row.append(el('small',run.error,'collection-error'));detail.append(row)}
 detail.append(el('p','Runs while Dot Desktop is open.','collection-footnote'))}
 layout.append(list,detail);contents.append(layout)
}
function scheduleEditor(prompt='',kind='task',defaults={}){
 const form=el('form',undefined,'schedule-create');const instructions=field(form,'Instructions','prompt',prompt,'textarea');instructions.placeholder='Instructions…';instructions.required=true;instructions.maxLength=40000;
 const mode=el('select');mode.name='repeat';mode.setAttribute('aria-label','Repeat');for(const [v,t] of [['once','Does not repeat'],['daily','Every day'],['weekdays','Weekdays'],['weekly','Every week']]){const o=el('option',t);o.value=v;mode.append(o)}const modeRow=el('label',undefined,'schedule-form-row');modeRow.append(el('span','Repeat'),mode);form.append(modeRow);
 const when=new Date(Date.now()+3600000);when.setMinutes(0,0,0);if(when<=new Date())when.setHours(when.getHours()+1);
 const local=new Date(when.getTime()-when.getTimezoneOffset()*60000).toISOString().slice(0,16),date=field(form,'When','due',local,'datetime-local'),clock=field(form,'Time','time',local.slice(11),'time');clock.parentElement.hidden=true;
 const zone=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';const timezone=el('p',zone,'schedule-zone');form.append(timezone);
 const days=new Set([(when.getDay()+6)%7]),week=el('div',undefined,'schedule-weekdays');week.hidden=true;for(const [i,name] of ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].entries()){const day=button(name,()=>{days.has(i)?days.delete(i):days.add(i);day.setAttribute('aria-pressed',String(days.has(i)))});day.setAttribute('aria-pressed',String(days.has(i)));week.append(day)}form.append(week);
 if(defaults.frequency){mode.value=defaults.frequency;clock.value=defaults.time||'09:00';if(Number.isInteger(defaults.day)){days.clear();days.add(defaults.day);[...week.children].forEach((b,i)=>b.setAttribute('aria-pressed',String(days.has(i))))}}
 mode.onchange=()=>{date.parentElement.hidden=mode.value!=='once';clock.parentElement.hidden=mode.value==='once';week.hidden=mode.value!=='weekly'};
 mode.onchange();const timing=el('div',undefined,'schedule-timing');timing.append(modeRow,date.parentElement,clock.parentElement,timezone,week);form.append(timing);
 const advanced=el('details',undefined,'schedule-advanced');advanced.append(el('summary','Advanced'));const type=el('select');type.name='kind';type.setAttribute('aria-label','Task type');for(const [v,t] of [['task','Run a task'],['reminder','Send a reminder']]){const o=el('option',t);o.value=v;type.append(o)}type.value=kind;const typeRow=el('label',undefined,'schedule-form-row');typeRow.append(el('span','Type'),type);advanced.append(typeRow);form.append(advanced,el('p','Runs while Dot Desktop is open.','collection-footnote'));
 const error=el('p','','collection-error');error.setAttribute('role','alert');const footer=el('div',undefined,'collection-form-actions'),cancel=button('Cancel',()=>$('#modal').close()),save=el('button','Create','primary');save.type='submit';const updateCreate=()=>{save.disabled=!instructions.value.trim()};instructions.addEventListener('input',updateCreate);updateCreate();footer.append(cancel,save);form.append(error,footer);
 form.onsubmit=async e=>{e.preventDefault();save.disabled=true;error.textContent='';try{const data={room,prompt:instructions.value.trim(),kind:type.value};if(mode.value==='once')data.due=new Date(date.value).getTime()/1000;else{data.recurrence={frequency:mode.value==='daily'?'daily':'weekly',time:clock.value,timezone:zone};if(mode.value!=='daily')data.recurrence.weekdays=mode.value==='weekdays'?[0,1,2,3,4]:[...days]};const result=await api('schedules',data);if(form.isConnected){$('#modal').close();collectionSelection=result.id;collectionFilter='all'}await refresh()}catch(e){error.textContent=e.message}finally{updateCreate()}};
 showModal('Schedule a task',[form]);
}
function projectUpdated(project){return Math.max(0,...project.chats.map(chat=>chat.updated||0))}
function sortedProjects(projects){return filteredCollection(projects.map(p=>({...p,kind:'project'}))).sort((a,b)=>(projectAscending?1:-1)*(projectSort==='name'?a.name.localeCompare(b.name):projectUpdated(a)-projectUpdated(b)))}
function renderProjectCollection(contents){const projects=sortedProjects(desktopCatalog.projects);
 if(!projects.length){const empty=collectionEmpty(contents,collectionQuery?'No matching projects':'A place for your next idea',collectionQuery?'Try a different name.':'Keep your files and coding chats together.','projects');if(!collectionQuery)empty.append(button('Create project',()=>hostAction('newProject'),'collection-primary'));return}
 const list=el('div',undefined,'project-collection'),labels=el('div',undefined,'project-column-headings');for(const [key,label] of [['name','Name'],['updated','Updated']]){const sort=button(label+(projectSort===key?(projectAscending?' ↑':' ↓'):''),()=>{projectAscending=projectSort===key?!projectAscending:key==='name';projectSort=key;renderCollectionContents($('#page'))});sort.setAttribute('aria-label','Sort by '+label);labels.append(sort)}list.append(labels);
 for(const project of projects){const card=el('article',undefined,'project-collection-card'),head=button('',()=>{collectionSelection=collectionSelection===project.id?null:project.id;renderCollectionContents($('#page'))},'project-collection-heading');head.setAttribute('aria-expanded',String(collectionSelection===project.id));head.append(collectionIcon('projects'),el('strong',project.name));head.title=project.available?'Show chats in '+project.name:'Folder unavailable';card.append(head);
 const updated=projectUpdated(project);card.append(el('time',project.available?(updated?collectionDate(updated):''): 'Unavailable','project-updated'));
 const actions=el('div',undefined,'project-collection-actions');const more=button('⋯',()=>{const menu=el('div',undefined,'library-actions');const open=button('Open project',()=>{closeCollectionMenu();hostAction('openProject',{id:project.id})});open.disabled=!project.available;menu.append(open);collectionMenu(more,menu)},'project-more');more.setAttribute('aria-label','Actions for '+project.name);const fresh=button('',()=>hostAction('newProjectChat',{id:project.id}));fresh.append(uiIcon('compose'));fresh.setAttribute('aria-label','New chat in '+project.name);fresh.title='New chat';fresh.disabled=!project.available;actions.append(more,fresh);card.append(actions);
 if(collectionSelection===project.id){const chats=el('div',undefined,'project-chats');for(const chat of [...project.chats].sort((a,b)=>b.updated-a.updated)){const row=button('',()=>hostAction('openProjectChat',{project:project.id,conversation:chat.id}));row.append(el('span',chat.title),el('time',collectionDate(chat.updated)));chats.append(row)}if(!project.chats.length)chats.append(el('p','No chats yet','collection-muted'));card.append(chats)}list.append(card)}contents.append(list)
}
window.dotCollectionCleanup=()=>{collectionLayoutCleanup?.();collectionLayoutCleanup=null;closeCollectionMenu()};
function closeCollectionMenu(){document.querySelectorAll('.collection-menu').forEach(menu=>menu.remove())}
function collectionMenu(anchor,contents){
 closeCollectionMenu();const menu=el('div',undefined,'collection-menu');menu.setAttribute('popover','auto');menu.setAttribute('aria-label','Item actions');menu.append(contents);document.body.append(menu);menu.showPopover();const r=anchor.getBoundingClientRect();menu.style.left=Math.max(8,Math.min(innerWidth-menu.offsetWidth-8,r.right-menu.offsetWidth))+'px';menu.style.top=Math.max(8,Math.min(innerHeight-menu.offsetHeight-8,r.bottom+6))+'px';menu.addEventListener('toggle',()=>{if(!menu.matches(':popover-open'))menu.remove()});menu.querySelector('button')?.focus();
}
function masonryPositions(heights,columns,gap){const totals=Array(columns).fill(0);const positions=heights.map(height=>{const column=totals.indexOf(Math.min(...totals)),top=totals[column];totals[column]+=height+gap;return {column,top}});return {positions,height:Math.max(0,...totals)-(heights.length?gap:0)}}
function mountImageMasonry(list){
 let frame,disposed=false;const cards=[...list.children];
 const layout=()=>{if(disposed||!list.isConnected)return;const width=list.clientWidth;if(!width)return;const gap=12,columns=Math.max(1,Math.floor((width+gap)/192));list.style.setProperty('--image-columns',columns);const result=masonryPositions(cards.map(card=>card.offsetHeight),columns,gap);list.style.height=result.height+'px';cards.forEach((card,i)=>{card.style.gridColumn=result.positions[i].column+1;card.style.gridRow=1;card.style.transform='translateY('+result.positions[i].top+'px)'})};
 const observer=new ResizeObserver(()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(layout)});observer.observe(list);cards.forEach(card=>observer.observe(card));layout();
 return ()=>{disposed=true;observer.disconnect();cancelAnimationFrame(frame)};
}
