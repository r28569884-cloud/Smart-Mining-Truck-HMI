"""一个进程、一趟当前运单。只处理三组场景的元数据，绝不调用设备网关。"""
from collections import deque
from copy import deepcopy
import math
import secrets
from threading import RLock
import time
from domain import Problem, ID, TYPES, now, iso, parse_time, require

SOURCES = ('test_fixture','camera','synthetic_view')
RESULTS = ('WORN','SUSPECTED_NO_HELMET','UNKNOWN')
RISKS = TYPES + ('行人横穿','落石占道','前车停驻','交班遗留背包')
GROUP = {'runId','taskId','vehicleId'}

def ident(value):
    require(isinstance(value,str) and bool(ID.fullmatch(value)), '编号使用 1 至 64 位字母、数字、下划线或短横线。')
    return value

def keys(data, needed, allowed=()):
    require(isinstance(data,dict) and needed <= set(data) <= needed | set(allowed), '字段缺失或包含未约定字段。')

def check(ok, code, message):
    if not ok:
        raise Problem(409,code,message)

def capture(data):
    require(data['source'] in SOURCES,'来源须为 camera、synthetic_view 或 test_fixture。')
    try:
        dt=parse_time(data['capturedAt'])
    except (ValueError, OverflowError):
        raise Problem(400,'invalid_time','capturedAt 需为带时区的 ISO 8601 时间。')
    if data['source']!='test_fixture':
        age=(now()-dt).total_seconds()
        check(-5<=age<=60, 'expired_event', '采集时间过期或超前，请检查时钟。')
    return dt

class Scene:
    def __init__(self, vehicle, seconds):
        self.vehicle=vehicle
        self.seconds=seconds
        self.lock=RLock()
        self.state=None
        self.seq=0
        self.history=deque(maxlen=200)
        self.seen_tasks=set()
        self.frames={}
        self.hazards={}
        self.check_no=0
        self.receipts={}
        self.expires=0

    def view(self, after=0):
        with self.lock:
            state=deepcopy(self.state)
            if state:
                state['checkActive']=bool(state['checkId'] and time.monotonic()<self.expires)
            return dict(vehicleId=self.vehicle,source='simulation',simulationOnly=True,task=state,
                        activeRisks=[item for item in self.hazards.values() if item['status']=='active'],
                        events=[v for v in self.history if v['seq']>after],
                        cursor=self.seq,historyGap=bool(self.history and after < self.history[0]['seq']-1))

    def post(self, kind, data, task_id=None):
        with self.lock:
            require(isinstance(data,dict),'正文须为 JSON 对象。')
            if data.get('vehicleId') != self.vehicle:
                raise Problem(400,'wrong_vehicle','车号与本服务不符。')
            if kind!='tasks':
                check(self.state and data.get('runId')==self.state['runId']
                      and data.get('taskId')==self.state['taskId']
                      and (task_id is None or task_id==self.state['taskId']),
                      'wrong_task','任务或运行批次不一致。')
            if kind in ('checks','progress','departure'):
                check(type(data.get('revision')) is int and data['revision']==self.state['revision'],
                      'old_revision','请先刷新场景版本。')
            replay=getattr(self,'_on_'+kind)(data)
            if not replay:
                self.seq+=1
                if kind in ('tasks','progress','departure','checks'):
                    self.state['revision']+=1
                self.history.append(dict(seq=self.seq,kind=kind,receivedAt=iso(),
                                         body=deepcopy(data),stage=self.state['stage'],
                                         checkId=self.state['checkId'],revision=self.state['revision']))
            return dict(accepted=True,replayed=bool(replay),seq=replay or self.seq,simulationOnly=True,
                        task=deepcopy(self.state)),200 if replay else 201

    def _on_tasks(self,d):
        keys(d,{'vehicleId'},('runId','taskId','loadZone','unloadZone'))
        check(not self.state or self.state['stage']=='完成','task_active','本机只演示单趟任务，请先完成当前任务。')
        for name in ('loadZone','unloadZone'):
            if name in d:
                require(isinstance(d[name],str) and 0<len(d[name])<=40,'区域名最长 40 字。')
        run=ident(d.get('runId','RUN-'+secrets.token_hex(4)))
        task=ident(d.get('taskId','HAUL-'+secrets.token_hex(4)))
        check((run,task) not in self.seen_tasks,'old_task','旧任务组合不可复用。')
        check(not any(i['status']=='active' for i in self.hazards.values()),'active_risk','请先解除上一任务的活动预警。')
        self.state=dict(runId=run,taskId=task,vehicleId=self.vehicle,revision=0,stage='装载',
                        channel='未知',driverConfirmed=False,checkId=None,inputSource=None,vision=None,
                        loadZone=d.get('loadZone','采场'),unloadZone=d.get('unloadZone','破碎站'))
        d.update(runId=run,taskId=task)
        self.seen_tasks.add((run,task))
        self.frames.clear()
        self.hazards.clear()
        self.receipts.clear()
        self.check_no=0

    def _open(self,source):
        require(source in SOURCES,'检查来源不合法。')
        self._close()
        self.check_no+=1
        self.state.update(checkId=f'CHECK-{self.check_no:02d}',inputSource=source,
                          vision=None,openedAt=iso(),checkSeconds=self.seconds)
        self.expires=time.monotonic()+self.seconds

    def _close(self):
        self.state.update(checkId=None,inputSource=None,vision=None)
        self.expires=0
        self.frames.clear()

    def _on_checks(self,d):
        keys(d,GROUP|{'revision','source'})
        check(self.state['stage']=='待确认','wrong_stage','仅待确认阶段可重新检查。')
        self._open(d['source'])

    def _on_progress(self,d):
        keys(d,GROUP|{'revision','stage'},('channel','source'))
        new=d['stage']
        old=self.state['stage']
        if old in ('装载','待确认') and new=='待确认':
            channel=d.get('channel','未知')
            require(channel in ('未知','占用','清空'),'通道状态无效。')
            if old=='装载':
                self._open(d.get('source','test_fixture'))
            else:
                require('source' not in d,'切换来源请新开检查轮次。')
            self.state.update(stage=new,channel=channel)
        else:
            check((old,new) in (('运输','卸料'),('卸料','完成')),
                  'wrong_stage','不允许跳过装载、清空通道或司机确认。')
            require('channel' not in d and 'source' not in d,'本阶段不接收检查信息。')
            self.state['stage']=new

    def _on_departure(self,d):
        keys(d,GROUP|{'driverConfirmed','revision'})
        require(d['driverConfirmed'] is True,'需要司机显式确认。')
        check(self.state['stage']=='待确认','wrong_stage','当前任务不处于待确认阶段。')
        check(self.state['channel']=='清空','blocked_channel','通道占用或未知，不能在仿真场景中发车。')
        self._close()
        self.state.update(stage='运输',driverConfirmed=True)

    def _on_vision(self,d):
        keys(d,GROUP|{'checkId','sampleSeq','source','result','capturedAt'})
        check(self.state['checkId'] and self.state['checkId']==d['checkId'],'old_check','检查轮次已失效。')
        check(time.monotonic()<self.expires,'expired_check','检查窗口已过期。')
        check(self.state['inputSource']==d['source'],'wrong_source','切换来源请另开检查。')
        seq=d['sampleSeq']
        require(type(seq) is int and 0<seq<=2147483647,'样本序号须为正整数。')
        require(d['result'] in RESULTS,'未知佩戴结论。')
        stamp=capture(d)
        if d['source']!='test_fixture':
            check(stamp>=parse_time(self.state['openedAt']),'old_capture','采样早于本轮检查。')
        if seq in self.frames:
            original,receipt=self.frames[seq]
            check(original==d,'frame_conflict','同一帧的内容发生冲突。')
            return receipt
        check(not self.frames or seq>max(self.frames),'old_frame','样本序号倒退。')
        if self.frames:
            check(stamp>=parse_time(self.state['vision']['capturedAt']),'old_capture','采集时间倒退。')
        self.frames[seq]=(d.copy(),self.seq+1)
        self.state['vision']=d.copy()

    def _on_hazard(self,d):
        keys(d,GROUP|{'eventId','capturedAt','source','type','status','estimatedDistanceM','riskLevel'},
             ('sampleSeq','pixelBox','checkId'))
        stamp=capture(d)
        eid=ident(d['eventId'])
        if 'checkId' in d:
            check(self.state['checkId'] and d['checkId']==self.state['checkId'] and time.monotonic()<self.expires,
                  'old_check','检查轮次已失效。')
            check(d['source']==self.state['inputSource'],'wrong_source','输入来源不匹配。')
        if 'sampleSeq' in d:
            require(type(d['sampleSeq']) is int and d['sampleSeq']>0,'帧号无效。')
        if 'pixelBox' in d:
            box=d['pixelBox']
            require(isinstance(box,list) and len(box)==4 and all(type(x) is int and x>=0 for x in box)
                    and box[2]>box[0] and box[3]>box[1],'像素框格式为 [左,上,右,下]。')
        require(d['type'] in RISKS and d['status'] in ('active','cleared'),'风险类型或状态无效。')
        active=d['status']=='active'
        require(d['riskLevel'] in (('warning','danger') if active else ('none',)),'风险等级与状态不符。')
        distance=d['estimatedDistanceM']
        if distance is not None:
            require(active and d['type'] not in ('疲劳驾驶','遗忘物品','交班遗留背包') and
                    type(distance) in (int,float) and 0<=distance<=100000 and math.isfinite(distance),
                    '车内、解除及距离未知时传 null。其余使用非负米数。')
        last=self.hazards.get(eid)
        if last:
            check(d['type']==last['type'] and d['source']==last['source'],'event_conflict','事件类型或来源改变。')
            if d==last:
                return self.receipts[eid]
            check(last['status']=='active' and stamp>parse_time(last['capturedAt']),
                  'old_event','已解除或迟到的事件不能覆盖当前状态。')
            if 'sampleSeq' in d and 'sampleSeq' in last:
                check(d['sampleSeq']>last['sampleSeq'],'old_frame','风险帧序号倒退。')
        else:
            check(active,'not_active','找不到该活动预警。')
        self.hazards[eid]=d.copy()
        self.receipts[eid]=self.seq+1
