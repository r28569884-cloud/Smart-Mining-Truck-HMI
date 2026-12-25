"""在本机启动 Flask 只读监看及其专属的 MQTTS 模拟车。"""
import argparse
from collections import deque
import importlib.util
from pathlib import Path
import re
import tempfile
import threading
import webbrowser

from app import create_app
from domain import iso, parse_time, normalize, VEHICLE


class ShadowMonitor:
    source = 'device_shadow'
    cache_seconds = 0

    def __init__(self):
        self.lock = threading.Lock()
        self.online = False
        self.values = None
        self.stamp = None
        self.pending = None
        self.verified = 0
        self.issues = 0
        self.entries = deque(maxlen=100)
        self.phase = 'connecting'

    def observe(self, item):
        if item.get('node') != VEHICLE or item.get('source') != 'python_simulator':
            return
        kind = item.get('event')
        with self.lock:
            if kind == 'subscribed':
                self.online, self.phase = True, 'waiting'
                self.pending = None
            elif kind in ('stopped', 'failed'):
                self.online, self.phase = False, kind
                self.pending = None
            elif not self.online:
                return
            elif kind == 'report_puback':
                self.pending = (item['event_time'], normalize(item), item['trigger'])
                self.phase = 'checking'
            elif kind in ('shadow_unconfirmed','shadow_verified'):
                pending, self.pending = self.pending, None
                signature = (item.get('event_time'),normalize(item),item.get('trigger'))
                if (kind != 'shadow_verified' or not pending or signature != pending
                        or any(signature[1][k] is None for k in ('Temp','Humi','lampSt'))):
                    self.phase = 'unconfirmed'
                    self.issues += 1
                    return
                try:
                    stamp = iso(parse_time(signature[0]))
                except (ValueError, OverflowError):
                    self.phase = 'unconfirmed'
                    self.issues += 1
                    return
                if self.stamp and stamp <= self.stamp:
                    self.phase = 'unconfirmed'
                    self.issues += 1
                    return
                self.stamp, self.values = stamp, signature[1]
                self.verified += 1
                self.phase = 'verified'
                self.entries.appendleft(dict(seq=self.verified, sample_time=stamp, checked_at=item['time'],
                                             trigger=signature[2], **{k:self.values[k] for k in ('Temp','Humi','lampSt')}))

    def read(self):
        with self.lock:
            return dict(online=self.online, stage=None, sample_time=self.stamp,
                        properties=self.values if self.phase=='verified' else None,
                        last_valid_time=self.stamp, last_properties=self.values,
                        phase=self.phase, verified_count=self.verified, unconfirmed_count=self.issues)

    def history(self, limit):
        with self.lock:
            return list(self.entries)[:limit]


def simulator_module():
    path=Path(__file__).resolve().parent.parent/'MineTruck-IoTDA'/'simulator.py'
    if not path.is_file():
        raise SystemExit('请完整解压成员 2 云端联调包，确保两个工程目录并排放置。')
    spec=importlib.util.spec_from_file_location('truck_mqtt_simulator',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    from waitress import create_server
    p=argparse.ArgumentParser(description=__doc__)
    host=p.add_mutually_exclusive_group()
    host.add_argument('--host', help='北京四设备侧 MQTTS 域名')
    host.add_argument('--host-file',type=Path,help='本机保存的设备侧域名文本文件')
    p.add_argument('--key', type=Path, required=True, help='专用设备凭据的原始文件')
    p.add_argument('--log', type=Path, help='脱敏日志文件，可省略')
    p.add_argument('--seconds', type=int, default=600)
    p.add_argument('--interval', type=int, default=30)
    p.add_argument('--port', type=int, default=5082)
    p.add_argument('--open',action='store_true')
    p.add_argument('--stop-file',type=Path,help='停止模拟车，页面继续显示离线记录')
    args=p.parse_args()
    if args.host_file:
        try:
            args.host=args.host_file.read_text(encoding='utf-8-sig').strip()
        except (OSError, UnicodeError):
            p.error('本机域名文件不可读。')
    if not args.host:
        print('请确认只有这台模拟车使用目标设备身份，实板及其他模拟器均已断开。')
        args.host=input('输入华为云设备接入 MQTTS 域名，按回车连接（不含端口） ').strip()
    if not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.iotda-device\.cn-north-4\.myhuaweicloud\.com',
                        args.host.strip().lower()):
        p.error('设备侧域名无效，请到 IoTDA 接入信息核对 MQTTS 8883 的域名。')
    if not 30 <= args.seconds <= 3600 or not 15 <= args.interval <= 45 or not 1<=args.port<=65535:
        p.error('运行时间限定 30 到 3600 秒，周期限定 15 到 45 秒，请使用有效端口。')
    if args.log and (args.log.suffix.lower()!='.jsonl' or args.log.exists()):
        p.error('请使用新的 .jsonl 记录文件。')
    args.verify_shadow=True
    sim=simulator_module()
    monitor=ShadowMonitor()
    end=threading.Event()
    flag=args.stop_file
    class Stop:
        def exists(self):
            return end.is_set() or bool(flag and flag.exists())
    args.stop_file=Stop()

    def run_device():
        try:
            sim.run(args,observe=monitor.observe)
        except Exception as exc:
            monitor.observe(dict(node=VEHICLE,source='python_simulator',event='failed'))
            print('模拟车未正常连接或已中断，请检查设备凭据、域名和 8883 端口。',type(exc).__name__,flush=True)

    with tempfile.TemporaryDirectory() as tmp:
        app=create_app(gateway=monitor,db_path=Path(tmp)/'monitor.db')
        try:
            server=create_server(app,host='127.0.0.1',port=args.port,threads=4,max_request_body_size=16384)
        except OSError:
            p.error('端口被占用，请检查是否已启动过监看服务。')
        thread=threading.Thread(target=run_device,daemon=True)
        url=f'http://127.0.0.1:{server.effective_port}/'
        print(f'本机只读监看 {url}  模拟车将在 {args.seconds} 秒后断开。按 Ctrl+C 退出。',flush=True)
        thread.start()
        try:
            if args.open:
                webbrowser.open(url)
            server.run()
        finally:
            end.set()
            thread.join(15)


if __name__=='__main__':
    main()
