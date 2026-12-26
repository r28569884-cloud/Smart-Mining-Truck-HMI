"""Windows 3.12 launcher for the isolated course bench. No implicit cloud use."""
import argparse
import json
import logging
import os
from pathlib import Path
import secrets
import sys
import threading
import time

# Supports python -I for a predictable, local-only import path.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from waitress import create_server

from app import create_app
from bench_gateway import BenchGateway, connect_device
from bench_lamp import BenchLamp
import bench_setup as cfg
from board_codec import open_board
from domain import Problem, iso, now
from phone_adapter import make_front

STOP = cfg.HOME / 'stop.flag'
VERSION = '2.1.0'


class LabRun:
    def __init__(self, directory, stop_file):
        directory.mkdir(parents=True, exist_ok=True)
        self.log = directory / ('bench_' + now().strftime('%Y%m%d_%H%M%S_%f') + '.jsonl')
        self.started = self.last_phone = time.monotonic()
        self.file = stop_file
        self.before = self.mark()
        self.lock = threading.Lock()
        self.last = None

    def mark(self):
        try:
            return self.file.stat().st_mtime_ns
        except FileNotFoundError:
            return None

    def stopping(self):
        return (self.before != self.mark() or time.monotonic() - self.started >= 900
                or time.monotonic() - self.last_phone >= 300)

    def audit(self, kind, **params):
        allowed = {'http','seq','lamp','err','state','sample','rx','puback','n','speed','engine','online'}
        row = dict(at=iso(), kind=kind)
        row.update({k:v for k,v in params.items() if k in allowed})
        with self.lock:
            with self.log.open('a', encoding='utf8') as out:
                out.write(json.dumps(row,ensure_ascii=False) + '\n')
            if kind == 'phone':
                self.last_phone = time.monotonic()
                current = row.get('state'), row.get('lamp')
                if current != self.last:
                    self.last = current
                    print('手机读取', *current, row.get('sample') or '-', flush=True)
            elif kind not in ('shadow','report'):
                print(row['at'][11:19], kind, ' '.join(f'{k}={v}' for k,v in row.items()
                                                    if k not in ('at','kind')),flush=True)


class Services:
    """Real REST server and the paired Android listener share one app model."""
    def __init__(self, gateway, host, phone, db_path, audit, token=None):
        token = token or os.environ.get('MINE_API_TOKEN') or secrets.token_urlsafe(32)
        self.core = create_app(gateway=gateway, db_path=db_path, token=token, ttl=20)
        self.phone_app = make_front(self.core,host,phone,audit)
        self.host = host
        self.servers = []
        self.threads = []

    def start(self):
        for app,host,port in [(self.core,'127.0.0.1',5080),(self.phone_app,self.host,5082)]:
            server = create_server(app,host=host,port=port,threads=4,connection_limit=24,
                                   channel_timeout=20,max_request_header_size=8192,max_request_body_size=8192)
            self.servers.append(server)
            thread = threading.Thread(target=server.run,daemon=True)
            self.threads.append(thread)
            thread.start()
        print('已启动正式后台。手机选 HTTP 服务，地址 http://' + self.host + ':5082')
        print('车辆编号',self.core.extensions['scene'].vehicle,'，确认超时 25 秒。请先等手机在线。')
        print('会话最多 15 分钟，连续 5 分钟无手机读取也会退出。运行 06_stop 或按 Ctrl+C 结束。',flush=True)

    def failed(self):
        return any(not t.is_alive() for t in self.threads)

    def close(self):
        for server in reversed(self.servers):
            server.close()
        self.phone_app.extensions['phone_commands'].join(timeout=3)


def start(telemetry_only=False):
    settings = cfg.read_config()
    print('请先退出旧版 5082 服务和占用主板串口的其他程序。')
    if telemetry_only:
        print('车况展示模式。经真实华为云上报，禁用灯控，不占用教学 USB-CAN。')
    else:
        print('双向灯控模式。请先停止并退出老师的 CAN 仿真器。')
    print('仅在可信个人热点和隔离教学台架使用。紫色车电机电源和整排控制插头须断开。')
    print('蓝板只用 USB UART，白色跨板电源线绝缘。请等屏幕出现数值，起始车速 0、引擎关闭。')
    uart, can = cfg.drivers()
    if not uart:
        raise RuntimeError('没有识别到 CH340，请检查主板驱动和数据线。')
    if not telemetry_only and len(can) != 1:
        raise RuntimeError('需要唯一的课程 USB-CAN，请检查驱动和数据线。')
    lamp = None if telemetry_only else BenchLamp(can[0], cfg.choose_driver())
    pc, phone = cfg.network()
    port = input('选主板 USB UART（输入 COM 号，勿选语音板）  ').strip().upper()
    if port not in uart:
        raise ValueError('请选择实际检测到的主板串口。')
    print('主板', port, '教学 USB-CAN', '不使用' if telemetry_only else can[0], '车号', settings['vehicleId'])
    print('请核实以上接线和地址，确认允许本次' + ('车况上报。' if telemetry_only else '车况上报与车灯控制。'))
    choice = input('输入 1 连接手机，输入 2 另启用电脑本机联调页，其他输入取消  ').strip()
    if choice not in ('1', '2'):
        return 2
    token = None
    if choice == '2':
        from getpass import getpass
        token = getpass('为电脑网页自设一次性令牌，至少 24 位英文数字，勿使用云密钥（输入隐藏）  ')
        if not (24 <= len(token) <= 128 and token.isascii() and token.isalnum()):
            raise ValueError('请为本机网页使用 24 至 128 位英文字母或数字。')
        print('启动成功后在本机打开 http://127.0.0.1:5080/team ，输入刚设的令牌。')
    access = cfg.login(settings)
    if access is None:
        return 2
    reader,writer,key = access
    del access
    host = settings['host'].replace('.iotda-app.', '.iotda-device.')
    session = LabRun(cfg.HOME / 'logs',STOP)
    gateway = BenchGateway(reader,writer,lamp,session.audit,session.stopping)
    services = Services(gateway,pc,phone,cfg.HOME/'commands.sqlite3',session.audit,token)
    gateway.stopping = lambda: session.stopping() or services.failed()
    def connect():
        nonlocal key
        try:
            return connect_device(reader.device,host,key)
        finally:
            key = None
    try:
        session.audit('waiting_board')
        with open_board(port) as serial:
            gateway.run(serial,connect,services.start)
    finally:
        services.close()
        session.audit('closed')
        print('已结束。脱敏记录位于 %LOCALAPPDATA%\\MineTruckLab\\bench21\\logs')
    if services.threads and not session.stopping():
        raise RuntimeError('监听服务意外停止，请检查端口或本机网络。')
    return 0


def main():
    logging.disable(logging.CRITICAL)
    ap=argparse.ArgumentParser(description='智驭矿卡 · 实训台联调 ' + VERSION)
    ap.add_argument('action', choices=['setup','inventory','probe','start','stop','validate','telemetry'])
    action=ap.parse_args().action
    print('MineTruck-Backend', VERSION)
    if action=='setup':
        cfg.configure()
    elif action=='inventory':
        cfg.drivers()
        if cfg.DEFAULT_DLL.is_file():
            cfg.check_driver(cfg.DEFAULT_DLL)
            print('x64 教学库文件校验通过，未加载。')
        else:
            print('启动时请选择课程 driver/x64/ControlCAN.dll。')
        print('已配置项目标识。' if cfg.CONFIG.is_file() else '未配置项目标识，请先运行 03_setup。')
    elif action=='validate':
        cfg.read_config()
        print('本机配置格式通过，未连接网络。')
    elif action=='probe':
        if not cfg.login(cfg.read_config(),probe=True):
            return 2
        print('只读检查完成，未上报车况或下发命令。')
    elif action=='stop':
        STOP.parent.mkdir(parents=True,exist_ok=True)
        STOP.touch()
        print('已向当前用户的 2.1 台架服务请求停止。主窗口出现 closed 后方可重新启动。')
    else:
        return start(telemetry_only=action == 'telemetry')
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt,EOFError):
        print('已退出。')
        raise SystemExit(2)
    except Problem as exc:
        print('应用侧错误',exc.code,exc.message)
    except (ValueError,RuntimeError) as exc:
        # Only show known application errors, never paths, tokens or upstream response bodies.
        text = str(exc)
        if text and '\u4e00' <= text[0] <= '\u9fff' and len(text) < 110 and '\n' not in text:
            print('未启动或已退出。',text)
        else:
            print('请核对本机配置、课堂设备和网络。',type(exc).__name__)
    except Exception as exc:
        print('已停止，请检查本机配置、端口、实训板和网络。',type(exc).__name__)
    raise SystemExit(1)
