"""v3.2 平板入口。单台平板，模拟与真实数据分离，云端只提供车况查询。"""
import html
import ipaddress
import logging
from pathlib import Path
import re
import secrets
import socket
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flask import request, Response
from waitress import create_server
from app import create_app, local_data
from bench_gateway import BenchGateway, connect_device, stationary
import bench_setup as cfg
import board_codec
from domain import Problem, VEHICLE
from gateways import MockGateway

HOME = local_data() / 'tablet32'
CONFIG = HOME / 'tablet.local.json'
PORT = 5080
LAN = tuple(map(ipaddress.ip_network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')))
MOCK_APIS = {('GET','/api/mine/state'), ('POST','/api/hmi/command'),
             ('POST','/api/mine/vision-events'), ('POST','/api/mine/hazard-events')}


def wifi(text):
    addr = ipaddress.IPv4Interface(text if '/' in text else text+'/24')
    if not any(addr.ip in prefix for prefix in LAN) or not 24 <= addr.network.prefixlen <= 30:
        raise ValueError('请填写私人热点的 IPv4 地址。')
    return addr


def tablet_app(gateway, db, addr, token, pin, audit=print):
    mock = isinstance(gateway, MockGateway)
    if not mock and (gateway.source != 'iotda' or not getattr(gateway, 'telemetry_only', False)):
        raise ValueError('真实车况只能使用只读网关。')
    host = str(addr.ip)
    authority = f'{host}:{PORT}'
    app = create_app(gateway=gateway, db_path=db, listen=host, token=token,
                     team={'checkSeconds':600}, ttl=20)
    identity = app.extensions['team_identity']
    if mock:
        scene = app.extensions['scene']
        task = scene.post('tasks', {'vehicleId':identity['vehicleId']})[0]['task']
        progress = {k:task[k] for k in ('vehicleId','taskId','runId','revision')}
        scene.post('progress', dict(progress, stage='待确认', source='test_fixture'), task['taskId'])
    mode = '联调后台（纯模拟）' if mock else '云端车况（只读）'
    lock = threading.Lock()
    paired = None
    last = None
    expires = time.monotonic() + 300

    def gate():
        ip = request.remote_addr
        if (not ip or ip == host or ipaddress.ip_address(ip) not in addr.network
                or request.host != authority or request.query_string
                or request.headers.get('Sec-Fetch-Site') not in (None, 'none', 'same-origin')):
            return '', 403
        if request.path == '/' + pin and request.method == 'GET':
            return
        if ip != paired:
            return '', 403
        if request.path == '/api/hmi/latest' and request.method == 'GET':
            return
        if mock and ((request.method,request.path) in MOCK_APIS or
                     (request.method == 'POST' and
                      re.fullmatch(r'/api/mine/tasks/[a-zA-Z0-9_-]+/checks',request.path))):
            return
        return '', 403

    # 其余 API 即便携带有效令牌也不可访问。只放行的接口仍须通过 app.py 校验。
    app.before_request_funcs[None].insert(0, gate)

    @app.get('/'+pin)
    def join():
        nonlocal paired
        with lock:
            if time.monotonic() >= expires or (paired and request.remote_addr != paired):
                return '', 403
            paired = request.remote_addr
        audit('平板已配对，请在应用中点“应用”。')
        return Response(f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>智驭矿卡</title>
<h2>{mode}</h2><p>只把下面地址填进 App，不带配对数字。</p><b>http://{authority}</b>
<p>长按下方令牌全选复制，不加 Bearer。不要录屏、截图或转发。</p>
<input readonly size="34" value="{html.escape(token,quote=True)}">
<p>设备别名　{identity['deviceId']}</p><p>车辆编号　{identity['vehicleId']}</p>
<p>确认超时　25 秒</p><p>退出联调后清空令牌。</p></html>""",
                        mimetype='text/html', headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})

    @app.after_request
    def observe(result):
        nonlocal last
        if request.path == '/api/hmi/latest' and result.status_code == 200:
            d = result.get_json(silent=True) or {}
            if d.get('source') != identity['source'] or (not mock and d.get('telemetryOnly') is not True):
                return Response(status=503)
            status = (d.get('state'), d.get('sampleTime'))
            with lock:
                if last != status:
                    last = status
                    p = d.get('properties') or {}
                    if status[0] == 'fresh':
                        audit(f"平板读取 {status[1]}   车速 {p.get('carSpd')}   引擎 {p.get('egnSt')}   灯 {p.get('lampSt')}")
                    else:
                        audit(f'平板状态 {status[0]}，请核对主板与上报时间。')
        return result
    return app


def choose_uart():
    ports, _ = cfg.drivers()
    port = input('输入蓝色主板 USB UART 的 COM 号（如 COM7，勿选语音板）  ').strip().upper()
    if port not in ports:
        raise ValueError('未找到这个 CH340 串口。')
    return port


def check_uart(port):
    frames = board_codec.Frames()
    end = time.monotonic()+16
    with board_codec.open_board(port) as stream:
        for line in board_codec.board_lines(stream):
            row = frames.feed(line)
            if row:
                print('收到 17 项，温湿度', row['Temp'], row['Humi'], '车速',row['carSpd'],
                      '引擎',row['egnSt'],'灯',row['lampSt'])
                if frames.good >= 2:
                    print('两帧解析通过。已检查串口格式，未连接云端。')
                    return
            if time.monotonic() > end:
                break
    raise RuntimeError('未读到两帧有效数据。请核对串口、固件输出与原帧示例。')


def mock_input(vehicle, stop):
    print('仅模拟。可输入 20、41 或 0 改车速，offline 离线，online 恢复，reject 拒绝，timeout 超时，q 退出。')
    while not stop.is_set():
        try:
            cmd = input().strip().lower()
        except EOFError:
            cmd = 'q'
        if cmd == 'q':
            stop.set()
            return
        options = {'online':dict(online=True, fault='normal'), 'offline':dict(online=False),
                   'reject':dict(fault='reject'), 'timeout':dict(fault='timeout')}
        change = dict(carSpd=int(cmd)) if cmd in ('0','20','41') else options.get(cmd)
        if not change:
            print('未识别该选项。')
            continue
        try:
            vehicle.change_mock(dict(vehicle_id=VEHICLE, **change))
            print('已更新模拟状态。')
        except Problem as e:
            print(e.message)


def bridge(port, c, clients, serve, stopping):
    reader, writer, key = clients
    if reader.read().get('connection') != 'OFFLINE':
        raise RuntimeError('设备未离线，不能再开第二路上报。')
    def audit(kind, **values):
        if kind == 'report' and values.get('n') == 17:
            print('已收到 17 项上报回执。')
        elif kind == 'read_error':
            print('云端查询暂时失败。')
    gw = BenchGateway(reader, writer, None, audit, stopping)
    def connect():
        if not stationary(gw.props) or reader.read().get('connection') != 'OFFLINE':
            raise RuntimeError('要求主板车速为 0、引擎关、设备离线。')
        return connect_device(reader.device,c['host'].replace('.iotda-app.', '.iotda-device.'),key)
    with board_codec.open_board(port) as stream:
        gw.run(stream, connect, lambda: serve(gw))


def run(mode):
    if mode == 'setup':
        cfg.configure(config=CONFIG, alias='DEMO-DEVICE-01', hint='已上云选 06，电脑代上报选 07。')
        return
    if mode == 'uart':
        return check_uart(choose_uart())
    if mode not in ('mock','shadow','bridge'):
        raise ValueError('请选择 mock、uart、setup、shadow 或 bridge。')
    if mode != 'mock' and not CONFIG.is_file():
        raise ValueError('请先运行 05_setup，填写本机的项目标识。')
    try:
        candidates = socket.gethostbyname_ex(socket.gethostname())[2]
        print('本机地址候选', ', '.join(a for a in candidates if any(ipaddress.ip_address(a) in n for n in LAN)))
    except OSError:
        pass
    addr = wifi(input('请输入本机连接私人热点的 IPv4 地址（可用 ipconfig 查看）  ').strip())
    with socket.socket() as s:
        s.bind((str(addr.ip),PORT))
    if mode != 'mock':
        c = cfg.read_config(CONFIG)
        if mode == 'bridge':
            port = choose_uart()
            if input('确认主板静止、无人使用该设备身份，并授权上报 17 项车况，输入 YES 继续  ').strip() != 'YES':
                return
        auth = cfg.login(c, shadow_only=(mode=='shadow'))
        if not auth:
            return
    key = secrets.token_hex(16)
    pin = str(secrets.randbelow(9000000000)+1000000000)
    end = time.monotonic() + 1800
    stop = threading.Event()
    server = worker = None

    def stopping():
        return stop.is_set() or time.monotonic() >= end or (worker is not None and not worker.is_alive())

    with tempfile.TemporaryDirectory(prefix='tablet32-', ignore_cleanup_errors=True) as folder:
        def serve(gateway):
            nonlocal server,worker
            app = tablet_app(gateway, Path(folder)/'session.sqlite3',addr,key,pin)
            server = create_server(app,host=str(addr.ip),port=PORT,threads=4,connection_limit=16,
                                   channel_timeout=20,max_request_header_size=8192,max_request_body_size=8192)
            worker = threading.Thread(target=server.run,daemon=True)
            worker.start()
            print(f'\n平板浏览器  http://{addr.ip}:{PORT}/{pin}   5 分钟内配对，勿截图')
            print(f'App 服务地址  http://{addr.ip}:{PORT}   本次最多 30 分钟，Ctrl+C 结束。',flush=True)
            if mode == 'mock':
                threading.Thread(target=mock_input,args=(app.extensions['vehicle'],stop),daemon=True).start()
        try:
            if mode == 'bridge':
                bridge(port,c,auth,serve,stopping)
            else:
                if mode == 'shadow':
                    auth.telemetry_only = True
                    auth.cache_seconds = 6
                    serve(auth)
                else:
                    serve(MockGateway())
                while not stopping():
                    stop.wait(.3)
        finally:
            stop.set()
            if server:
                server.close()
            if worker:
                worker.join(timeout=2)


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    try:
        run(sys.argv[1] if len(sys.argv) == 2 else '')
    except (KeyboardInterrupt, EOFError):
        print('联调结束。')
    except Problem as exc:
        print('未完成',exc.code,exc.message)
        raise SystemExit(1)
    except (ValueError,RuntimeError) as exc:
        # 不显示外部库返回的异常内容或设备参数。
        text = str(exc)
        if re.match('^(请|设备|要求|主板|未|仅|蓝|配置|15 秒|云端|指定|COM[0-9]+ 未找到|无法打开 COM)',text):
            print(text)
        else:
            print('未能启动，请核对设备、项目标识和连接状态。')
        raise SystemExit(1)
    except Exception as exc:
        print('联调中断',type(exc).__name__,'请核对热点 IPv4、5080 端口、串口、设备授权与网络。')
        raise SystemExit(1)
