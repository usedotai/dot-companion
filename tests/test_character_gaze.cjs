const assert=require('node:assert/strict');
const {warp,offset,eyes}=require('../companion/static/character-gaze.js');
const w=64,h=64,source=new Uint8ClampedArray(w*h*4);for(let i=0;i<source.length;i++)source[i]=(i*13)%256;
assert.deepEqual(warp(source,w,h,[0,0]),source);
const moved=warp(source,w,h,[1,-1]);let changed=0;
for(let y=0;y<h;y++)for(let x=0;x<w;x++){
 const inside=eyes.some(e=>Math.hypot((x/w-e[0])/e[2],(y/h-e[1])/e[3])<1);
 for(let c=0;c<4;c++){const i=(y*w+x)*4+c;if(!inside)assert.equal(moved[i],source[i]);if(moved[i]!==source[i])changed++;}
}
assert.ok(changed>0);assert.deepEqual(offset(0,0,eyes[0],[1,1]),[0,0]);
console.log('Character gaze: neutral frame unchanged; movement confined to calibrated eye regions.');
