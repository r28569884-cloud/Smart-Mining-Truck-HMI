'use strict';
const $=s=>document.getElementById(s), all=s=>Array.from(document.querySelectorAll(s));
let s=null, busy=false, eventId=null;
const ids=t=>({vehicleId:t.vehicleId,runId:t.runId,taskId:t.taskId});
async function api(path,body){
 const r=await fetch('/api/mine/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'});
 const data=await r.json();
 if(!r.ok)throw new Error(r.status+' '+(data.message||data.error));
 return data;
}
function draw(){
 const t=s.task;
 $('task').textContent=[t.vehicleId,t.runId,t.taskId,'序号 '+s.cursor].join('　');
 $('round').textContent=[t.checkId,t.inputSource,t.checkActive?'检查中':'本轮已过期，请新开检查'].join('　');
 $('helmet').textContent=(t.checkActive?'':'上次结果 · ')+(t.vision?.result||'等待上报');
 $('road').textContent=s.activeRisks.map(x=>x.type+' · '+x.riskLevel+' · '+x.eventId).join('，')||'暂无活动预警';
 $('history').textContent=s.events.slice(-12).reverse().map(e=>[e.seq,e.receivedAt.slice(11,23),e.body.source,e.body.result||e.body.type||e.kind,e.body.status,e.body.riskLevel,e.body.eventId].filter(Boolean).join('  ')).join('\n');
 $('raw').textContent=JSON.stringify(s,null,2);
 $('conn').textContent='已连本地后台　·　最新读取 '+new Date().toLocaleTimeString();
 const fixture=s.activeRisks.find(x=>x.source==='test_fixture' && x.type==='摩托车接近' && /^TEST-\d+$/.test(x.eventId));
 eventId=fixture?.eventId||null;
 const current=fixture;
 const block=t.inputSource!=='test_fixture'||!t.checkActive;
 all('[data-result]').forEach(b=>b.disabled=block);
 $('on').disabled=block||!!current;
 $('up').disabled=block||!current||current.riskLevel==='danger';
 $('off').disabled=!current;
}
async function run(fn){
 if(busy)return;
 busy=true;
 try{
   if(fn){$('msg').textContent='';await fn();}
   s=await api('state');draw();
 }catch(e){$('msg').textContent='请检查后台和轮次。'+e.message;$('conn').textContent='本次请求失败，以下可能是旧数据';}
 finally{busy=false;}
}
all('[data-round]').forEach(b=>b.onclick=()=>run(async()=>{
 const t=s.task;
 await api('tasks/'+t.taskId+'/checks',{...ids(t),revision:t.revision,source:b.dataset.round});
}));
all('[data-result]').forEach(b=>b.onclick=()=>run(async()=>{
 const t=s.task;
 await api('vision-events',{...ids(t),checkId:t.checkId,sampleSeq:(t.vision?.sampleSeq||0)+1,source:'test_fixture',result:b.dataset.result,capturedAt:new Date().toISOString()});
}));
for(const kind of ['on','up','off'])$(kind).onclick=()=>run(async()=>{
 const id=kind==='on'?'TEST-'+Date.now():eventId;
 const body={...ids(s.task),eventId:id,source:'test_fixture',type:'摩托车接近',status:kind==='off'?'cleared':'active',riskLevel:{on:'warning',up:'danger',off:'none'}[kind],estimatedDistanceM:null,capturedAt:new Date().toISOString()};
 await api('hazard-events',body);eventId=kind==='off'?null:id;
});
$('save').onclick=()=>run(async()=>{
 const data=await api('state');
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
 a.download='exterior_'+data.task.runId+'_'+data.cursor+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
});
run();setInterval(()=>run(),1500);
