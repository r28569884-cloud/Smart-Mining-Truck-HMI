'use strict';
const $ = id=>document.getElementById(id);
const kinds = {fat:'疲劳驾驶',bag:'交班遗留背包'};
const sources = {test_fixture:'测试注入',camera:'摄像头',synthetic_view:'合成画面'};
const levels = {warning:'预警',danger:'高风险',none:'已解除'};
const prefixes={fat:'IN10-FAT-',bag:'IN10-BAG-'};
let data=null, samples=[], busy=false, online=false;
const pair=(kind)=>data.state.activeRisks.find(x=>x.type===kinds[kind] &&
 x.source==='test_fixture' && x.eventId.startsWith(prefixes[kind]));
const text=(id,str)=>{$(id).textContent=str;};
async function api(path,body){
 const r=await fetch(path, body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}
                                  : {cache:'no-store'});
 const j=await r.json();
 if(!r.ok)throw new Error('HTTP '+r.status+' '+(j.message||j.error||'请求失败'));
 return j;
}
function controls(){
 for(const k of Object.keys(kinds)){
  $(k+'-on').disabled=!online||busy||!!pair(k);
  $(k+'-off').disabled=!online||busy||!pair(k);
 }
 $('export').disabled=$('table').disabled=!online||busy;
}
function draw(){
 const s=data.state, t=s.task;
 text('task',[t.vehicleId,t.runId,t.taskId].join('　'));
 for(const [k,label] of Object.entries(kinds)){
  const active=s.activeRisks.filter(x=>x.type===label);
  const msg=active.map(x=>sources[x.source]+' · '+levels[x.riskLevel]+' · '+x.eventId);
  const prev=s.events.slice().reverse().find(e=>e.kind==='hazard'&&e.body.type===label);
  text(k,msg.join(' / ')||(prev&&prev.body.status==='cleared'?
       sources[prev.body.source]+' · 已解除 · '+prev.body.eventId:'暂无活动预警'));
  $(k).className='status'+(active.length?(active.some(x=>x.riskLevel==='danger')?' danger':' warn'):'');
 }
 text('overview','活动事件 '+s.activeRisks.length+' 条　·　已保留 '+data.receipts.length+' 次回执　·　通用遗忘物品提醒单独列在下表');
 const rows=data.receipts.slice(-40).reverse().map(r=>{
  const b=r.body||{}, tr=document.createElement('tr');
  const fields=[r.receivedAt.slice(11,23),sources[b.source]||'—',b.type||'—',
   r.accepted?levels[b.riskLevel]+(r.replayed?'（重放）':''):r.error||'拒绝',r.http,b.eventId||'—'];
  for(const value of fields){
   const c=document.createElement('td');c.textContent=String(value);tr.appendChild(c);
  }
  return tr;
 });
 $('history').replaceChildren(...rows);
 text('raw',JSON.stringify(data,null,2));
 text('conn','本机已连接　·　'+new Date().toLocaleTimeString());
 $('conn').className='';
}
function message(v,error=false){
 text('msg',v);$('msg').className=error?'error':'';
}
async function sync(action){
 if(busy)return;
 busy=true;controls();
 try{
  if(samples.length!==4)samples=(await api('/m4/examples')).samples;
  data=await api('/m4/records');
  if(action) {
    await action();
    data=await api('/m4/records');
  }
  draw();online=true;
 }catch(e){
  online=false;
  text('conn','请求未完成，已显示的结果可能过期');$('conn').className='error';
  message(e.message+'。请核对后台和最新状态。',true);
 }finally{busy=false;controls();}
}
async function inject(k,open){
 const task=data.state.task;
 const previous=pair(k);
 if (!!previous===open) throw new Error('状态已变化，请等待刷新');
 const sample=samples.find(x=>x.type===kinds[k]&&x.status===(open?'active':'cleared'));
 const eventId=open?prefixes[k]+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,9):previous.eventId;
 const body={...sample,runId:task.runId,taskId:task.taskId,vehicleId:task.vehicleId,eventId};
 const ack=await api('/api/mine/hazard-events',body);
 const state=await api('/api/mine/state');
 const present=state.activeRisks.some(v=>v.eventId===eventId);
 if(!ack.accepted||state.task.runId!==task.runId||present!==open)throw new Error('请检查任务和回读结果');
 message('样例已回读　'+eventId+'　'+kinds[k]+' · '+(open?'已触发':'已解除')+'　场景序号 '+ack.seq);
}
function toCsv(){
 const rows=[['接收时间','HTTP','已接受','重复请求','场景序号','错误','批次','任务','车辆','来源','事件编号','事件类型','状态','等级','采集时间','距离']];
 for(const r of data.receipts){
  const b=r.body||{};
  rows.push([r.receivedAt,r.http,r.accepted,r.replayed,r.seq,r.error,b.runId,b.taskId,b.vehicleId,b.source,
      b.eventId,b.type,b.status,b.riskLevel,b.capturedAt,r.accepted?'null':'']);
 }
 const cell=value=>{
  let s=String(value??'');if(/^[=+\-@]/.test(s))s="'"+s;
  return '"'+s.replaceAll('"','""')+'"';
 };
 return '\uFEFF'+rows.map(r=>r.map(cell).join(',')).join('\r\n');
}
function save(ext){
 const csv=ext==='csv',a=document.createElement('a');
 a.download='IN10_'+data.state.task.runId+'_'+data.state.cursor+'_'+Date.now()+'.'+ext;
 a.href=URL.createObjectURL(new Blob([csv?toCsv():JSON.stringify(data,null,2)],{type:csv?'text/csv;charset=utf-8':'application/json'}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
 message('已向浏览器请求下载 '+a.download);
}
for(const k of Object.keys(kinds)){
 $(k+'-on').onclick=()=>sync(()=>inject(k,true));
 $(k+'-off').onclick=()=>sync(()=>inject(k,false));
}
$('export').onclick=()=>sync(()=>save('json'));
$('table').onclick=()=>sync(()=>save('csv'));
sync();setInterval(()=>sync(),1600);
