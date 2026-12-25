'use strict';
const $=id=>document.getElementById(id), base='/api/v1/';
const add=(tag,txt='',cls='')=>{const el=document.createElement(tag);el.textContent=txt;el.className=cls;return el};
const when=s=>s?s.slice(11,19):'—';
const dt=s=>s?s.slice(5,10)+' '+when(s):'—';
const uid=()=>Array.from(crypto.getRandomValues(new Uint8Array(10)),b=>b.toString(16).padStart(2,'0')).join('');
const labels={fresh:'在线',stale:'数据过期',offline:'设备离线',missing:'暂无采样',
  unavailable:'云端不可用',clock_error:'时间异常',pending:'等待回读',confirmed:'已回读',unconfirmed:'未确认',rejected:'未下发'};
let info,latest,token='',historyMode='events',polling=false,working=false,version=0;
function note(msg,bad=false){$('message').textContent=msg;$('message').classList.toggle('bad',bad)}
function warning(msg){$('notice').hidden=!msg;$('notice').textContent=msg}
async function api(path,data){
  const headers={};
  if(token)headers.Authorization='Bearer '+token;
  if(data)headers['Content-Type']='application/json';
  const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),path==='light'?65000:20000);
  try{
    const r=await fetch(base+path,{headers,method:data?'POST':'GET',body:data?JSON.stringify({...data,vehicle_id:info.vehicle_id}):undefined,signal:abort.signal});
    const body=await r.json();
    if(r.status===401){token='';$('authError').textContent='令牌无效，请重新输入。';if(!$('auth').open)$('auth').showModal()}
    if(!r.ok && !(path==='status'&&body.state==='unavailable'))throw new Error(body.message||'操作失败');
    return body;
  }catch(e){
    if(e.name==='AbortError')throw new Error('等待超时，请先刷新车况再操作。');
    if(e instanceof TypeError || e instanceof SyntaxError)throw new Error('无法连接后台，请检查服务是否运行。');
    throw e;
  }finally{clearTimeout(timer)}
}
function blank(id,label,icon){const el=add('div','','empty');el.append(add('i',icon),add('span',label));$(id).replaceChildren(el)}
function tab(mode){
  historyMode=mode;
  $('tabEvent').setAttribute('aria-pressed',mode==='events');
  $('tabLight').setAttribute('aria-pressed',mode==='commands');
}
function drawHistory(entries,mode){
  const container=$('history');container.replaceChildren();
  if(mode==='observations'){
    if(!entries.length){blank('history','等待首条云端回读','≡');return}
    for(const e of entries){
      const line=add('div','','row'),label=add('strong',e.trigger==='command'?'灯控后回读':e.trigger==='periodic'?'周期回读':'启动采样');
      label.append(add('small',e.Temp+' ℃  ·  '+e.Humi+'%RH'));
      line.append(add('time',when(e.sample_time)),label,add('span',e.lampSt==='ON'?'开灯':'关灯','good'));
      container.append(line);
    }
    return;
  }
  if(!entries.length){blank('history',mode==='events'?'暂无预警记录':'暂无灯控记录','≡');return}
  for(const e of entries){
    const isAlert=mode==='events',line=add('div','','row');
    const title=add('strong',isAlert?e.type:(e.Light==='ON'?'开灯':'关灯'));
    title.append(add('small',isAlert?e.event_id:(e.message||'回读 '+(e.observed_lamp??'—'))));
    const ok=isAlert?e.status==='cleared':e.status==='confirmed';
    const status=isAlert?(ok?'已解除':'触发 / 更新'):labels[e.status];
    line.append(add('time',when(e.event_time||e.requested_at)),title,add('span',status,ok?'good':'warn'));container.append(line);
  }
}
function drawAlerts(events){
  $('count').textContent=events.length;$('count').classList.toggle('hot',events.length>0);
  $('active').replaceChildren();
  if(!events.length){blank('active','当前无活动预警','✓');return}
  for(const e of events){
    const card=add('div','','row'),label=add('strong',e.type+(e.estimated_distance_m==null?'':' · '+e.estimated_distance_m+' 米'));
    label.append(add('small',e.event_id+' · '+dt(e.event_time)));card.append(label);
    if(info.source==='mock'){
      const clear=add('button','解除','ghost');clear.disabled=working;
      clear.onclick=()=>recordAlert(e.type,e.event_id,'cleared',null);
      card.append(clear);
    }
    $('active').append(card);
  }
}
function drawStatus(s){
  latest=s;
  const fresh=s.state==='fresh',lamp=s.properties?.lampSt;
  const el=$('connection');el.className='badge '+s.state;el.textContent=labels[s.state]||'未知';
  $('vehicle').classList.toggle('lit',lamp==='ON');
  $('temp').textContent=s.properties?.Temp??'—';$('humi').textContent=s.properties?.Humi??'—';
  $('stamp').textContent=(fresh?'采样时间  ':'最后有效采样  ')+dt(fresh?s.sample_time:s.last_valid_time)+'  ·  北京时间';
  $('lamp').textContent=lamp?'车灯已'+(lamp==='ON'?'开启':'关闭'):'暂无灯光回读';
  const pending=s.last_command?.status==='pending';
  $('toggle').disabled=working||pending||!fresh||!lamp;
  $('toggle').textContent=pending?'等待回读':!lamp?'暂不可控':lamp==='ON'?'关灯':'开灯';
  for(const [i,b] of [...$('stages').children].entries()){
    b.disabled=working||s.online!==true;b.setAttribute('aria-pressed',info.stages[i]===s.stage);
  }
  $('connect').setAttribute('aria-checked',!!s.online);$('connect').textContent=s.online?'在线':'离线';
  $('fault').value=s.mock_fault||'normal';$('fault').disabled=working||!s.online;$('connect').disabled=working;
  $('updated').textContent='最近刷新 '+when(s.server_time);
  if(info.read_only){
    $('toggle').disabled=true;
    $('sync').textContent='本次连接';
    const stat=$('active');stat.replaceChildren();
    for(const [key,value] of [['云端核对成功',s.verified_count+' 次'],['未确认',s.unconfirmed_count+' 次'],['最近一次核对通过',dt(s.last_valid_time)]]){
      const row=add('div','','row');row.append(add('span',key),add('strong',value));stat.append(row)
    }
    const hints={connecting:'正在连接华为云…',waiting:'等待首条上报',checking:'正在核对云端返回值…',unconfirmed:'影子未核对成功，等待下一次上报。',failed:'连接已中断，请检查模拟车终端。',stopped:'模拟车已断开，以下保留本次回读记录。'};
    warning(s.state==='stale'?'采样已过期，等待模拟车上报。':hints[s.phase]||'');
    el.textContent=s.phase==='checking'||s.phase==='waiting'?'等待回读':s.phase==='connecting'?'连接中':el.textContent;
    return;
  }
  $('sync').textContent='来自本机后台';
  drawAlerts(s.active_events);
  const hints={offline:'设备离线，已隐藏旧读数并暂停灯控。',stale:'采样已过期，等待新数据后再控制车灯。',
    missing:'缺少有效采样，暂不可控。',clock_error:'采样时间异常，请检查设备时钟。'};
  warning(s.message||hints[s.state]||'');
}
async function sync(force=false){
  if(!info||(info.auth_required&&!token)||(!force&&(polling||working)))return;
  const tick=++version,mode=historyMode;polling=true;
  try{
    const [s,log]=await Promise.all([api('status'),api(mode+'?limit=20')]);
    if(tick!==version)return;
    drawStatus(s);drawHistory(log.items,mode);
  }catch(e){
    if(tick!==version)return;
    warning(e.message);$('connection').textContent='后台未连接';$('connection').className='badge';
    for(const id of ['temp','humi','lamp','stamp'])$(id).textContent='—';
    $('vehicle').classList.remove('lit');$('toggle').disabled=true;
    $('sync').textContent='未同步';$('connect').disabled=true;$('fault').disabled=true;
    $('active').textContent='暂停更新，请重新连接。';if($('count'))$('count').textContent='—';
  }finally{if(tick===version)polling=false}
}
async function act(work){
  if(working)return;
  working=true;version++;
  for(const el of document.querySelectorAll('main button,main input,main select'))el.disabled=true;
  try{await work()}catch(e){note(e.message,true)}finally{
    working=false;
    for(const el of document.querySelectorAll('main button,main input,main select'))el.disabled=false;
    $('toggle').disabled=true;await sync(true);
  }
}
function setMock(data){return act(async()=>{
  await api('mock',data);note('模拟车况已更新。')
})}
function recordAlert(type,event_id,status,estimated_distance_m){
  return act(async()=>{
    tab('events');
    await api('events',{event_id,event_time:new Date().toISOString(),type,status,estimated_distance_m});
    note(type+(status==='active'?'预警已触发。':'预警已解除。'));
  })
}
$('toggle').onclick=()=>{
  const target=latest?.properties?.lampSt==='ON'?'OFF':'ON';
  if(info.source==='iotda'&&!confirm('确认在静止测试环境向 '+info.vehicle_id+' 下发 Light '+target+'？'))return;
  act(async()=>{
    tab('commands');$('toggle').textContent='等待回读';note('正在等待设备应答与状态更新…');
    const r=await api('light',{Light:target,request_id:uid()});
    note('已收到新的灯光回读 '+r.observed_lamp+' · '+when(r.sample_time));
  })
};
$('refresh').onclick=()=>info?sync(true):init();
$('fault').onchange=e=>setMock({fault:e.target.value});
$('connect').onclick=()=>setMock({online:!latest.online});
$('kind').onchange=()=>{$('distance').parentElement.hidden=$('kind').selectedIndex>=4};
$('alertForm').onsubmit=e=>{
  e.preventDefault();const kind=$('kind');
  const distance=kind.selectedIndex>=4||!$('distance').value?null:$('distance').valueAsNumber;
  recordAlert(kind.value,'UI-'+uid().slice(0,10),'active',distance);
};
$('tabEvent').onclick=()=>{tab('events');sync(true)};
$('tabLight').onclick=()=>{tab('commands');sync(true)};
$('help').onclick=()=>{$('base').textContent=location.origin+base;$('docs').showModal()};
document.querySelector('.close').onclick=()=>$('docs').close();
$('login').onsubmit=e=>{
  e.preventDefault();token=$('password').value.trim();$('password').value='';
  if(!token)return;$('auth').close();sync(true)
};
for(const path of ['status','events?status=active','events?after=0','commands']){
  const b=add('button','GET  '+path);
  b.onclick=async()=>{try{$('json').textContent=JSON.stringify(await api(path),null,2)}catch(e){$('json').textContent=e.message}$('json').hidden=false};
  $('examples').append(b);
}
$('examples').append(add('div','POST light  ·  灯控（ON / OFF）'),add('div','POST events  ·  触发、更新、解除'));
async function init(){
  try{
    info=await api('health');const mock=info.source==='mock';
    $('report').hidden=!info.has_report;
    $('teamLink').hidden=!info.team_version;
    $('name').textContent=info.vehicle_id;$('source').textContent=mock?'本机模拟':'华为云';$('source').classList.toggle('cloud',!mock);
    $('mockBox').hidden=!mock;$('alertForm').hidden=!mock;$('cloudBox').hidden=mock;
    $('settingsTitle').textContent=mock?'模拟车况':'云端连接';
    $('footer').textContent=mock?'本机模拟数据 · 未连接实车或华为云':'IoTDA · 设备上报，需另行确认设备来源';
    if(info.simulation_only){
      $('source').textContent='云端控制';
      $('settingsTitle').textContent='Flask 直连华为云';
      $('cloudBox').replaceChildren(add('p','华北-北京四 · SmartCockpit'),add('p','本机模拟车已通过 MQTTS 接入 IoTDA。开关灯由 Flask 从应用侧下发，页面显示云端回读。'),add('p','仅限当前模拟车。结束演示前请关灯。本次记录在服务退出后清除。'));
      $('footer').textContent='IoTDA · 真实云端通信 · Python 模拟车';
    }
    if(info.read_only){
      historyMode='observations';
      $('source').textContent='云端只读';
      $('active').classList.add('summary');
      $('settingsTitle').textContent='华为云设备影子';
      $('toggle').hidden=true;
      document.querySelector('.alerts h2').textContent='回读核对';
      document.querySelector('.records h2').textContent='云端回读记录';
      document.querySelector('.tabs').hidden=true;
      $('footer').textContent='IoTDA · 真实云端回读 · Python 模拟车';
      $('cloudBox').replaceChildren(add('p','华北-北京四 · SmartCockpit'),add('p','模拟车把温湿度和车灯状态上报到 IoTDA，再通过 MQTTS 查询自己的设备影子。采样时间和三项数值都一致时，页面才显示读数。'),add('p','请在华为云控制台向模拟车下发 Light 命令。此页面仅供监看。'));
      $('examples').replaceChildren();
      for(const path of ['status','observations']){
        const b=add('button','GET  '+path);
        b.onclick=async()=>{try{$('json').textContent=JSON.stringify(await api(path),null,2)}catch(e){$('json').textContent=e.message}$('json').hidden=false};
        $('examples').append(b)
      }
      document.querySelector('#docs h2').textContent='云端监看接口';
      document.querySelectorAll('#docs p')[1].textContent='当前模式只读。可查询状态和当前进程核对成功的最近记录。';
      document.querySelector('#docs p:last-child').textContent='仅本机可见。统计来自本次启动的模拟器。';
    }
    $('stages').replaceChildren();$('kind').replaceChildren();
    info.stages.forEach((stage,i)=>{
      const b=add('button');b.append(add('b','0'+(i+1)),document.createTextNode(stage));b.onclick=()=>setMock({stage});$('stages').append(b)
    });
    info.event_types.forEach(type=>$('kind').append(add('option',type)));
    note(info.read_only?'未连接实板。读数来自模拟车。':'灯光以设备回读为准。');
    if(info.auth_required){$('auth').showModal();return}
    await sync(true);
  }catch(e){warning(e.message)}
}
init();setInterval(()=>{if(!document.hidden)sync()},3000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)sync()});
