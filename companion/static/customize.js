function customizeIcon(name){
 if(name==='gmail'||name==='telegram'){
  const span=el('span',undefined,'setting-icon');span.setAttribute('aria-hidden','true');
  span.innerHTML=name==='gmail'?'<svg viewBox="0 0 24 24" fill="none"><path d="M3 19V6l9 7 9-7v13" stroke="#4285f4" stroke-width="3.5" stroke-linejoin="round"/><path d="M3 6l9 7 9-7" stroke="#ea4335" stroke-width="3.5" stroke-linejoin="round"/><path d="M3 6v5" stroke="#fbbc04" stroke-width="3.5"/><path d="M21 6v13" stroke="#34a853" stroke-width="3.5"/></svg>':'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M20.7 4.1 3.6 10.7c-1.2.5-1.2 1.1-.2 1.4l4.4 1.4 1.7 5.2c.2.6.1.8.8.8.5 0 .7-.2 1-.5l2.1-2.1 4.4 3.2c.8.5 1.4.3 1.6-.8l2.9-13.8c.3-1.4-.5-2-1.6-1.4ZM9.1 13.2l8.7-5.5c.4-.2.7-.1.4.2L11 14.5l-.3 3.4-1.6-4.7Z"/></svg>';
  return span;
 }
 if(['browser','file','computer'].includes(name))return uiIcon(name);
 const paths={refresh:'M20 7a9 9 0 1 0 1 8M20 3v5h-5',search:'M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',model:'M12 3 21 8v8l-9 5-9-5V8zM3 8l9 5 9-5M12 13v8'};
 if(!paths[name])return settingIcon(name);
 const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('fill','none');icon.setAttribute('stroke','currentColor');icon.setAttribute('stroke-width','1.6');icon.setAttribute('stroke-linecap','round');icon.setAttribute('aria-hidden','true');const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d',paths[name]);icon.append(path);return icon;
}
function connectorMark(item){const icon=el('span',undefined,'customize-icon '+item.id);icon.append(customizeIcon(item.icon));return icon}
const customizePages=new Set(['connectors','skills']);
let customizeSelection=null;
let customizeQuery='',customizeFilter='all',skillCatalog=[],skillErrors=[],skillsLoading=false,skillsRequest=0;
async function openCustomize(destination){customizeSelection=null;customizeQuery='';customizeFilter='all';hostAction('customizeSelected',{section:destination});openPage(destination);if(destination==='skills')await refreshSkills()}
async function refreshSkills(){const ticket=++skillsRequest;skillsLoading=true;if(page==='skills')renderPage();try{const data=await api('skills');if(ticket!==skillsRequest)return;skillCatalog=data.skills||[];skillErrors=data.errors||[]}catch(e){if(ticket===skillsRequest)skillErrors=[{error:e.message}]}finally{if(ticket===skillsRequest){skillsLoading=false;if(page==='skills')renderPage()}}}
function connectorItems(){return [
 {id:'telegram',name:'Telegram',icon:'telegram',description:'Message Dot from your phone',open:()=>showConnection('telegram')},
 {id:'gmail',name:'Gmail',icon:'gmail',description:'Read and draft email',open:()=>showConnection('gmail')},
 {id:'browser',name:'Browser',icon:'browser',description:'Browse with an isolated profile',open:showBrowserConnector},
 {id:'computer',name:'Computer use',icon:'computer',description:'Work in your Mac apps',open:showComputer},
 {id:'model',name:'Model API',icon:'model',description:'Connect a hosted or local model',open:showModelProvider},
 {id:'search',name:'Web search',icon:'search',description:'Find and read sources',open:showSearchConnector}
]}
function connectorStatus(id){if(id==='computer')return state.config.computer_enabled?'Enabled':'Not connected';const check=state.connections?.[id];return check?.checked?connectionLabels[check.status]:check?.configured?'Not tested':'Not connected'}
function customizeMatches(item){return [item.name,item.description].join(' ').toLocaleLowerCase().includes(customizeQuery.trim().toLocaleLowerCase())}
function renderCustomize(root){
 root.classList.add('customize-page');document.body.classList.add('in-collection');
 const shell=el('div',undefined,'customize-shell'),nav=el('nav',undefined,'customize-nav');nav.setAttribute('aria-label','Customize');
 nav.append(el('h2','Customize'));for(const [id,title,icon] of [['connectors','Connectors','connections'],['skills','Skills','file']]){const b=button(title,()=>openCustomize(id));b.prepend(customizeIcon(icon));b.setAttribute('aria-current',page===id?'page':'false');nav.append(b)}
 const connected=connectorItems().filter(item=>state.connections?.[item.id]?.status==='connected');if(connected.length){nav.append(el('div','Connected','customize-nav-label'));for(const item of connected){const b=button(item.name,()=>{page='connectors';showConnectorDetail(item)},'connector-shortcut');b.prepend(connectorMark(item));nav.append(b)}}
 const body=el('div',undefined,'customize-content'),head=el('div',undefined,'customize-heading'),copy=el('div'),tools=el('div',undefined,'customize-tools');
 if(page==='connectors'&&customizeSelection){renderConnectorPage(body,customizeSelection);shell.append(nav,body);root.append(shell);return}
 copy.append(el('h1',page==='skills'?'Skills':'Connectors'),el('p',page==='skills'?'Reusable instructions for your tasks':'Apps and tools for your everyday tasks'));
 const search=el('input');search.type='search';search.placeholder=page==='skills'?'Search skills':'Search connectors';search.setAttribute('aria-label',search.placeholder);search.value=customizeQuery;search.oninput=()=>{customizeQuery=search.value;renderCustomizeItems(body)};
 const reload=button('',()=>page==='skills'?refreshSkills():refresh());reload.append(customizeIcon('refresh'));reload.setAttribute('aria-label',page==='skills'?'Refresh skills':'Refresh connectors');tools.append(search,reload);
 if(page==='skills'){const add=button('Add folder',()=>state.desktop?.connected?hostAction('chooseSkillFolder'):showSkills(),'customize-primary');const folders=button('',showSkills);folders.append(settingIcon('settings'));folders.setAttribute('aria-label','Manage skill folders');tools.append(folders,add)}
 head.append(copy,tools);body.append(head);
 const tabs=el('div',undefined,'customize-tabs');tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label',page==='skills'?'Skill directory':'Connector directory');
 for(const [id,title] of page==='skills'?[['all','Installed'],['ready','Ready']]:[['all','All'],['connected','Connected']]){const tab=button(title,()=>{customizeFilter=id;for(const t of tabs.children){t.setAttribute('aria-selected',String(t===tab));t.tabIndex=t===tab?0:-1;}renderCustomizeItems(body)});tab.setAttribute('role','tab');tab.setAttribute('aria-selected',String(customizeFilter===id));tab.tabIndex=customizeFilter===id?0:-1;tab.onkeydown=e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const all=[...tabs.children],index=all.indexOf(tab);const next=e.key==='Home'?0:e.key==='End'?all.length-1:(index+(e.key==='ArrowRight'?1:-1)+all.length)%all.length;all[next].click();all[next].focus()};tabs.append(tab)}
 body.append(tabs,el('div',undefined,'customize-items'));shell.append(nav,body);root.append(shell);renderCustomizeItems(body);
}
function renderCustomizeItems(body){
 const list=body.querySelector('.customize-items');if(!list)return;list.replaceChildren();
 if(page==='skills'&&skillsLoading){list.append(el('p','Loading skills…','customize-empty'));return}
 if(page==='skills')for(const error of skillErrors){const notice=el('p',error.error,'customize-error');notice.setAttribute('role','alert');list.append(notice)}
 const items=(page==='skills'?skillCatalog:connectorItems()).filter(customizeMatches).filter(item=>customizeFilter==='all'||(page==='skills'?item.ready:state.connections?.[item.id]?.status==='connected'));
 if(!items.length){const empty=el('div',undefined,'customize-empty');empty.append(customizeIcon(page==='skills'?'file':'connections'),el('h2',customizeQuery?'No matches':page==='skills'?'Add your first skill':'No connected tools'),el('p',customizeQuery?'Try another name.':page==='skills'?'Choose a folder containing SKILL.md files.':'Choose a connector from All to get started.'));if(page==='skills'&&!customizeQuery)empty.append(button('Choose folder',()=>state.desktop?.connected?hostAction('chooseSkillFolder'):showSkills(),'customize-primary'));list.append(empty);return}
 const groups=page==='skills'?[['',items]]:[['Apps',items.filter(i=>['telegram','gmail'].includes(i.id))],['Workspace tools',items.filter(i=>!['telegram','gmail'].includes(i.id))]];
 for(const [title,entries] of groups){if(!entries.length)continue;if(title)list.append(el('h2',title,'customize-group-title'));const grid=el('div',undefined,'customize-grid');for(const item of entries){const row=button('',()=>page==='skills'?showSkillDetail(item):showConnectorDetail(item),'customize-item');const icon=connectorMark({...item,icon:item.icon||'file',id:item.id||'skill'});const text=el('span',undefined,'customize-copy');text.append(el('strong',item.name),el('small',item.description||'Local skill'));const status=page==='skills'?(item.ready?'Ready':'Needs attention'):connectorStatus(item.id);row.setAttribute('aria-label',item.name+', '+status);row.append(icon,text,el('span',page==='skills'?(item.ready?'✓':'!'):(status==='Connected'?'✓':'+'),'customize-state'));grid.append(row)}list.append(grid)}
}

function showConnectorDetail(item){customizeSelection=item;renderPage()}
const connectorDetails={
 gmail:{examples:['What needs my attention in today’s email?','Draft a reply to the latest message from my team.','Find the booking details for my next trip.'],description:'Find a message, catch up on a thread, or prepare a reply without leaving your conversation.',access:'Read email and send approved messages',setup:'Google sign-in',scope:'Dot asks for approval before sending email. Google access can be revoked from your Google account.'},
 telegram:{examples:['What did we leave unfinished yesterday?','Open the project and check the latest changes.','Remind me about this tomorrow morning.'],description:'Keep the conversation going from your phone. Send tasks, review results, and approve actions through your own Telegram bot.',access:'Your paired Telegram account',setup:'BotFather token and pairing',scope:'Only the account you pair can use your bot. Your Mac needs to stay awake and Dot needs to be running.'},
 browser:{examples:['Compare these two products and find the differences.','Open the page and check how it looks.','Find a quiet place for lunch nearby.'],description:'Let Dot browse pages, follow links, and inspect what is on screen in a separate browser profile.',access:'Companion browser profile',setup:'Local browser',scope:'Your personal browser cookies and logins are not imported.'},
 computer:{examples:['Open my notes app and find my project list.','Help me finish the task in this app.','Take a screenshot so I can check the result.'],description:'Work with the apps on your Mac using screen observations and input. You choose which app a task may control.',access:'Screen capture and app control',setup:'macOS permissions',scope:'Task approvals and macOS Screen Recording and Accessibility permissions still apply.'},
 model:{examples:['Help me turn this idea into a plan.','Explain this document in plain language.','Remember what matters for our next conversation.'],description:'Choose the model behind Companion. Use Dot, another supported provider, or your own local model server.',access:'Messages sent to your selected provider',setup:'API key or local endpoint',scope:'This connection powers Companion. Desktop coding keeps its own selected model.'},
 search:{examples:['Find the latest coverage and give me the sources.','Find pictures of elephants in the wild.','Read these articles and compare their conclusions.'],description:'Search the web and read sources from your conversation. Keep useful links and images alongside the answer.',access:'Web queries and public pages',setup:'Dot search, Brave, or SearXNG',scope:'Search uses your configured service. Provider charges and availability may vary.'}
};
function renderConnectorPage(body,item){
 body.classList.add('connector-detail-page');
 const back=button('Connectors',()=>{customizeSelection=null;renderPage()},'connector-back');back.prepend(settingIcon('back'));body.append(back);
 const hero=el('div',undefined,'connector-hero'),copy=el('div');copy.append(el('h1',item.name),el('p',item.description));hero.append(connectorMark(item),copy);
 const check=state.connections?.[item.id];hero.append(button(check?.configured||item.id==='computer'&&state.config.computer_enabled?'Manage':'Connect',item.open,'customize-primary'));body.append(hero);
 const detail=connectorDetails[item.id],cards=el('div',undefined,'connector-examples');cards.setAttribute('aria-label','Example prompts');
 for(const prompt of detail.examples){const card=button('',async()=>{await window.dotDesktopNavigate('chat');hostAction('companionChatSelected');const input=$('#input');input.value+=(input.value?'\n':'')+prompt;input.dispatchEvent(new Event('input',{bubbles:true}));input.focus()});card.append(el('span',prompt),el('span','↑','connector-example-arrow'));cards.append(card)}body.append(cards,el('p',detail.description,'connector-description'));
 const info=el('section',undefined,'connector-information'),table=el('dl');info.append(el('h2','Details'),table);
 for(const [label,value] of [['Connection',connectorStatus(item.id)],['Access',detail.access],['Setup',detail.setup]]){const row=el('div');row.append(el('dt',label),el('dd',value));table.append(row)}
 if(check?.configured){const row=el('div'),action=el('dd');action.append(button('Test connection',()=>testConnection(item.id)));row.append(el('dt',check?.checked?'Last checked':'Connection check'),action);table.append(row)}
 if(check?.error)info.append(el('p',check.error,'customize-error'));
 info.append(el('p',detail.scope,'connector-scope'));body.append(info);
}
function showBrowserConnector(){
 const enabled=!!state.config.browser_enabled,body=connectorSetupSurface('browser',enabled?'Browser settings':'Connect Browser');
 body.append(el('p',enabled?'Dot can use its separate browser profile.':'Let Dot open and inspect pages in a separate browser profile.'));
 body.append(el('p','Your personal browser cookies and logins stay separate. Actions still follow your approval settings.','setup-note'));
 const error=el('p','','settings-error');error.setAttribute('role','alert');error.hidden=true;body.append(error);
 const action=button(enabled?'Disconnect':'Connect',async()=>{action.disabled=true;error.hidden=true;try{await api('settings',{browser_enabled:!enabled});const current=body.isConnected&&$('#modal').open;if(current)$('#modal').close();await refresh({preservePage:true})}catch(e){if(body.isConnected&&$('#modal').open){error.textContent=e.message;error.hidden=false}}finally{action.disabled=false}},enabled?'secondary':'primary');
 setupActions(body,[button(enabled?'Done':'Cancel',()=>$('#modal').close(),'secondary'),action]);
}
function showSearchConnector(){
 const body=connectorSetupSurface('search','Search settings'),c=state.config;
 const provider=c.search_key_saved?'Brave Search':c.search_url?'SearXNG':state.connections?.search?.configured?'Dot search':null;
 body.append(el('p',provider?'Current service: '+provider+'.':'Connect Brave Search or SearXNG, or use search through a Dot model connection.'));
 if(provider==='Dot search')body.append(el('p','Uses your existing Dot key. No additional key is needed.','setup-note'));
 setupActions(body,[button(provider?'Other search providers':'Configure search',showSearchProvider,'secondary'),button('Done',()=>$('#modal').close(),'primary')]);
}
async function showSkillDetail(item){
 const contents=el('div',undefined,'skill-detail');contents.append(el('p',item.description),el('p','Loading instructions…','muted'));settingsDialog(item.name,[contents]);
 try{const skill=await api('skills/'+encodeURIComponent(item.id));if(!contents.isConnected||!$('#modal').open)return;contents.replaceChildren(el('p',item.description));const text=richMessage(skill.text.replace(/^---\n[\s\S]*?\n---\n/,''),'assistant');text.className='skill-instructions';contents.append(text);const actions=el('div',undefined,'customize-detail-actions');
 actions.append(button('Use in Companion',async()=>{$('#modal').close();await window.dotDesktopNavigate('chat');hostAction('companionChatSelected');const input=$('#input');input.value+=(input.value?'\n\n':'')+'Use the '+skill.name+' skill to ';input.dispatchEvent(new Event('input',{bubbles:true}));input.focus()},'primary'));
 if(state.desktop?.connected)actions.append(button('Use in coding',()=>{$('#modal').close();hostAction('useSkill',{id:skill.id})},'secondary'));
 contents.append(actions);
 }catch(e){if(contents.isConnected)contents.replaceChildren(el('p',e.message,'customize-error'))}
}
window.dotSkillsChanged=async()=>{await refresh();await refreshSkills()};
function setupLink(title,url,cls){const link=el('a',title,cls);link.href=url;link.target='_blank';link.rel='noopener noreferrer';return link}
function connectorSetupSurface(kind,title){const body=el('div',undefined,'connector-setup');settingsDialog(title,[body]);const app=el('div',undefined,'setup-app'),item=connectorItems().find(x=>x.id===kind),copy=el('div');copy.append(el('strong',item.name),el('small',item.description));app.append(connectorMark(item),copy);body.append(app);return body}
function setupActions(body,actions){const row=el('div',undefined,'setup-actions');row.append(...actions);body.append(row);return row}
function setupSteps(body,steps){const list=el('ol');for(const [title,detail] of steps){const row=el('li'),copy=el('div');copy.append(el('strong',title),el('small',detail));row.append(copy);list.append(row)}body.append(list)}
function showConnectorSetup(kind){
 const telegram=kind==='telegram',body=connectorSetupSurface(kind,'Connect '+(telegram?'Telegram':'Gmail'));
 if(telegram){
  if(state.telegram?.paired){body.append(el('p','Telegram is connected. You can message your companion from your paired account.'));setupActions(body,[button('Pair another account',telegramTokenStep,'secondary'),button('Done',()=>$('#modal').close(),'primary')]);return}
  setupSteps(body,[['Create your bot','Open BotFather in Telegram, send /newbot, and choose a name.'],['Add its token','BotFather gives you a token. Paste it here in the next step.'],['Pair your account','Open your bot and tap Start to pair your Telegram account.']]);
  body.append(setupLink('Open BotFather ↗','https://t.me/BotFather'));
  if(state.telegram?.paired)body.append(el('p','An account is already paired. Starting again creates a new pairing link.','setup-note'));
  setupActions(body,[button('Cancel',()=>$('#modal').close(),'secondary'),button(state.config.telegram_configured?'Use saved bot':'I have a bot token',()=>telegramTokenStep(),'primary')]);
 }else{
  body.append(el('p','Let Dot find email, summarize threads, and prepare replies. You approve messages before they are sent.'));
  if(!state.config.google_oauth_configured){body.append(el('p','This local preview uses your own Google OAuth client. Set it up once, then sign in with Google.','setup-note'));setupActions(body,[button('Cancel',()=>$('#modal').close(),'secondary'),button('Set up Google access',gmailClientStep,'primary')])}
  else{setupActions(body,[button('Connection settings',gmailClientStep,'secondary'),button(state.config.gmail_connected?'Reconnect Google':'Continue',()=>gmailSignIn(body),'primary')])}
 }
}
function telegramTokenStep(){
 const body=connectorSetupSurface('telegram','Add your bot'),form=el('form');body.append(form);
 const token=field(form,'Bot token','telegram_token','','password');token.placeholder=state.config.telegram_configured?'Saved token. Leave empty to keep it.':'Paste the token from BotFather';token.autocomplete='new-password';token.required=!state.config.telegram_configured;
 body.insertBefore(el('p','Use a dedicated bot for Dot. Keep this token private.','setup-note'),form);
 const error=el('p','','settings-error');error.setAttribute('role','alert');error.hidden=true;form.append(error);
 const submit=el('button','Continue','primary');submit.type='submit';setupActions(form,[button('Back',()=>showConnectorSetup('telegram'),'secondary'),submit]);
 form.onsubmit=async e=>{e.preventDefault();submit.disabled=true;submit.textContent='Connecting…';error.hidden=true;const current=()=>body.isConnected&&$('#modal').open;try{if(token.value.trim())await api('settings',{telegram_token:token.value.trim()});if(!current())return;const data=await api('telegram/pair',{});if(!current())return;await refresh({preservePage:true});if(current())telegramPairStep(data)}catch(e){if(current()){error.textContent=e.message;error.hidden=false}}finally{submit.disabled=false;submit.textContent='Continue'}};
 token.focus();
}
function telegramPairStep(data){
 const body=connectorSetupSurface('telegram','Pair your account');body.append(el('p','Open '+(data.bot_name||'your bot')+' in Telegram and tap Start. This link pairs that account with Dot.'));
 const link=setupLink('Open in Telegram ↗',data.url,'primary');setupActions(body,[button('Back',telegramTokenStep,'secondary'),link]);
 const status=el('div',undefined,'setup-status'),spinner=el('span',undefined,'setup-spinner'),label=el('span','Waiting for your account…');status.setAttribute('role','status');status.append(spinner,label);body.append(status);
 const details=el('details'),summary=el('summary','Link not opening?'),hint=el('p','Open your bot in Telegram and send this message:'),command=el('code',data.command);details.append(summary,hint,command);body.append(details);
 const deadline=Date.now()+Math.min(Number(data.expires_in)||300,300)*1000;
 const previousPair=state.telegram?.paired_at||0;
 async function poll(){if(!body.isConnected||!$('#modal').open)return;if(Date.now()>=deadline){spinner.remove();label.textContent='This link expired.';setupActions(body,[button('Create a new link',telegramTokenStep,'primary')]);return}try{await refresh({preservePage:true});if(!body.isConnected||!$('#modal').open)return;if((state.telegram?.paired_at||0)>previousPair){spinner.remove();label.textContent='Telegram is connected.';setupActions(body,[button('Done',()=>{$('#modal').close();refresh()},'primary')]);return}}catch{label.textContent='Could not check the connection. Retrying…'}setTimeout(poll,2000)}
 setTimeout(poll,1500);
}
function gmailClientStep(){
 const body=connectorSetupSurface('gmail','Set up Google access');
 body.append(el('p','Use a Google Cloud OAuth client for a Desktop app.'));
 const help=el('details');help.append(el('summary','How to get these details'));setupSteps(help,[['Create an OAuth client','Enable the Gmail API in Google Cloud, then create an OAuth client for a Desktop app.'],['Configure consent','Add your Google account as a test user if the consent screen is in testing.'],['Copy the client details','Paste the client ID and secret below.']]);help.append(setupLink('Open Google Cloud ↗','https://console.cloud.google.com/auth/clients'));body.append(help);
 const form=el('form');body.append(form);const client=field(form,'Client ID','google_client_id',state.config.google_client_id);client.required=true;client.placeholder='Your desktop OAuth client ID';client.autocomplete='off';const secret=field(form,'Client secret','google_client_secret','','password');secret.required=!state.config.google_oauth_configured;secret.autocomplete='new-password';secret.placeholder=state.config.google_oauth_configured?'Leave empty to keep the saved secret':'Your OAuth client secret';
 const error=el('p','','settings-error');error.setAttribute('role','alert');error.hidden=true;form.append(error);const submit=el('button','Save and continue','primary');submit.type='submit';setupActions(form,[button('Back',()=>showConnectorSetup('gmail'),'secondary'),submit]);
 form.onsubmit=async e=>{e.preventDefault();submit.disabled=true;error.hidden=true;try{await api('settings',{google_client_id:client.value.trim(),google_client_secret:secret.value.trim()});if(!body.isConnected||!$('#modal').open)return;await refresh({preservePage:true});if(body.isConnected&&$('#modal').open)await gmailSignIn(body)}catch(e){if(body.isConnected){error.textContent=e.message;error.hidden=false}}finally{submit.disabled=false}};
}
async function gmailSignIn(origin){
 const buttons=[...origin.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);
 try{const data=await api('gmail/connect',{});if(!origin.isConnected||!$('#modal').open)return;
 const body=connectorSetupSurface('gmail','Sign in with Google');body.append(el('p','Choose the Google account you want Dot to use and review the requested access.'));
 setupActions(body,[button('Back',()=>showConnectorSetup('gmail'),'secondary'),setupLink('Continue to Google ↗',data.url,'primary')]);
 const status=el('div',undefined,'setup-status');status.setAttribute('role','status');status.append(el('span',undefined,'setup-spinner'),el('span','Waiting for Google sign-in…'));body.append(status);
 const deadline=Date.now()+600000,previousCheck=state.config.gmail_connected_at||0;
 async function poll(){if(!body.isConnected||!$('#modal').open)return;if(Date.now()>deadline){status.textContent='Sign-in expired. Go back to try again.';return}try{await refresh({preservePage:true});if(!body.isConnected||!$('#modal').open)return;if(state.config.gmail_connected&&(state.config.gmail_connected_at||0)>previousCheck){status.textContent='Gmail is connected.';setupActions(body,[button('Done',()=>{$('#modal').close();refresh()},'primary')]);return}}catch{status.textContent='Could not check sign-in. Try again shortly.'}setTimeout(poll,2000)}setTimeout(poll,2000);
 }catch(e){if(origin.isConnected&&$('#modal').open){const error=el('p',e.message,'settings-error');error.setAttribute('role','alert');origin.append(error)}}finally{buttons.forEach(b=>b.disabled=false)}
}
