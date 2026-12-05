const modelProviders=[
 {id:'dot',name:'Dot',url:'https://api.usedot.xyz/agent/v1',protocol:'chat_completions',model:'dot-kimi-k2-6'},
 {id:'ollama',name:'Ollama',url:'http://127.0.0.1:11434',protocol:'ollama',model:''},
 {id:'lmstudio',name:'LM Studio',url:'http://127.0.0.1:1234/v1',protocol:'chat_completions',model:''},
 {id:'openrouter',name:'OpenRouter',url:'https://openrouter.ai/api/v1',protocol:'chat_completions',model:''},
 {id:'anthropic',name:'Anthropic',url:'https://api.anthropic.com/v1',protocol:'anthropic',model:''},
 {id:'gemini',name:'Google Gemini',url:'https://generativelanguage.googleapis.com/v1beta',protocol:'gemini',model:''},
 {id:'responses',name:'Responses API',url:'https://api.openai.com/v1',protocol:'responses',model:''},
 {id:'custom',name:'Other provider',url:'',protocol:'chat_completions',model:''}
];
function currentProvider(c=state.config){return (c.api_protocol==='ollama'?modelProviders.find(p=>p.id==='ollama'):null)||modelProviders.find(p=>p.id!=='custom'&&p.url===c.base_url?.replace(/\/$/,'')&&p.protocol===c.api_protocol)||modelProviders.at(-1)}
function advertisedReasoning(item){
 const advertised=item?.supported_reasoning_efforts??item?.reasoning_efforts;
 return Array.isArray(advertised)?['none','minimal','low','medium','high','xhigh','max','ultra'].filter(value=>advertised.includes(value)):[];
}
function providerForm(onSave,submitLabel='Save'){
 const c=state.config,form=el('form',undefined,'settings-editor provider-form');
 const label=el('label',undefined,'field'),select=el('select');select.setAttribute('aria-label','Provider');label.append(el('span','Provider'),select);form.append(label);
 for(const provider of modelProviders){const option=el('option',provider.name);option.value=provider.id;select.append(option)}select.value=currentProvider(c).id;
 const endpoint=field(form,'Server URL','base_url',c.base_url,'url');endpoint.required=true;
 const protocolLabel=el('label',undefined,'field'),protocol=el('select');protocol.setAttribute('aria-label','API format');protocolLabel.append(el('span','API format'),protocol);form.append(protocolLabel);
 for(const [value,title] of [['chat_completions','Chat Completions'],['ollama','Ollama native'],['anthropic','Anthropic Messages'],['gemini','Gemini GenerateContent'],['responses','Responses']]){const option=el('option',title);option.value=value;protocol.append(option)}protocol.value=c.api_protocol||'chat_completions';
 const key=field(form,'API key','api_key','','password');key.autocomplete='new-password';
 const model=field(form,'Model','model',c.model);model.required=true;model.placeholder='Model ID';
 const choices=el('datalist');choices.id='provider-model-choices';model.setAttribute('list',choices.id);form.append(choices);
 let catalog=typeof modelCache==='undefined'?[]:modelCache;
 const reasoningLabel=el('label',undefined,'field'),reasoning=el('select');reasoning.setAttribute('aria-label','Reasoning');reasoningLabel.append(el('span','Reasoning'),reasoning);form.append(reasoningLabel);
 function refreshReasoning(preferred=reasoning.value||c.reasoning_effort||'default'){
  const supported=protocol.value==='chat_completions'?advertisedReasoning(catalog.find(item=>item.id===model.value.trim())):[];
  reasoning.replaceChildren();const automatic=el('option','Provider default');automatic.value='default';reasoning.append(automatic);
  for(const value of supported){const option=el('option',value);option.value=value;reasoning.append(option)}
  reasoning.value=supported.includes(preferred)?preferred:'default';reasoning.disabled=!supported.length;
 }
 model.oninput=()=>refreshReasoning('default');
 const hint=el('p','','connection-hint'),error=el('p','','settings-error');error.setAttribute('role','alert');error.hidden=true;
 const find=button('Find models',async()=>{find.disabled=true;error.hidden=true;hint.textContent='Looking for models…';const signature=JSON.stringify(values());try{const data=await api('models/discover',{...values(),model:model.value.trim()||'discover'});if(signature!==JSON.stringify(values()))return;catalog=data.data||[];choices.replaceChildren();for(const m of catalog){const o=el('option');o.value=m.id;choices.append(o)}if(!choices.children.length)throw Error('No models found. Start your server with an installed model, or enter its ID.');if(!model.value||![...choices.children].some(o=>o.value===model.value))model.value=choices.firstChild.value;refreshReasoning();hint.textContent=choices.children.length+(choices.children.length===1?' model available':' models available');}catch(e){if(signature===JSON.stringify(values())){hint.textContent='';error.textContent=e.message;error.hidden=false}}finally{find.disabled=false}},'secondary provider-discover');
 const save=el('button',submitLabel,'primary');save.type='submit';
 const actions=el('div',undefined,'settings-editor-actions');actions.append(save);form.append(find,hint,error,actions);
 function values(){return {base_url:endpoint.value.trim(),api_protocol:protocol.value,api_key:key.value.trim(),model:model.value.trim(),reasoning_effort:reasoning.value||'default'}}
 function refreshFields(){
  const preset=modelProviders.find(p=>p.id===select.value);protocolLabel.hidden=preset.id!=='custom';endpoint.parentElement.hidden=preset.id==='dot'||preset.id==='openrouter';
  let local=false;try{local=['localhost','127.0.0.1','[::1]'].includes(new URL(endpoint.value).hostname)}catch{}
  const saved=c.api_key_saved&&endpoint.value.replace(/\/$/,'')===c.base_url&&protocol.value===c.api_protocol;
  key.required=!local&&!saved;key.placeholder=saved?'Keep saved key':local?'Optional for a local server':'Paste your provider key';
  hint.textContent=preset.id==='ollama'?'Use an installed model with tool support.':preset.id==='custom'?'Choose the API format served by your endpoint.':'';
 }
 select.onchange=()=>{const p=modelProviders.find(x=>x.id===select.value);endpoint.value=p.url;protocol.value=p.protocol;model.value=p.model;key.value='';catalog=[];choices.replaceChildren();error.hidden=true;refreshFields();refreshReasoning('default')};
 endpoint.oninput=protocol.onchange=()=>{catalog=[];choices.replaceChildren();refreshFields();refreshReasoning('default')};refreshFields();refreshReasoning();
 form.onsubmit=async e=>{e.preventDefault();save.disabled=true;find.disabled=true;error.hidden=true;try{await api('settings',values());key.value='';await refresh();if(form.isConnected)await onSave()}catch(e){error.textContent=e.message;error.hidden=false}finally{save.disabled=false;find.disabled=false}};
 return form;
}
function showModelProvider(){settingsDialog('Model connection',[providerForm(async()=>{$('#modal').close();await loadModels()}),button('Saved connections',showProviderProfiles,'secondary')])}
function showProviderProfiles(){
 const body=el('div',undefined,'provider-profiles'),error=el('p','','settings-error');error.setAttribute('role','alert');error.hidden=true;
 const list=el('div',undefined,'setting-group');
 const perform=async(data,control)=>{control.disabled=true;error.hidden=true;try{await api('providers/profiles',data);await refresh({preservePage:!body.isConnected||!$('#modal').open});if(body.isConnected&&$('#modal').open){showProviderProfiles();if(data.action==='activate')await loadModels()}}catch(e){if(body.isConnected&&$('#modal').open){error.textContent=e.message;error.hidden=false}}finally{control.disabled=false}};
 for(const profile of state.config.model_profiles||[]){
  const row=el('div',undefined,'setting-row'),label=el('div',undefined,'setting-label');label.append(el('span',profile.name,'setting-title'),el('span',profile.model,'setting-description'));row.append(label);
  const use=button(profile.active?'Current':'Use',()=>perform({action:'activate',id:profile.id},use),'setting-action');use.disabled=profile.active;
  const remove=button('Remove',()=>perform({action:'delete',id:profile.id},remove),'setting-action');remove.setAttribute('aria-label','Remove '+profile.name);use.setAttribute('aria-label',profile.active?'Current connection '+profile.name:'Use '+profile.name);row.append(use,remove);list.append(row);
 }
 if(!list.children.length)list.append(el('p','No saved connections.','connection-hint'));
 const form=el('form',undefined,'settings-editor'),name=field(form,'Save current connection','name','','text');name.placeholder='Connection name';name.required=true;name.maxLength=40;
 const save=el('button','Save connection','primary');save.type='submit';const actions=el('div',undefined,'settings-editor-actions');actions.append(save);form.append(actions);
 form.onsubmit=e=>{e.preventDefault();perform({action:'save',name:name.value.trim()},save)};
 body.append(list,form,error,button('Back',showModelProvider,'secondary'));settingsDialog('Saved connections',[body]);
}
