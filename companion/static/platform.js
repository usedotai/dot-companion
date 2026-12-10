function choiceField(form,label,name,value,options){
 const wrap=el('label',undefined,'field'),input=el('select');input.name=name;input.setAttribute('aria-label',label);
 for(const [id,title] of options){const option=el('option',title);option.value=id;input.append(option)}input.value=value;wrap.append(el('span',label),input);form.append(wrap);return input;
}
function platformEditor(title,build,onSaved){
 const form=el('form',undefined,'settings-editor'),error=el('p','','settings-error');error.setAttribute('role','alert');
 const values=build(form),save=el('button','Save','primary');save.type='submit';const actions=el('div',undefined,'settings-editor-actions');actions.append(save);form.append(error,actions);
 form.onsubmit=async e=>{e.preventDefault();save.disabled=true;error.textContent='';const current=()=>form.isConnected&&$('#modal').open;try{await api('settings',values());const owned=current();if(owned)$('#modal').close();await refresh({preservePage:!owned});if(owned&&onSaved)await onSaved()}catch(e){if(current())error.textContent=e.message;}finally{save.disabled=false}};
 settingsDialog(title,[form]);
}
function showCodingAgent(){platformEditor('Coding agent',form=>{
 const c=state.config,kind=choiceField(form,'Agent','harness_kind',c.harness_kind||'custom',[['codex','Codex'],['claude','Claude Code'],['custom','Custom command']]);
 const command=field(form,'Custom command arguments','harness_command',JSON.stringify(c.harness_command||[]));
 const info=el('p','Sign in using the agent’s own CLI. Companion asks before granting actions.','connection-hint');form.append(info);
 const sync=()=>command.parentElement.hidden=kind.value!=='custom';kind.onchange=sync;sync();
 return ()=>({harness_kind:kind.value,harness_command:kind.value==='custom'?JSON.parse(command.value):[]});
})}
function showSkills(){platformEditor('Skills',form=>{
 const paths=field(form,'Skill folders, one per line','skills_dirs',(state.config.skills_dirs||[]).join('\n'),'textarea');
 form.append(el('p','Only add folders you trust. Skills describe workflows; they cannot grant permissions.','connection-hint'));
 return ()=>({skills_dirs:paths.value.split('\n').map(s=>s.trim()).filter(Boolean)});
},()=>typeof refreshSkills==='function'?refreshSkills():null)}
function showExecution(){platformEditor('Command isolation',form=>{
 const c=state.config,mode=choiceField(form,'Run commands in','command_sandbox',c.command_sandbox||'host',[['host','This computer'],['docker','Docker sandbox']]);
 const image=field(form,'Container image','sandbox_image',c.sandbox_image||'alpine:3.21');
 const net=choiceField(form,'Container network','sandbox_network',String(!!c.sandbox_network),[['false','Off'],['true','On']]);
 const info=el('p','Docker mounts the selected project only. Install the image first. App control and external agents use their own boundaries.','connection-hint');form.append(info);
 const sync=()=>{const hidden=mode.value!=='docker';image.parentElement.hidden=hidden;net.closest('.field').hidden=hidden;info.hidden=hidden};mode.onchange=sync;sync();
 return ()=>({command_sandbox:mode.value,sandbox_image:image.value.trim(),sandbox_network:net.value==='true'});
})}
function showVoice(){platformEditor('Voice',form=>{
 const c=state.config,enabled=choiceField(form,'Voice','voice_enabled',String(!!c.voice_enabled),[['false','Off'],['true','On']]);
 const url=field(form,'Audio API URL','voice_url',c.voice_url||'','url'),key=field(form,'Audio API key','voice_api_key','','password');key.autocomplete='new-password';key.placeholder=c.voice_api_key_saved?'Keep saved key':'Optional for your model endpoint';
 const transcription=field(form,'Transcription model','transcription_model',c.transcription_model||''),speech=field(form,'Speech model','voice_model',c.voice_model||''),voice=field(form,'Voice name','voice_name',c.voice_name||'alloy');
 form.append(el('p','Audio is sent to this endpoint when you record or play a reply.','connection-hint'));
 return ()=>({voice_enabled:enabled.value==='true',voice_url:url.value.trim(),voice_api_key:key.value.trim(),transcription_model:transcription.value.trim(),voice_model:speech.value.trim(),voice_name:voice.value.trim()});
})}
let voiceRecorder=null,voiceStream=null,voiceChunks=[],voiceTimer=null,voicePlayback=null;
async function toggleDictation(){
 const button=$('#dictate');
 if(voiceRecorder?.state==='recording'){voiceRecorder.stop();return}
 if(!state.config?.voice_enabled){showVoice();return}
 try{
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw Error('Recording is unavailable in this browser.');
  voiceStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
  const type=['audio/webm;codecs=opus','audio/mp4'].find(t=>MediaRecorder.isTypeSupported(t));voiceRecorder=new MediaRecorder(voiceStream,type?{mimeType:type}:{});voiceChunks=[];
 button.textContent='■';button.setAttribute('aria-label','Stop dictation');button.classList.add('recording');
  voiceRecorder.ondataavailable=e=>{if(e.data.size)voiceChunks.push(e.data)};
  voiceRecorder.onstop=async()=>{
   clearTimeout(voiceTimer);voiceStream.getTracks().forEach(t=>t.stop());button.disabled=true;button.textContent='…';
   try{const mime=voiceRecorder.mimeType,blob=new Blob(voiceChunks,{type:mime});if(blob.size>20*1024*1024)throw Error('Recording is too large. Try a shorter message.');
    const form=new FormData();form.append('file',blob,mime.includes('mp4')?'recording.m4a':'recording.webm');
    const response=await fetch('/api/voice/transcribe',{method:'POST',body:form});const value=await response.json().catch(()=>({error:'Transcription connection interrupted. Try again.'}));if(!response.ok)throw Error(value.error||'Transcription failed');
    const input=$('#input');input.value=input.value+(input.value?' ':'')+(value.text||'');input.dispatchEvent(new Event('input',{bubbles:true}));input.focus();
   }catch(e){toast(e.message)}finally{button.disabled=false;button.replaceChildren(uiIcon('mic'));button.setAttribute('aria-label','Dictate a message');button.classList.remove('recording');voiceChunks=[];voiceRecorder=null;}
  };
  voiceRecorder.start(1000);voiceTimer=setTimeout(()=>voiceRecorder?.state==='recording'&&voiceRecorder.stop(),120000);
 }catch(e){voiceStream?.getTracks().forEach(t=>t.stop());toast(e.message);}
}
async function speakReply(text){
 if(voicePlayback){voicePlayback.pause();URL.revokeObjectURL(voicePlayback.src);voicePlayback=null;return}
 const response=await fetch('/api/voice/speech',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});
 if(!response.ok){const value=await response.json().catch(()=>({error:'Speech connection interrupted. Try again.'}));throw Error(value.error||'Speech failed')}
 const url=URL.createObjectURL(await response.blob());voicePlayback=new Audio(url);voicePlayback.onended=()=>{URL.revokeObjectURL(url);voicePlayback=null};await voicePlayback.play();
}
window.addEventListener('pagehide',()=>{voiceStream?.getTracks().forEach(t=>t.stop());clearTimeout(voiceTimer);voicePlayback?.pause()});
