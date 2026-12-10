let introReplay=false,introGeneration=0,introName='Dot',introColor='coral',introTask=null,introSubmitting=false;
let introPreset='ember';
let introSuspended=false;
function showIntroduction(visible){
 $('#onboarding').hidden=!visible;
 document.body.classList.toggle('introducing',visible);
 $('aside').inert=visible;$('main').inert=visible;
}
function suspendOnboarding(){
 if(!$('#onboarding').hidden){introSuspended=true;showIntroduction(false)}
}
function resumeOnboarding(){
 if(introSuspended){introSuspended=false;showIntroduction(true);return true}
 if(!state.config.onboarding_complete){startOnboarding();return true}
 return false;
}
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
const introductionMotion={entranceDuration:900,copyStart:350,revealDuration:300,controlsDelay:120,controlsDuration:250,stepExitDuration:250};
function introStep(step){for(const node of [$('#character'),$('.arrival-wash'),$('#intro-copy'),$('#intro-controls')])for(const animation of node.getAnimations())animation.cancel();$('#onboarding').dataset.step=step;$('#intro-controls').replaceChildren();}
function introContent(title,description){
 const root=$('#intro-copy');root.replaceChildren();if(title)root.append(el('h1',title));if(description)root.append(el('p',description,'intro-description'));
 return root;
}
function revealStep(){if(reducedMotion.matches)return;for(const [i,node] of [$('#intro-copy'),$('#intro-controls')].entries())node.animate([{opacity:0,transform:'translateY(6px)'},{opacity:1,transform:'none'}],{duration:450,delay:i*100,easing:'ease-out'});}
function arrivalFrames(){return [{transform:'translateY(48px) scale(.8)',opacity:0,filter:'blur(8px)'},{transform:'translateY(-5px) scale(1.02)',opacity:1,filter:'blur(0px)',offset:.75},{transform:'translateY(0) scale(1)',opacity:1,filter:'blur(0px)'}];}
function startOnboarding(replay=false,preserveDraft=false){
 introSuspended=false;introReplay=replay;introGeneration++;introTask=null;introSubmitting=false;if(!preserveDraft){introName=state.config.name||'Dot';introColor=state.config.appearance||'coral';introPreset=state.config.avatar||'ember';CompanionCharacter.selectPreset(introPreset);}
 document.body.classList.add('introducing');$('aside').inert=true;$('main').inert=true;$('#onboarding').hidden=false;$('#intro-close').hidden=!replay;introStep('welcome');CompanionCharacter.set('asleep');
 introContent('Meet your companion','A little character. A lot of possibilities.');
 const next=button('Continue',introNaming,'intro-primary');$('#intro-controls').append(next);
 if(!reducedMotion.matches){
  const character=$('#character'),overlay=$('#onboarding');character.animate(arrivalFrames(overlay.clientHeight,character.offsetWidth),{duration:2349.2,fill:'backwards'});
  $('.arrival-wash').animate([{transform:'translateY(70%) scale(.65)',opacity:0,offset:0},{transform:'translateY(28%) scale(.9)',opacity:.85,offset:.29},{transform:'translateY(-30%) scale(1.15)',opacity:.6,offset:.6},{transform:'translateY(-90%) scale(1.3)',opacity:0,offset:1}],{duration:1984,easing:'ease-out'});
  const k=[{opacity:0,transform:'translateY(8px)',filter:'blur(6px)'},{opacity:1,transform:'none',filter:'blur(0px)'}];$('#intro-copy').animate(k,{duration:450,delay:1388.8,easing:'ease-out',fill:'backwards'});$('#intro-controls').animate(k,{duration:350,delay:1632,easing:'ease-out',fill:'backwards'});
 }
 next.focus({preventScroll:true});
}
function introNaming(){
 introStep('name');CompanionCharacter.set('awake');introContent('Customize your dot');
 const form=el('form',undefined,'intro-form'),label=el('label','Nickname','sr-only'),name=el('input');name.id='intro-name';label.htmlFor=name.id;name.setAttribute('aria-label','Nickname');name.maxLength=24;name.autocomplete='off';name.value=introName;name.placeholder='Your dot';name.required=true;
 const gallery=el('div',undefined,'character-gallery');gallery.setAttribute('role','group');gallery.setAttribute('aria-label','Characters');
 CompanionCharacter.catalog.then(characters=>{for(const {id,name:title,src} of characters){const b=button('',async()=>{introPreset=id;await CompanionCharacter.selectPreset(id);for(const n of gallery.children)n.setAttribute('aria-pressed',String(n===b));await CompanionCharacter.reaction()},'character-choice');b.setAttribute('aria-label',title);b.setAttribute('aria-pressed',String(id===introPreset));const image=el('img');image.src=src;image.alt='';image.loading='lazy';image.draggable=false;b.append(image,el('span',title));gallery.append(b)}}).catch(e=>toast(e.message));
 form.append(label,name,gallery);$('#intro-copy').append(form);
 const next=button('Continue',()=>form.requestSubmit(),'intro-primary');$('#intro-controls').append(next,button('Back',()=>startOnboarding(introReplay,true),'intro-back'));
 name.oninput=()=>{introName=name.value.trim();next.disabled=!introName};form.onsubmit=async e=>{e.preventDefault();introName=name.value.trim();if(!introName||introSubmitting)return;introSubmitting=true;next.disabled=true;form.setAttribute('aria-busy','true');introSubmitting=false;if(state.config.connected)wakeCompanion();else introConnect()};
 revealStep();name.focus({preventScroll:true});name.select();
}
function introConnect(){
 introStep('connect');introContent('Choose your model provider');
 const form=providerForm(wakeCompanion,'Continue');$('#intro-copy').append(form);
 $('#intro-controls').append(button('Back',introNaming,'intro-back'));revealStep();form.querySelector('select').focus();
}

async function wakeCompanion(){
 const generation=++introGeneration;introStep('waking');CompanionCharacter.set('waking');introContent('Creating your dot','Getting ready…');revealStep();
 try{
  await api('settings',{name:introName,appearance:introColor,avatar:introPreset});await loadModels();if(generation!==introGeneration)return;
  if(!introTask){const task=await api('introduction',{request_id:crypto.randomUUID()});room=task.room;introTask=task.id}
  $('#intro-controls').append(button('Continue to chat',finishIntroduction,'intro-back'));
  for(let i=0;i<120;i++){
   if(generation!==introGeneration)return;const nextState=await api('state'),task=nextState.tasks.find(t=>t.id===introTask);state=nextState;
   if(task?.status==='done'){
    const history=await api(`rooms/${room}/history`),reply=history.map(m=>JSON.parse(m.body)).filter(m=>m.role==='assistant'&&m.content).at(-1)?.content;
    await api('settings',{onboarding_complete:true});await refresh();introStep('ready');CompanionCharacter.set('awake');introContent(introName,reply||'Ready when you are.');const next=button('Continue',finishIntroduction,'intro-primary');$('#intro-controls').append(next);revealStep();if(!$('#onboarding').hidden)next.focus({preventScroll:true});return;
   }
   if(['failed','paused','cancelled'].includes(task?.status))throw Error(task.error||'The introduction was interrupted.');if(task?.status==='waiting'){await finishIntroduction();return}await new Promise(r=>setTimeout(r,750));
  }
  $('.intro-description').textContent='Taking longer than expected. Continue in chat.';
 }catch(e){if(generation!==introGeneration)return;introTask=null;introStep('error');introContent('Couldn’t create your dot',e.message);$('#intro-controls').append(button('Try again',wakeCompanion,'intro-primary'),button('Back',introNaming,'intro-back'))}
}
async function finishIntroduction(){
 introGeneration++;await api('settings',{onboarding_complete:true});await refresh();const overlay=$('#onboarding');if(!overlay.hidden&&!reducedMotion.matches)await overlay.animate([{opacity:1},{opacity:0}],{duration:450,easing:'ease-out'}).finished;const returnToChat=!overlay.hidden;introSuspended=false;showIntroduction(false);CompanionCharacter.set('idle');if(returnToChat){await selectRoom(room);$('#input').focus()}
}
$('#intro-close').onclick=()=>{introGeneration++;$('#onboarding').hidden=true;document.body.classList.remove('introducing');$('aside').inert=false;$('main').inert=false;CompanionCharacter.selectPreset(state.config.avatar||'ember');CompanionCharacter.set('idle');$('#settings-nav').focus()};
