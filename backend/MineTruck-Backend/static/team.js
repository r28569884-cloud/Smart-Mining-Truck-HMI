'use strict';
const $=i=>document.getElementById(i);
const show=(id,txt,bad=false)=>{$(id).textContent=txt;$(id).classList.toggle('bad',bad)};
const names={Temp:'温度',Humi:'湿度',Lumi:'亮度',carSpd:'车速',btrNum:'剩余电量',egnSt:'引擎',lampSt:'车灯'};
const statusName={confirmed:'已确认',timeout:'回读超时',rejected:'拒绝',stale:'已过期',offline:'已离线',unavailable:'上游不可用',pending:'等待回读',unconfirmed:'未确认'};
let token='',vehicle=null,scene=null,frame=null,writing=false,turn=0;
const inflight=new Map();
function lockScene(){
 document.querySelectorAll('.scene button').forEach(b=>b.disabled=true);
}
lockScene();
const id=prefix=>prefix+'-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,8);
const timepart=t=>t?t.slice(11,23):'—';
let role=new URLSearchParams(location.search).get('client');
if(role==='dashboard')$('who').value=role;
async function call(path,body){
 const headers={};
 if(token)headers.Authorization='Bearer '+token;
 if(body)headers['Content-Type']='application/json';
 const cut=new AbortController(),timer=setTimeout(()=>cut.abort(),path.endsWith('command')?65000:22000);
 try{
  let r=await fetch('/api/'+path,{headers,method:body?'POST':'GET',body:body?JSON.stringify(body):undefined,signal:cut.signal});
  if(r.status===401){token='';if(!$('login').open)$('login').showModal();throw Error('需要有效的后台令牌')}
  const result=await r.json();
  if(!r.ok && !(path==='hmi/latest'&&result.stale))throw Error((result.error||r.status)+'　'+(result.message||'请求未完成'));
  return result
 }finally{clearTimeout(timer)}
}
function paintVehicle(v){
 vehicle=v;
 const source={test_fixture:'本机模拟',cloud_simulator:'真实 IoTDA 通信，车端为模拟器',iotda:'华为云 IoTDA，须另核实板'}[v.source];
 show('source',v.telemetryOnly?'华为云 IoTDA · 只展示车况，灯控已关闭':source);show('vehicle',v.vehicleId);show('device','设备别名　'+v.deviceId);
 show('stamp','最后采样　'+(v.sampleTime||'未知')+'　有效期 '+v.ttlSeconds+' 秒');
 show('fresh',v.stale?((statusName[v.state]||'无有效数据')+(v.cached?'，以下为过期缓存':'，无缓存')):'在线，采样有效',v.stale);
 $('fields').classList.toggle('stale',v.stale);
 $('fields').replaceChildren(...Object.keys(names).map(k=>{
   const box=document.createElement('div'), number=document.createElement('b');
   box.textContent=names[k]+' '+(v.units[k]||'');
   number.textContent=v.properties?.[k]??'—'; box.append(number);return box
 }));
 $('faultBox').hidden=v.source!=='test_fixture';
 const stopped=v.telemetryOnly||v.stale||!v.online||!v.properties?.lampSt||v.lastCommand?.status==='pending';
 $('on').disabled=$('off').disabled=stopped||writing;
}
function paintScene(s){
 scene=s;const t=s.task,stage=t?.stage,waiting=stage==='待确认';
 show('task',t?[t.taskId,t.vehicleId,stage,'通道'+t.channel,t.driverConfirmed?'司机已确认':'司机未确认','版本 '+t.revision].join('　'):'尚未创建仿真运单');
 show('checks',t?.checkId?[t.checkId,t.inputSource,t.checkActive?'检查中':'检查过期',t.checkActive?(t.vision?.result||'等待结果'):'请新开检查'].join('　'):'佩戴提示与通道状态相互独立。');
 show('riskList','活动预警　'+(s.activeRisks.map(x=>x.type+' '+x.eventId).join('，')||'无'),s.activeRisks.length>0);
 const can={new:!t||stage==='完成',busy:stage==='装载'||waiting,clear:stage==='装载'||waiting,depart:waiting&&t.channel==='清空',unload:stage==='运输',done:stage==='卸料',round:waiting,frame:t?.checkActive&&t.inputSource==='test_fixture',again:!!frame,risk:!!t,resolve:s.activeRisks.length>0};
 for(const [k,on] of Object.entries(can))$(k).disabled=!on||writing;
 show('timeline',s.events.slice(-10).reverse().map(x=>'#'+x.seq+'　'+timepart(x.receivedAt)+'　'+x.kind+'　'+x.stage+'　'+(x.body.result||x.body.type||x.body.channel||'')+' '+(x.body.status||'')).join('\n')||'本次服务尚无记录');
}
async function refresh(){
 if($('login').open||writing)return;
 // 三类查询独立刷新，慢速车况查询不会阻塞局域网任务，也不会被下一轮轮询覆盖。
 const query=async(path,render,fail)=>{
   const v=turn;
   if(inflight.get(path)===v)return;
   inflight.set(path,v);
   try{const value=await call(path);if(v===turn)render(value)}
   catch(e){if(v===turn)fail(e)}
   finally{if(inflight.get(path)===v)inflight.delete(path)}
 };
 const fail=err=>{
   vehicle=null;$('on').disabled=$('off').disabled=true;
   $('fields').classList.add('stale');
   show('fresh','查询失败，已有读数均已过期，已停止灯控',true);
   show('feedback',err.name==='AbortError'?'车况查询超时。':err.message,true)
 };
 const logs=data=>{
   $('log').replaceChildren(...data.items.slice(0,4).map(x=>{
     const p=document.createElement('p');p.textContent=[x.requestId,x.client,x.target,statusName[x.status]||x.status,'请求 '+timepart(x.requestedAt),'应答 '+timepart(x.deviceAckObservedAt),'已核对采样 '+timepart(x.confirmedSampleTime)].join('　');return p
   }))
 };
 await Promise.all([query('hmi/latest',paintVehicle,fail),
   query('hmi/commands',logs,()=>show('log','历史暂不可用')),
   query('mine/state',paintScene,e=>{scene=null;lockScene();show('task','场景暂不可用，以下为旧记录',true);show('memo',e.message,true)})]);
}
async function perform(action,target='memo'){
 if(writing)return;
 writing=true;turn++;lockScene();$('on').disabled=$('off').disabled=true;
 try{const res=await action();show(target,res||'已记录，场景状态已更新。')}
 catch(e){show(target,e.name==='AbortError'?'请求超时，请先核对回读。':e.message,true)}
 finally{writing=false;await refresh()}
}
function light(target){return perform(async()=>{
 if(!vehicle||vehicle.stale)throw Error('车况过期，请刷新。');
 if(vehicle.source!=='test_fixture'&&!confirm('将向已配置的 IoTDA 设备发送 '+target+'，请确认目标与静止测试条件。'))return '已取消。';
 show('feedback','正在等待命令应答和新 lampSt 回报…');
 const r=await call('hmi/command',{vehicleId:vehicle.vehicleId,deviceId:vehicle.deviceId,requestId:id('L'),client:$('who').value,command:{service_id:'SmartCockpit',command_name:'Light',paras:{Light:target}}});
 return (statusName[r.status]||r.status)+'　'+r.requestId+'　'+(r.confirmedSampleTime||'待核对')
},'feedback')}
$('on').onclick=()=>light('ON');$('off').onclick=()=>light('OFF');$('read').onclick=refresh;
$('fault').onchange=()=>perform(async()=>{
 const f=$('fault').value;
 await call('v1/mock',{vehicle_id:'DEMO-DEVICE-01',online:f!=='offline',fault:f==='offline'?'normal':f});
 return '本机演练条件已更新。'
},'feedback');
const group=t=>({runId:t.runId,taskId:t.taskId,vehicleId:t.vehicleId});
const action=(name,extra)=>perform(async()=>{
 const t=scene.task;
 await call('mine/tasks/'+t.taskId+'/'+name,{...group(t),revision:t.revision,...extra})
});
$('new').onclick=()=>perform(async()=>{await call('mine/tasks',{vehicleId:scene.vehicleId});frame=null;return '已创建单车仿真任务。'});
$('busy').onclick=()=>action('progress',{stage:'待确认',channel:'占用'});
$('clear').onclick=()=>action('progress',{stage:'待确认',channel:'清空'});
$('depart').onclick=()=>action('departure',{driverConfirmed:true});
$('unload').onclick=()=>action('progress',{stage:'卸料'});
$('done').onclick=()=>action('progress',{stage:'完成'});
$('round').onclick=()=>action('checks',{source:'test_fixture'});
function sendFrame(replay){return perform(async()=>{
 const t=scene.task;
 if(!replay)frame={...group(t),source:'test_fixture',checkId:t.checkId,result:$('result').value,sampleSeq:(t.vision?.sampleSeq||0)+1,capturedAt:new Date().toISOString()};
 const r=await call('mine/vision-events',frame);
 return (r.replayed?'已去重，沿用回执':'已接收测试结果')+' #'+r.seq
})}
$('frame').onclick=()=>sendFrame(false);$('again').onclick=()=>sendFrame(true);
function risk(active){return perform(async()=>{
 const type=$('kind').value,prev=scene.activeRisks.find(x=>x.type===type&&x.source==='test_fixture');
 if(active&&prev)throw Error('同类测试风险已触发。');
 if(!active&&!prev)throw Error('请先选择活动中的测试风险。');
 const values={'行人横穿':5.2,'前车停驻':9.6};
 await call('mine/hazard-events',{...group(scene.task),eventId:prev?.eventId||id('R'),type,source:'test_fixture',status:active?'active':'cleared',riskLevel:active?'warning':'none',capturedAt:new Date().toISOString(),estimatedDistanceM:active?(values[type]??null):null});
 return type+(active?'已触发。':'已解除。')
})}
$('risk').onclick=()=>risk(true);$('resolve').onclick=()=>risk(false);
$('auth').onsubmit=e=>{e.preventDefault();turn++;token=$('bearer').value.trim();$('bearer').value='';$('login').close();refresh()};
refresh();setInterval(()=>{if(!writing&&!document.hidden)refresh()},3000);
