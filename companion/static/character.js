/* Original Companion character presentation; no external renderer required. */
const CompanionCharacter=(()=>{
 let avatar='ember',mode='idle';
 const catalog=fetch('/static/avatars/catalog.json').then(r=>{if(!r.ok)throw Error('Could not load characters');return r.json()});
 const path=id=>'/static/avatars/'+encodeURIComponent(id)+'.png';
 function paint(){for(const image of document.querySelectorAll('#character img,#home-character')){image.src=path(avatar);image.alt='Your companion';}const node=document.querySelector('#character');if(node)node.dataset.mode=mode;}
 function set(next){mode=next;paint()}
 function select(id){avatar=id;paint();return Promise.resolve()}
 function reaction(){const node=document.querySelector('#character img');if(node&&!matchMedia('(prefers-reduced-motion: reduce)').matches)node.animate([{transform:'scale(1)'},{transform:'scale(1.05) rotate(-3deg)'},{transform:'scale(1)'}],{duration:420,easing:'ease-out'});return Promise.resolve()}
 return {set,selectPreset:select,reaction,catalog,path,restorePortrait:paint,get ready(){return true}};
})();
