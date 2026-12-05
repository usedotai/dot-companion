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
 const hint=el('p','','connection-hint'),error=el('p','','settings-error');error.setAttribute('role','alert');error.hidden=true;
 const find=button('Find models',async()=>{find.disabled=true;error.hidden=true;hint.textContent='Looking for models…';const signature=JSON.stringify(values());try{const data=await api('models/discover',{...values(),model:model.value.trim()||'discover'});if(signature!==JSON.stringify(values()))return;choices.replaceChildren();for(const m of data.data||[]){const o=el('option');o.value=m.id;choices.append(o)}if(!choices.children.length)throw Error('No models found. Start your server with an installed model, or enter its ID.');if(!model.value||![...choices.children].some(o=>o.value===model.value))model.value=choices.firstChild.value;hint.textContent=choices.children.length+(choices.children.length===1?' model available':' models available');}catch(e){if(signature===JSON.stringify(values())){hint.textContent='';error.textContent=e.message;error.hidden=false}}finally{find.disabled=false}},'secondary provider-discover');
 const save=el('button',submitLabel,'primary');save.type='submit';
 const actions=el('div',undefined,'settings-editor-actions');actions.append(save);form.append(find,hint,error,actions);
 function values(){return {base_url:endpoint.value.trim(),api_protocol:protocol.value,api_key:key.value.trim(),model:model.value.trim()}}
 function refreshFields(){
  const preset=modelProviders.find(p=>p.id===select.value);protocolLabel.hidden=preset.id!=='custom';endpoint.parentElement.hidden=preset.id==='dot'||preset.id==='openrouter';
  let local=false;try{local=['localhost','127.0.0.1','[::1]'].includes(new URL(endpoint.value).hostname)}catch{}
  const saved=c.api_key_saved&&endpoint.value.replace(/\/$/,'')===c.base_url&&protocol.value===c.api_protocol;
  key.required=!local&&!saved;key.placeholder=saved?'Keep saved key':local?'Optional for a local server':'Paste your provider key';
  hint.textContent=preset.id==='ollama'?'Use an installed model with tool support.':preset.id==='custom'?'Choose the API format served by your endpoint.':'';
 }
 select.onchange=()=>{const p=modelProviders.find(x=>x.id===select.value);endpoint.value=p.url;protocol.value=p.protocol;model.value=p.model;key.value='';choices.replaceChildren();error.hidden=true;refreshFields()};
 endpoint.oninput=protocol.onchange=()=>{choices.replaceChildren();refreshFields()};refreshFields();
 form.onsubmit=async e=>{e.preventDefault();save.disabled=true;find.disabled=true;error.hidden=true;try{await api('settings',values());key.value='';await refresh();if(form.isConnected)await onSave()}catch(e){error.textContent=e.message;error.hidden=false}finally{save.disabled=false;find.disabled=false}};
 return form;
}
function showModelProvider(){settingsDialog('Model connection',[providerForm(async()=>{$('#modal').close();await loadModels()})])}
