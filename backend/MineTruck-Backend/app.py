"""运石车 Flask 接口。默认在 127.0.0.1:5080 启动单车模拟服务。"""
import argparse
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
from pathlib import Path
import uuid
import webbrowser

from flask import Flask, request, send_from_directory
from werkzeug.exceptions import HTTPException
from domain import ID, LIGHTS, STAGES, TYPES, VEHICLE, Problem, parse_event, require
from cloud_config import cloud_gateway, read_only_probe
from gateways import MockGateway
from journal import Journal
from vehicle import Vehicle
from team_api import install_team

ROOT = Path(__file__).resolve().parent
API = '/api/v1'


def local_data():
    return Path(os.environ.get('LOCALAPPDATA') or (Path.home() / '.local' / 'share')) / 'MineTruckLab'


def create_app(*, gateway=None, db_path=None, token='', listen='127.0.0.1', ttl=60, origin='', team=None):
    gateway = gateway or MockGateway()
    observer = gateway.source == 'device_shadow'
    if observer and (listen != '127.0.0.1' or origin):
        raise ValueError('设备影子监看模式仅允许本机访问。')
    if (gateway.source not in ('mock','device_shadow') or listen != '127.0.0.1' or origin) and not token:
        raise ValueError('联网、跨域或云端模式必须设置 MINE_API_TOKEN。')
    if token and (len(token) < 24 or not token.isascii() or not token.isprintable() or ' ' in token):
        raise ValueError('MINE_API_TOKEN 至少 24 位非空格可见 ASCII 字符。')
    if origin and (not origin.startswith(('https://', 'http://')) or origin.endswith('/') or '*' in origin):
        raise ValueError('请配置精确的大屏来源，含协议和端口，不加末尾斜杠。')
    db_path = Path(db_path or local_data() / f'{gateway.source}.sqlite3')
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = Journal(db_path)
    car = Vehicle(gateway, store, ttl)
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=8192, TRUSTED_HOSTS=[listen, 'localhost', '127.0.0.1'])
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    app.extensions['vehicle'] = car
    meta = {'source': gateway.source, 'vehicle_id': VEHICLE}
    has_report = gateway.source == 'mock' and listen == '127.0.0.1' and not origin and not token
    if observer:
        meta['read_only'] = True
    if getattr(gateway, 'simulation_only', False):
        meta['simulation_only'] = True

    @app.before_request
    def secure():
        # 校验 Host，限制浏览器跨域和非 JSON 写入。云端凭据只在服务器内部使用。
        own = request.host_url.rstrip('/')
        supplied = request.headers.get('Origin')
        if supplied is not None and supplied not in (own, origin or None):
            raise Problem(403, 'origin_denied', '未允许该页面来源。')
        if request.method == 'OPTIONS':
            return '', 204
        if observer and request.method not in ('GET', 'HEAD'):
            raise Problem(405, 'read_only', '设备侧影子监看只允许读取，请在华为云控制台操作灯控。')
        if request.path.startswith('/api/') and request.path != API + '/health' and token:
            value = request.headers.get('Authorization', '')
            if not hmac.compare_digest(value.encode(), ('Bearer ' + token).encode()):
                raise Problem(401, 'unauthorized', '需要本组后台联调令牌。')
        if request.method == 'POST' and not request.is_json:
            raise Problem(415, 'json_required', '请使用 application/json。')

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers.setdefault('Content-Security-Policy',
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if origin and request.headers.get('Origin') == origin:
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Vary'] = 'Origin'
            response.headers['Access-Control-Allow-Headers'] = 'Authorization, Content-Type'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        return response

    @app.errorhandler(Problem)
    def invalid(error):
        if request.path.startswith(('/api/mine/', '/api/hmi/')):
            return {'accepted':False, **error.payload()}, error.http
        return {**meta, **error.payload()}, error.http

    @app.errorhandler(HTTPException)
    def malformed(error):
        return {**meta, 'error': f'http_{error.code}', 'message': {
            400:'请求或 JSON 格式错误。', 404:'接口不存在。', 405:'请求方法不支持。',
            413:'请求体超过 8 KiB。'}.get(error.code, '请求无效。')}, error.code

    @app.errorhandler(Exception)
    def unexpected(error):
        app.logger.error('请求异常 %s', type(error).__name__)
        return {**meta, 'error':'unexpected', 'message':'后台内部异常，请检查进程状态。'}, 500

    def body():
        data = request.get_json()
        require(isinstance(data, dict), '请求体须为 JSON 对象。')
        if data.get('vehicle_id') != meta['vehicle_id']:
            raise Problem(400, 'wrong_vehicle', '必须传入正确的 vehicle_id。')
        return data

    def number(key, default, low, high):
        raw = request.args.get(key)
        if raw is None:
            return default
        require(len(raw) <= 18 and raw.isascii() and raw.isdigit()
                and low <= int(raw) <= high, '查询参数超出范围。')
        return int(raw)

    @app.get('/')
    def home():
        return send_from_directory(ROOT / 'static', 'index.html')

    if has_report:
        # 本机演示允许查看纯模拟回读示例。仅放行随报告打包的样式。
        @app.get('/report')
        def history_report():
            page = (ROOT/'examples'/'demo-report.html').read_text(encoding='utf-8')
            style = page.split('<style>', 1)[1].split('</style>', 1)[0].encode('utf-8')
            digest = base64.b64encode(hashlib.sha256(style).digest()).decode('ascii')
            policy = (f"default-src 'none'; style-src 'sha256-{digest}'; base-uri 'none'; "
                      "frame-ancestors 'none'; form-action 'none'")
            return page, 200, {'Content-Security-Policy': policy}

    @app.get(API + '/health')
    def health():
        return {**meta, 'ok':True, 'auth_required':bool(token),
                'stages':STAGES, 'event_types':TYPES, 'stale_after_s':ttl,
                'has_report':has_report}

    @app.get(API + '/status')
    def status():
        state = car.read()
        if observer:
            return {**meta, **state, 'active_events':[], 'last_command':None}
        latest = store.commands(1)
        return {**meta, **state, 'active_events':store.events(active=True),
                'last_command':latest[0] if latest else None}, 503 if state.get('error') else 200

    @app.post(API + '/light')
    def light():
        data = body()
        require(set(data) <= {'vehicle_id','Light','request_id'}, '灯控只接受 Light 和请求标识。')
        require(data.get('Light') in LIGHTS, 'Light 只能是 ON 或 OFF。')
        rid = data.get('request_id', uuid.uuid4().hex)
        require(isinstance(rid, str) and ID.fullmatch(rid), 'request_id 格式错误。')
        record, replayed = car.light(rid, data['Light'])
        return {**meta, **record, 'replayed':replayed}, record['http_status'] or 202

    @app.get(API + '/commands')
    def commands():
        return {**meta, 'items': store.commands(number('limit', 20, 1, 100))}

    @app.get(API + '/observations')
    def observations():
        if not observer:
            raise Problem(404, 'not_monitoring', '仅在设备侧云端监看模式中可用。')
        return {**meta, 'items':gateway.history(number('limit',20,1,100))}

    @app.get(API + '/events')
    def events():
        status = request.args.get('status')
        after = number('after', None, 0, 10**18-1)
        require(status in (None, 'active') and not (after is not None and status),
                'status 只支持 active，不能和 after 同时使用。')
        items = store.events(active=bool(status), after=after, limit=number('limit', 50, 1, 100))
        return {**meta, 'items':items, 'cursor':max((i['seq'] for i in items), default=after or 0)}

    @app.post(API + '/events')
    def report():
        item, created = store.update_event(parse_event(body()))
        return {**meta, **item, 'replayed':not created}, 201 if created else 200

    @app.post(API + '/mock')
    def mock():
        return {**meta, **car.change_mock(body())}

    if not observer:
        install_team(app, car, store, gateway, team)
        meta['vehicle_id'] = app.extensions['team_identity']['deviceId']
        meta['team_version'] = '2.0'
    return app


def main():
    from waitress import create_server
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=5080)
    parser.add_argument('--listen', default='127.0.0.1', help='回环或本机局域网 IPv4')
    parser.add_argument('--cloud', type=Path, help='本机私有 IoTDA 配置文件，不指定则仅模拟')
    auth = parser.add_mutually_exclusive_group()
    auth.add_argument('--key-csv', type=Path, help='本机专用 IAM 用户的访问密钥 CSV 路径')
    auth.add_argument('--ask-iam', action='store_true', help='在交互终端输入临时 IAM Token')
    parser.add_argument('--probe', action='store_true', help='只查设备和影子后退出，无灯控、无监听')
    parser.add_argument('--open', action='store_true', help='启动后打开联调页')
    parser.add_argument('--ttl', type=int, default=60, help='车况有效秒数')
    parser.add_argument('--team', type=Path, help='三组联调公开参数 JSON，无密钥')
    parser.add_argument('--team-ui', action='store_true', help='打开三组联调台')
    args = parser.parse_args()
    if not args.cloud and (args.key_csv or args.ask_iam or args.probe):
        parser.error('应用侧检查或凭据参数必须和 --cloud 一起使用。')
    if not 1 <= args.port <= 65535 or not 5 <= args.ttl <= 3600:
        parser.error('端口或有效时长不合法。')
    try:
        ip = ipaddress.IPv4Address(args.listen)
    except ValueError:
        parser.error('请填写有效的本机 IPv4 地址。')
    if args.listen != '127.0.0.1' and not any(ip in ipaddress.ip_network(n) for n in
                                              ['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16']):
        parser.error('只允许 127.0.0.1 或本机私网地址。')
    token = os.getenv('MINE_API_TOKEN', '')
    origin = os.getenv('MINE_DASHBOARD_ORIGIN', '')
    logging.getLogger('huaweicloudsdkcore').setLevel(logging.CRITICAL)
    try:
        gateway = None
        if args.cloud:
            gateway = cloud_gateway(args.cloud, csv_path=args.key_csv, prompt_token=args.ask_iam)
            if args.probe:
                print(json.dumps(read_only_probe(gateway), ensure_ascii=False), flush=True)
                return
        team = json.loads(args.team.read_text('utf-8-sig')) if args.team else None
        app = create_app(gateway=gateway, listen=args.listen, token=token, ttl=args.ttl, origin=origin, team=team)
        server = create_server(app, host=args.listen, port=args.port, threads=8, max_request_body_size=16384)
    except ImportError:
        parser.error('云端模式请先安装 requirements-cloud.txt。')
    except Problem as exc:
        parser.error(f'云端查询失败 [{exc.code}] {exc.message}')
    except (OSError, json.JSONDecodeError, UnicodeError, EOFError):
        parser.error('请检查配置文件、数据库目录、监听地址和端口占用。')
    except ValueError as exc:
        parser.error(str(exc))
    url = f'http://{args.listen}:{args.port}/'
    print('华为云模式' if args.cloud else '模拟模式 · 无实车控制', url, flush=True)
    if args.team_ui:
        print('三组联调台',url+'team',flush=True)
    if args.open:
        webbrowser.open(url+'team' if args.team_ui else url)
    server.run()


if __name__ == '__main__':
    main()
