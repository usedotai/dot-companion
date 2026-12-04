(function(root){
 'use strict';
 const eyes=[[.503,.311,.071,.052],[.705,.276,.032,.055]];
 function offset(x,y,eye,gaze){
  const radius=Math.hypot((x-eye[0])/eye[2],(y-eye[1])/eye[3]);
  if(radius>=1)return [0,0];
  const strength=(1-radius*radius)**2;
  return [gaze[0]*.010*strength,gaze[1]*.007*strength];
 }
 function warp(source,width,height,gaze){
  const result=new Uint8ClampedArray(source);
  for(const eye of eyes){
   const left=Math.max(0,Math.floor((eye[0]-eye[2])*width)),right=Math.min(width,Math.ceil((eye[0]+eye[2])*width));
   const top=Math.max(0,Math.floor((eye[1]-eye[3])*height)),bottom=Math.min(height,Math.ceil((eye[1]+eye[3])*height));
   for(let y=top;y<bottom;y++)for(let x=left;x<right;x++){
    const [dx,dy]=offset(x/width,y/height,eye,gaze);
    if(dx===0&&dy===0)continue;
    const sx=Math.max(0,Math.min(width-1,x-dx*width)),sy=Math.max(0,Math.min(height-1,y-dy*height));
    const x0=Math.floor(sx),y0=Math.floor(sy),x1=Math.min(width-1,x0+1),y1=Math.min(height-1,y0+1),fx=sx-x0,fy=sy-y0;
    for(let c=0;c<4;c++)result[(y*width+x)*4+c]=source[(y0*width+x0)*4+c]*(1-fx)*(1-fy)+source[(y0*width+x1)*4+c]*fx*(1-fy)+source[(y1*width+x0)*4+c]*(1-fx)*fy+source[(y1*width+x1)*4+c]*fx*fy;
   }
  }
  return result;
 }
 function attach(image){
  const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
  if(!image||!image.src.endsWith('/ember.png')||image.dataset.gazeAttached||reducedMotion.matches)return ()=>{};
  image.dataset.gazeAttached='true';
  const canvas=document.createElement('canvas'),parent=image.parentElement;
  canvas.setAttribute('aria-hidden','true');canvas.style.cssText='position:absolute;inset:0;width:100%;height:100%;object-fit:contain;pointer-events:none';
  const originalPosition=parent.style.position;parent.style.position='relative';parent.append(canvas);
  let context,source,frame=0,dead=false,current=[0,0],target=[0,0];
  const observer=new MutationObserver(()=>{if(!image.isConnected||!image.src.endsWith('/ember.png'))dispose();});
  observer.observe(document.body,{childList:true,subtree:true});observer.observe(image,{attributes:true,attributeFilter:['src']});
  function draw(){
   frame=0;if(dead||!image.isConnected){dispose();return;}
   const easing=.2;current=current.map((v,i)=>v+(target[i]-v)*easing);
   context.putImageData(new ImageData(warp(source,canvas.width,canvas.height,current),canvas.width,canvas.height),0,0);
   if(Math.hypot(current[0]-target[0],current[1]-target[1])>.002)frame=requestAnimationFrame(draw);
  }
  function move(event){
   if(!source||document.hidden||event.pointerType==='touch')return;
   const bounds=image.getBoundingClientRect();if(bounds.width===0||bounds.height===0)return;
   target=[Math.max(-1,Math.min(1,(event.clientX-(bounds.left+bounds.width*.6))/Math.max(120,bounds.width))),Math.max(-1,Math.min(1,(event.clientY-(bounds.top+bounds.height*.3))/Math.max(120,bounds.height)))];
   if(!frame)frame=requestAnimationFrame(draw);
  }
  function reset(){target=[0,0];if(source&&!frame)frame=requestAnimationFrame(draw);}
  function load(){
   if(dead)return;canvas.width=canvas.height=384;context=canvas.getContext('2d',{willReadFrequently:true});
   if(!context){dispose();return;}
   try{context.drawImage(image,0,0,384,384);source=context.getImageData(0,0,384,384).data;image.style.opacity='0';}catch{dispose();}
  }
  function dispose(){
   if(dead)return;dead=true;cancelAnimationFrame(frame);observer.disconnect();reducedMotion.removeEventListener('change',dispose);document.removeEventListener('pointermove',move);document.removeEventListener('pointerleave',reset);window.removeEventListener('blur',reset);image.removeEventListener('load',load);image.style.opacity='';delete image.dataset.gazeAttached;canvas.remove();parent.style.position=originalPosition;
  }
  document.addEventListener('pointermove',move,{passive:true});document.addEventListener('pointerleave',reset);window.addEventListener('blur',reset);reducedMotion.addEventListener('change',dispose);
  if(image.complete&&image.naturalWidth)load();else image.addEventListener('load',load,{once:true});
  return dispose;
 }
 const api={warp,offset,eyes,attach};if(typeof module!=='undefined')module.exports=api;else root.CompanionGaze=api;
})(globalThis);
