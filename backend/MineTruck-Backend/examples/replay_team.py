"""三组联调协议自测。启动独立回环模拟服务，不会附着到正在演示的进程或现实设备。"""
import argparse,json,sys,tempfile,threading,time
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
from unittest.mock import patch
from waitress import create_server
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app import create_app
from gateways import MockGateway
from domain import iso,Problem
from team_api import decide

def verify(condition, label):
    if not condition:
        raise RuntimeError('未通过 '+label)

def run():
    fixture=json.loads((ROOT/'examples/team_fixture.json').read_text(encoding='utf-8-sig'))
    latest='/api/hmi/latest'
    command='/api/hmi/command'
    mine='/api/mine/'
    steps=[]
    group={k:fixture['visionEvents'][0][k] for k in ('vehicleId','runId','taskId')}
    task=mine+'tasks/'+group['taskId']+'/'
    readers={k:build_opener(ProxyHandler({})) for k in ('android','dashboard','tester')}
    report=dict(version='2.0',source='test_fixture',startedAt=iso(),physicalBoard=False,cloudCalls=0,
                clients='两个本机 HTTP 客户端模拟 android 和 dashboard，另有一个故障注入端。未操作网络或实板。',
                fixtureDecisions=[],exchanges=steps)
    for event in fixture['lightCases']:
        result=decide(event,'DEMO-DEVICE-01',group['vehicleId'])
        verify(result==event['expected'],event['requestId'])
        report['fixtureDecisions'].append(dict(requestId=event['requestId'],outcome=result))
    with tempfile.TemporaryDirectory() as d:
        g=MockGateway()
        app=create_app(gateway=g,db_path=Path(d)/'test.db')
        server=create_server(app,host='127.0.0.1',port=0,threads=6)
        url=f'http://127.0.0.1:{server.effective_port}'
        worker=threading.Thread(target=server.run,daemon=True)
        worker.start()
        def call(label,client,path,body=None,expected=200):
            args=None if body is None else json.dumps(body,allow_nan=False).encode('utf8')
            req=Request(url+path,data=args,headers={'Content-Type':'application/json'})
            try: r=readers[client].open(req,timeout=10)
            except HTTPError as exc: r=exc
            with r:
                result=json.load(r)
                verify(r.status==expected,(label+' HTTP '+str(r.status)))
                steps.append(dict(no=len(steps)+1,case=label,client=client,method=req.get_method(),path=path,
                                  request=body,http=r.status,response=result,receivedAt=iso()))
                return result

        def dev(label,**values):
            return call(label,'tester','/api/v1/mock',dict(vehicle_id='DEMO-DEVICE-01',**values))
        def light(index,expected=200):
            source=fixture['lightCases'][index]
            req={k:source[k] for k in ('vehicleId','requestId','client','command')}
            return call(source['requestId'],source['client'],command,req,expected)
        def act(label,endpoint,code=201,**more):
            nonlocal revision
            actor='android' if endpoint=='departure' else 'dashboard'
            record=call(label,actor,task+endpoint,dict(group,revision=revision,**more),code)
            if code==201: revision=record['task']['revision']
            return record
        try:
            a=call('在线','android',latest)
            b=call('大屏同车','dashboard',latest)
            for k in ('deviceId','vehicleId','sampleTime','properties','units'):
                verify(a[k]==b[k],'同车同一采样')
            verify(a['properties']==fixture['telemetryCases'][0]['state']['properties'],'七属性')
            dev('注入离线',online=False)
            stale=call('离线有缓存','dashboard',latest)
            verify(stale['stale'] and stale['sampleTime']==a['sampleTime'] and stale['properties']==a['properties'],'旧值')
            dev('恢复连接',online=True)
            on=light(0)
            verify(on['confirmedSampleTime']>on['sentAt'] and on['observedLamp']=='ON','安卓角色开灯')
            verify(call('大屏核对开灯','dashboard',latest)['properties']['lampSt']=='ON','另一端同步')
            dev('注入无新回报',fault='timeout')
            timeout=light(2,504)
            verify(timeout['status']=='timeout' and timeout['observedLamp']=='ON' and not timeout['confirmedSampleTime'],'旧 ON')
            dev('恢复正常回读',fault='normal')
            off=light(1)
            verify(off['confirmedSampleTime']>off['sentAt'] and off['observedLamp']=='OFF','大屏角色关灯')
            verify(call('安卓核对关灯','android',latest)['properties']['lampSt']=='OFF','两端 OFF')
            dev('注入拒绝',fault='refuse')
            rejected=light(3,502)
            verify(rejected['status']=='rejected' and rejected['cloudAccepted'] is False,'模拟云端拒绝')
            dev('解除故障',fault='normal')
            normal=call('注入前最新样本','android',latest)
            with patch.object(g,'read',side_effect=Problem(502,'cloud_error','本机测试注入上游不可用')):
                loss=call('模拟上游中断','android',latest,expected=503)
                verify(loss['stale'] and loss['cached'] and loss['sampleTime']==normal['sampleTime'],'中断保留时间')
                revision=call('上游异常时创建仿真任务','dashboard',mine+'tasks',group.copy(),201)['task']['revision']
                act('装载结束，通道占用','progress',stage='待确认',channel='占用')
                v=fixture['visionEvents']
                with patch.object(g,'send') as shot:
                    def vision(i,expected=201,label=None):
                        return call(label or v[i]['checkId'],'android',mine+'vision-events',v[i],expected)
                    vision(0)
                    verify(vision(0,200,'重复帧')['replayed'],'幂等回执')
                    verify(act('戴帽仍占道','departure',409,driverConfirmed=True)['error']=='blocked_channel','拒绝占道发车')
                    for i in (1,2):
                        act('开启检查 '+str(i+1),'checks',source='test_fixture')
                        vision(i)
                    verify(vision(1,409,'拒绝上一轮')['error']=='old_check','旧检查')
                    call('拒绝错车','android',mine+'vision-events',dict(v[2],vehicleId='OTHER'),400)
                    waiting=act('通道清空，等待确认','progress',stage='待确认',channel='清空')
                    verify(waiting['task']['stage']=='待确认' and not waiting['task']['driverConfirmed'],'清空不能自动发车')
                    started=act('司机确认仿真发车','departure',driverConfirmed=True)
                    verify(started['task']['stage']=='运输','司机确认')
                    for i,risk in enumerate(fixture['riskEvents']):
                        if i==8:
                            act('进入卸料','progress',stage='卸料')
                            act('完成运单','progress',stage='完成')
                        call('风险 '+risk['eventId']+' '+risk['status'],'android',mine+'hazard-events',risk,201)
                        sync=call('大屏风险核对 '+str(i+1),'dashboard',mine+'state?after=999999')
                        verify(sync['activeRisks']==([risk] if risk['status']=='active' else []),'风险同步')
                    result=call('仿真任务及时间线','dashboard',mine+'state')
                    from collections import Counter
                    counts=Counter(item['kind'] for item in result['events'])
                    verify(counts==dict(tasks=1,progress=4,checks=2,vision=3,departure=1,hazard=10)
                           and not result['activeRisks'] and result['task']['stage']=='完成',
                           '确认、佩戴提示与五类风险')
                    for expected,item in zip(fixture['taskTimeline'],[x['response']['task'] for x in steps
                            if x['http']==201 and (x['path']==mine+'tasks' or x['path'].endswith(('/progress','/departure')))],strict=True):
                        verify(all(item[k]==v for k,v in expected.items() if k!='time'),'任务阶段对应')
                    verify(not shot.called,'场景未下发设备命令')
                    report['sceneGatewaySendCount']=shot.call_count
            verify(not call('模拟上游恢复','dashboard',latest)['stale'],'上游恢复')
            final=call('结束核验','android',latest)
            verify(final['properties']['lampSt']=='OFF','最终关灯')
            report.update(result='通过',finishedAt=iso(),lampSt='OFF',activeRisks=0,
                          exchangesCount=len(steps),sceneRecords=result['cursor'])
        finally:
            server.close()
            worker.join(3)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--save',type=Path,help='保存到尚不存在的 JSON 文件')
    args=p.parse_args()
    data=run()
    if args.save:
        with args.save.open('x',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2)
    print('版本',data['version'],data['result'],'HTTP 次数',data['exchangesCount'],'仿真记录',data['sceneRecords'],
          '云请求',data['cloudCalls'],'场景发令',data['sceneGatewaySendCount'],'最终灯态',data['lampSt'])
