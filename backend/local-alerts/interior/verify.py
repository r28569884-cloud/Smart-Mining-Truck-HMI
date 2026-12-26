"""完全离线的场景回归，测试事件与页面正式运行的记录分开。"""
from datetime import timedelta
from tempfile import TemporaryDirectory
from domain import iso, now


def run(build):
    with TemporaryDirectory() as db:
        app=build(db)
        client=app.test_client()
        def state():
            return client.get('/api/mine/state').get_json()
        def submit(body,status=201):
            r=client.post('/api/mine/hazard-events',json=body)
            if r.status_code!=status:
                raise AssertionError((status,r.status_code,r.get_json()))
            return r.get_json()
        for path in ('/m4','/m4.js','/m4.css'):
            with client.get(path) as page:
                assert page.status_code==200 and len(page.data)>100
        task=state()['task']
        ref={k:task[k] for k in ('vehicleId','taskId','runId')}
        examples=client.get('/m4/examples').get_json()['samples']
        assert [(e['type'], e['status']) for e in examples]==[
             ('疲劳驾驶','active'),('疲劳驾驶','cleared'),('交班遗留背包','active'),('交班遗留背包','cleared')]
        for original in examples:
            event=dict(original,**ref)
            assert event['source']=='test_fixture'
            answer=submit(event)
            replay=submit(event,200)
            assert answer['accepted'] and not answer['replayed']
            assert replay['replayed'] and replay['seq']==answer['seq']
            active=state()['activeRisks']
            if event['status']=='active':
                assert len(active)==1 and active[0]==event
            else:
                assert active==[]
        assert len([e for e in state()['events'] if e['kind']=='hazard'])==4
        first=dict(examples[0],**ref)
        submit(first,409)
        item=dict(first,eventId='ITEM-A',type='遗忘物品',capturedAt=iso(now()-timedelta(seconds=2)),source='camera')
        submit(dict(item,taskId='bad'),409)
        submit(dict(item,estimatedDistanceM=2),400)
        submit(dict(item,type='行人接近'),400)
        submit(dict(item,source='invalid'),400)
        submit(dict(item,capturedAt='invalid'),400)
        submit(dict(item,capturedAt=iso(now()-timedelta(minutes=3))),409)
        submit(dict(item,jpg='discard-me'),400)
        submit(item)
        submit(dict(item,type='交班遗留背包'),409)
        submit(dict(item,source='synthetic_view'),409)
        submit(dict(item,riskLevel='danger'),409)
        danger=dict(item,riskLevel='danger',capturedAt=iso(now()-timedelta(seconds=1)))
        submit(danger)
        assert state()['activeRisks'][0]['riskLevel']=='danger'
        submit(dict(danger,status='cleared',riskLevel='none',estimatedDistanceM=None,capturedAt=iso()))
        assert not state()['activeRisks']
        for path in ('/api/hmi/latest','/api/v1/health','/team'):
            assert client.get(path).status_code==403
        for path in ('/api/light','/api/hmi/command','/api/mine/tasks','/api/mine/vision-events'):
            assert client.post(path,json={}).status_code==403
        assert client.get('/m4',environ_base={'REMOTE_ADDR':'192.168.0.3'}).status_code==403
        assert client.post('/api/mine/hazard-events',json=item,headers={'Origin':'http://example.invalid'}).status_code==403
        receipt=client.get('/m4/records')
        assert b'discard-me' not in receipt.data
        rows=receipt.get_json()['receipts']
        assert len([r for r in rows if r['http']==201])==7
        assert not any('body' in r for r in rows if not r['accepted'])
        print('IN-10 两对事件、重复提交、升级、解除、异常拒绝及记录检查通过。测试不访问云端或手机。')
