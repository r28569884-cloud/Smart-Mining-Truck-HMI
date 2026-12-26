"""成员 4 的车内预警回放与安卓接入。仅在本地回环地址提供服务。"""
import argparse
from collections import deque
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Timer, Lock
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'MineTruck-Backend'))
from flask import request, send_from_directory
from waitress import create_server
from app import create_app
from domain import iso

HAZARD = '/api/mine/hazard-events'
STATE = '/api/mine/state'
INDOOR = ('疲劳驾驶','交班遗留背包','遗忘物品')
UI = {'/m4':'index.html','/m4.js':'m4.js','/m4.css':'m4.css'}
def samples():
    """合成的 IN-10 事件。界面以当前仿真任务编号和本轮事件编号替换示例值。"""
    for minute, name, tag in ((10, '疲劳驾驶', 'FAT'), (20, '交班遗留背包', 'BAG')):
        for second, status, level in ((0, 'active', 'warning'), (7, 'cleared', 'none')):
            yield dict(runId='SAMPLE-M4', taskId='TASK-M4', vehicleId='TRUCK-01',
                       eventId='SAMPLE-' + tag, type=name, source='test_fixture',
                       capturedAt=f'2026-01-01T09:{minute:02d}:{second:02d}+08:00',
                       status=status, riskLevel=level, estimatedDistanceM=None)


def build(directory, *, quiet=False):
    app = create_app(db_path=Path(directory)/'offline.sqlite3', team={'vehicleId':'TRUCK-01'})
    scene = app.extensions['scene']
    scene.post('tasks', {'vehicleId':'TRUCK-01'})
    receipts = deque(maxlen=200)
    mutex = Lock()

    @app.before_request
    def guard():
        if request.remote_addr!='127.0.0.1':
            return {'accepted':False,'message':'仅供本机使用'},403
        if request.path==HAZARD and request.method=='POST':
            body=request.get_json()
            if not isinstance(body,dict) or body.get('type') not in INDOOR:
                return {'accepted':False,'error':'not_interior','message':'请核对车内事件类型。'},400
            return
        if request.method=='GET' and request.path in (*UI,STATE,'/m4/records','/m4/examples'):
            return
        return {'accepted':False,'message':'本地联调只开放车内预警接口和关联页面。'},403

    for url, name in UI.items():
        app.add_url_rule(url, 'panel_'+name, lambda name=name:send_from_directory(ROOT/'web',name))

    @app.get('/m4/examples')
    def examples():
        return {'samples':list(samples())}

    @app.get('/m4/records')
    def records():
        with mutex:
            return {'createdAt':iso(),'simulationOnly':True,'limit':200,
                    'receipts':list(receipts),'state':scene.view()}

    @app.after_request
    def track(response):
        if request.method=='POST' and request.path==HAZARD and request.remote_addr=='127.0.0.1':
            reply=response.get_json(silent=True) or {}
            if not isinstance(reply,dict):
                reply={}
            row={'receivedAt':iso(),'http':response.status_code,
                 'accepted':reply.get('accepted') is True,'seq':reply.get('seq'),
                 'replayed':reply.get('replayed') is True,'error':reply.get('error')}
            if row['accepted']:
                # 仅保存通过正式接口校验的结果字段。非法请求的正文一律不入记录。
                body=request.get_json(silent=True) or {}
                row['body']={k:body[k] for k in ('runId','taskId','vehicleId','eventId','capturedAt',
                    'source','type','status','estimatedDistanceM','riskLevel','sampleSeq') if k in body}
            with mutex:
                receipts.append(row)
            if not quiet:
                print(row['receivedAt'],HAZARD,row['http'],row.get('error') or 'ok',flush=True)
        return response
    return app


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--no-browser',action='store_true')
    opt=parser.parse_args()
    if opt.check:
        import verify
        verify.run(lambda folder: build(folder,quiet=True))
        return
    with TemporaryDirectory() as folder:
        app=build(folder)
        try:
            server=create_server(app,host='127.0.0.1',port=5080,threads=3,max_request_body_size=8192)
        except OSError:
            sys.exit('5080 端口不可用。请先退出本机其他联调服务或正式后台。')
        print('车内预警联调已启动。浏览器打开 http://127.0.0.1:5080/m4  查看。',flush=True)
        print('本次只在本机记录。请在退出前导出结果，按 Ctrl+C 关闭。',flush=True)
        if not opt.no_browser:
            Timer(.6,webbrowser.open,args=['http://127.0.0.1:5080/m4']).start()
        try:
            server.run()
        finally:
            server.close()

if __name__=='__main__':
    main()
