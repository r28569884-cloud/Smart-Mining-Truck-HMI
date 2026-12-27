"""三组联调接口草案。与原 API 共用同一个 Vehicle 和同一份命令日志。"""
from flask import request, send_from_directory
from domain import ID, VEHICLE, Problem, require, parse_time, iso, now
from scene import Scene, keys, ident

FIELDS = ('Temp','Humi','Lumi','carSpd','btrNum','egnSt','lampSt',
          'condiStr','tempDegree','fenDegree')
UNITS = dict(zip(FIELDS,('℃','%RH','Nits','km/h','%','ON/OFF','ON/OFF',
                         'ON/OFF','℃','档')))
# command_name -> (物模型参数名, 允许值/范围)
CONTROL_COMMANDS = {
    'enGin': ('engin', ('ON', 'OFF')),
    'ACon': ('AC', ('ON', 'OFF')),
    'Temp': ('degree', (16, 30)),
    'Fen': ('degree', (0, 8)),
}

def decide(case,device,vehicle):
    """按公共样例复核最终状态。没有新回报时应等到约定时限再返回 timeout。"""
    if case['vehicleId']!=vehicle:
        return 'wrong_vehicle'
    command=case['command']
    if not case['cloudAccepted']:
        return 'rejected'
    reply=case.get('lastReport')
    if (reply and reply['deviceId']==device and reply['vehicleId']==vehicle
        and reply.get('online') is True and reply.get('stale') is False
        and (reply.get('properties') or {}).get('lampSt')==command['paras']['Light']
        and reply.get('sampleTime') and parse_time(reply['sampleTime'])>parse_time(case['requestedAt'])):
        return 'confirmed'
    return 'timeout'

def command_view(record):
    err=record['error']
    state=record['status']
    if err in ('readback_timeout','cloud_timeout'):
        state='timeout'
    elif err in ('offline','lost_connection'):
        state='offline'
    elif err in ('cloud_error','cloud_auth','cloud_throttled','cloud_target','cloud_unavailable'):
        state='unavailable'
    elif err in ('stale','clock_error','missing','lamp_missing'):
        state='stale'
    return dict(deviceId=record['device_alias'],vehicleId=record['vehicle_alias'],requestId=record['request_id'],
                client=record['client'],target=record['Light'],requestedAt=record['requested_at'],
                sentAt=record['sent_at'],previousSampleTime=record['baseline_at'],
                cloudAccepted={'1':True,'0':False}.get(record['accepted']),
                acceptedObservedAt=record['accepted_at'],deviceAckObservedAt=record['ack_at'],
                deviceResultCode=0 if record['ack_code']=='0' else None,boardExecutedAt=None,
                lastReportTime=record['sample_time'],observedLamp=record['observed_lamp'],
                confirmedSampleTime=record['new_report_at'],finishedAt=record['finished_at'],
                status=state,error=err,message=record['message'],httpStatus=record['http_status'])

def control_view(record):
    err = record['error']
    state = record['status']
    if err in ('readback_timeout', 'cloud_timeout'):
        state = 'timeout'
    elif err in ('offline', 'lost_connection'):
        state = 'offline'
    elif err in ('cloud_error','cloud_auth','cloud_throttled','cloud_target',
                 'cloud_unavailable','control_unsupported'):
        state = 'unavailable'
    elif err in ('stale','clock_error','missing','readback_missing'):
        state = 'stale'
    return dict(deviceId=record['device_alias'], vehicleId=record['vehicle_alias'],
                requestId=record['request_id'], client=record['client'],
                commandName=record['command_name'], parameter=record['param_name'],
                target=record['target_value'], requestedAt=record['requested_at'],
                sentAt=record['sent_at'], previousSampleTime=record['baseline_at'],
                cloudAccepted={'1': True, '0': False}.get(record['accepted']),
                acceptedObservedAt=record['accepted_at'],
                deviceAckObservedAt=record['ack_at'],
                deviceResultCode=0 if record['ack_code'] == '0' else None,
                boardExecutedAt=None, lastReportTime=record['sample_time'],
                observed=record['observed'], confirmedSampleTime=record['new_report_at'],
                finishedAt=record['finished_at'], status=state, error=err,
                message=record['message'], httpStatus=record['http_status'])

def install_team(app,car,store,gateway,team):
    team={} if team is None else team
    if not isinstance(team,dict) or set(team)-{'vehicleId','deviceId','checkSeconds'}:
        raise ValueError('三组参数只允许车辆、设备别名和检查窗口。')
    mock=gateway.source=='mock'
    if mock:
        vehicle=team.get('vehicleId','TRUCK-01')
        device=team.get('deviceId','DEMO-DEVICE-01')
    else:
        vehicle=getattr(gateway,'public_vehicle','TRUCK-01')
        device=getattr(gateway,'public_device',VEHICLE)
        if team.get('deviceId',device)!=device or team.get('vehicleId',vehicle)!=vehicle:
            raise ValueError('联调别名和服务端设备映射不符。')
    seconds=team.get('checkSeconds',45)
    if not all(isinstance(x,str) and ID.fullmatch(x) for x in (vehicle,device)) or type(seconds) is not int or not 5<=seconds<=600:
        raise ValueError('请检查 ID 和检查时长。')
    scene=Scene(vehicle,seconds)
    app.extensions['scene']=scene
    origin='test_fixture' if mock else ('cloud_simulator' if getattr(gateway,'simulation_only',False) else 'iotda')
    identity=dict(deviceId=device,vehicleId=vehicle,source=origin)
    app.extensions['team_identity']=identity
    def commands():
        return [command_view(r) for r in store.commands(100)
                if r['vehicle_alias']==vehicle and r['device_alias']==device and r['link']==gateway.source][:20]

    def controls():
        return [control_view(r) for r in store.controls(100)
                if r['vehicle_alias']==vehicle and r['device_alias']==device and r['link']==gateway.source][:20]

    @app.get('/team')
    def team_home():
        return send_from_directory(app.static_folder,'team.html')

    @app.get('/api/hmi/latest')
    def latest():
        snapshot=car.read()
        stale=snapshot['state']!='fresh'
        props=snapshot['last_properties'] if stale else snapshot['properties']
        stamp=snapshot['last_valid_time'] if stale else snapshot['sample_time']
        recent=commands()
        return {**identity,'online':snapshot['online'],'sampleTime':stamp,'stale':stale,
                **({'telemetryOnly': True} if getattr(gateway, 'telemetry_only', False) is True else {}),
                **({'mockFault':snapshot.get('mock_fault')} if mock else {}),
                'cached':bool(stale and stamp),'properties':{k:props.get(k) for k in FIELDS} if props else None,
                'units':UNITS,'state':snapshot['state'],'serverTime':snapshot['server_time'],
                'ttlSeconds':car.ttl,'verifySeconds':gateway.verify_seconds,
                'lastCommand':recent[0] if recent else None,'error':snapshot.get('error')},503 if snapshot.get('error') else 200

    @app.post('/api/hmi/command')
    def command():
        data=request.get_json()
        keys(data,{'requestId','vehicleId','client','command'},('deviceId',))
        if data['vehicleId']!=vehicle or data.get('deviceId',device)!=device:
            raise Problem(400,'wrong_vehicle','车号或设备别名不匹配，未发令。')
        require(data['client'] in ('android','dashboard'),'client 仅接受 android 或 dashboard。')
        reqid=ident(data['requestId'])
        cmd=data['command']
        keys(cmd,{'service_id','command_name','paras'})
        name=cmd['command_name']
        require(cmd['service_id']=='SmartCockpit',
                '仅接受 SmartCockpit 服务命令。')
        if name=='Light':
            keys(cmd['paras'],{'Light'})
            target=cmd['paras']['Light']
            require(target in ('ON','OFF'),'Light 参数只能是 ON 或 OFF。')
            record,repeated=car.light(reqid,target,data['client'],device,vehicle)
            return {**identity,**command_view(record),'replayed':repeated},record['http_status'] or 202
        spec=CONTROL_COMMANDS.get(name)
        require(spec is not None,
                '仅接受 Light、enGin、ACon、Temp、Fen 命令。')
        param_name,allowed=spec
        keys(cmd['paras'],{param_name})
        value=cmd['paras'][param_name]
        if name in ('enGin','ACon'):
            require(value in ('ON','OFF'), name+' 参数只能是 ON 或 OFF。')
            target=value
        else:
            require(type(value) is int and allowed[0] <= value <= allowed[1],
                    name+' degree 超出范围。')
            target=str(value)
        record,repeated=car.control(reqid,name,target,data['client'],device,vehicle)
        return {**identity,**control_view(record),'replayed':repeated},record['http_status'] or 202

    @app.get('/api/hmi/commands')
    def history():
        return {**identity,'items':commands()}

    @app.get('/api/hmi/controls')
    def control_history():
        return {**identity,'items':controls()}

    @app.get('/api/mine/state')
    def mine_state():
        after=request.args.get('after','0')
        require(after.isascii() and after.isdigit() and len(after)<=18,'after 应为非负序号。')
        return scene.view(int(after))

    def attach(kind,path):
        def submit(task_id=None):
            return scene.post(kind,request.get_json(),task_id)
        app.add_url_rule('/api/mine/'+path,'scene_'+kind,submit,methods=['POST'])
    attach('tasks','tasks')
    for method in ('progress','departure','checks'):
        attach(method,'tasks/<task_id>/'+method)
    attach('vision','vision-events')
    attach('hazard','hazard-events')
