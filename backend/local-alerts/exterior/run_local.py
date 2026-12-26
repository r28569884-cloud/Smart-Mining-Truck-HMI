"""只开放正式后台的场景读写子集。测试数据仅留在本机当前进程。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer
import argparse
import sys
import webbrowser

BASE = Path(__file__).resolve().parent
BACKEND = Path(__file__).resolve().parents[2] / 'MineTruck-Backend'
if not (BACKEND / 'app.py').is_file():
    sys.exit('请保留仓库中的 backend/MineTruck-Backend 源码及其相对路径。')
sys.path.insert(0, str(BACKEND))
from app import create_app
from domain import iso
from flask import request, send_from_directory
from waitress import create_server

def build(folder):
    app = create_app(db_path=Path(folder) / 'offline.sqlite3',
                     team={'vehicleId':'TRUCK-01', 'checkSeconds':600})
    scene = app.extensions['scene']
    task = scene.post('tasks', {'vehicleId':'TRUCK-01'})[0]['task']
    ref = {k: task[k] for k in ('vehicleId','taskId','runId','revision')}
    scene.post('progress', dict(ref, stage='待确认',source='test_fixture'),task['taskId'])
    check_path = '/api/mine/tasks/' + task['taskId'] + '/checks'
    allowed = {'/m3','/m3.js','/m3.css','/api/mine/state','/api/mine/vision-events',
               '/api/mine/hazard-events', check_path}

    @app.before_request
    def limited():
        if request.path not in allowed or request.remote_addr != '127.0.0.1':
            return {'accepted':False,'message':'仅允许本机访问车外事件接口。'}, 403

    @app.get('/m3')
    def panel():
        return send_from_directory(BASE/'web','index.html')

    @app.get('/m3.js')
    def script():
        return send_from_directory(BASE/'web','m3.js')

    @app.get('/m3.css')
    def styles():
        return send_from_directory(BASE/'web','m3.css')

    @app.after_request
    def trace(response):
        if request.method == 'POST' and request.path in allowed:
            print(iso(), request.path, response.status_code, flush=True)
        return response
    return app

def check(app):
    c=app.test_client()
    def state():
        return c.get('/api/mine/state').get_json()
    initial=state()
    t=initial['task']
    ids={k:t[k] for k in ('runId','taskId','vehicleId')}
    def submit(path,body,code=201):
        r=c.post('/api/mine/'+path,json=body)
        if r.status_code!=code:
            raise RuntimeError((path,code,r.status_code))
    for path in ('/m3','/m3.css','/m3.js'):
        with c.get(path) as file:
            assert file.status_code == 200, path
    assert c.get('/api/hmi/latest').status_code==403
    assert c.post('/api/light',json={}).status_code==403
    assert c.post('/api/hmi/command',json={}).status_code==403
    assert c.get('/api/mine/state',environ_base={'REMOTE_ADDR':'192.0.2.5'}).status_code==403
    for i,value in enumerate(('UNKNOWN','SUSPECTED_NO_HELMET','WORN'),1):
        submit('vision-events',dict(ids,checkId=t['checkId'],source='test_fixture',
                capturedAt=iso(),sampleSeq=i,result=value))
        assert state()['task']['vision']['result']==value
    base=dict(ids,eventId='T-1',type='摩托车接近',source='test_fixture',estimatedDistanceM=None)
    for idx,(status,risk) in enumerate([('active','warning'),('active','danger'),('cleared','none')]):
        event=dict(base,capturedAt=f'2026-01-01T09:00:0{idx}+08:00',status=status,riskLevel=risk)
        submit('hazard-events',event)
        submit('hazard-events',event,200)
        a=state()['activeRisks']
        assert (len(a)==1 and a[0]['riskLevel']==risk) if idx<2 else not a
    submit('hazard-events',dict(event,status='escalated'),400)
    submit('hazard-events',dict(event,status='active',riskLevel='warning',capturedAt=iso()),409)
    submit('hazard-events',dict(event,eventId='T-2',type='交通锥',status='active',riskLevel='danger'),400)
    submit('tasks/'+t['taskId']+'/checks',dict(ids,revision=t['revision'],source='camera'))
    assert state()['task']['inputSource']=='camera'
    submit('vision-events',dict(ids,checkId=t['checkId'],source='test_fixture',
            sampleSeq=4,result='WORN',capturedAt=iso()),409)
    submit('vision-events',dict(ids,checkId=state()['task']['checkId'],source='camera',
            sampleSeq=1,result='UNKNOWN',capturedAt=iso()))
    assert state()['task']['vision']['result']=='UNKNOWN'
    print('本机检查通过。未接手机、云端或硬件。')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--check',action='store_true')
    p.add_argument('--no-browser',action='store_true')
    args=p.parse_args()
    with TemporaryDirectory() as folder:
        app=build(folder)
        if args.check:
            if not __debug__:
                sys.exit('自检要求 Python 开启断言，请取消 -O。')
            check(app)
        else:
            try:
                server=create_server(app,host='127.0.0.1',port=5080,threads=4,max_request_body_size=8192)
            except OSError:
                sys.exit('5080 端口不可用。请先退出占用该端口的后台，勿与实板服务同时启动。')
            print('本地预警联调已启动。请打开 http://127.0.0.1:5080/m3 。按 Ctrl+C 结束。',flush=True)
            if not args.no_browser:
                Timer(.5,webbrowser.open,args=['http://127.0.0.1:5080/m3']).start()
            try:
                server.run()
            finally:
                server.close()
