const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../companion/static/app.js'),'utf8');
const code=source.slice(source.indexOf('function reviewDelivery('));
(async()=>{
 let buttons=[],refreshArgs=[],closed=0,payload;
 const modal={open:true,close(){closed++;this.open=false}};
 const context=vm.createContext({el:()=>({append(){},setAttribute(){}}),dateLabel:()=>'',
  button:(text,run)=>{const b={text,run,isConnected:true};buttons.push(b);return b},
  $:()=>modal,settingsDialog:()=>{},api:async(path,body)=>{payload={path,body}},refresh:async args=>refreshArgs.push(args)});
 vm.runInContext(code,context);context.reviewDelivery({event:7,destination:'fixture',preview:'A message'});
 await buttons.find(b=>b.text==='It arrived').run();
 assert.equal(closed,1);assert.equal(payload.path,'deliveries/7/confirm');assert.equal(payload.body.received,true);
 assert.equal(refreshArgs.length,1);assert.equal(refreshArgs[0],undefined,'Resolved receipt must rerender Connections');
 console.log('Delivery confirmation removes its stale warning without resending.');
})().catch(error=>{console.error(error);process.exitCode=1});
