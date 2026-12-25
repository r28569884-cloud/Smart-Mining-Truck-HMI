"""本机专用的华为云联调入口。只允许控制随本进程一起启动的模拟车。"""
import argparse
import logging
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
import webbrowser

from waitress import create_server
from app import create_app
from cloud_config import cloud_gateway, read_only_probe
from domain import LIGHTS, Problem, VEHICLE, target_node
from monitor import ShadowMonitor, simulator_module


class SimulationGateway:
    source = 'iotda'
    cache_seconds = 5
    verify_seconds = 6
    simulation_only = True

    def __init__(self, cloud, local, finished):
        self.cloud, self.local, self.finished = cloud, local, finished
        self.public_device = getattr(cloud, 'public_device', None)
        self.public_vehicle = getattr(cloud, 'public_vehicle', None)
        if not isinstance(self.public_device, str):
            self.public_device = VEHICLE
        if not isinstance(self.public_vehicle, str):
            self.public_vehicle = 'TRUCK-01'

    def read(self):
        if self.finished.is_set():
            return dict(online=False, stage=None, properties=None, sample_time=None)
        return self.cloud.read()

    def send(self, target):
        if target not in LIGHTS:
            raise Problem(400, 'light_only', '仅允许开灯和关灯。')
        live = self.read()
        mine = self.local.read()
        if (not self.finished.is_set() and mine['online'] and mine['phase']=='verified'
                and live['online'] and mine['sample_time'] and mine['sample_time'] == live['sample_time']
                and mine['properties'] and live['properties']
                and all(mine['properties'].get(k) is not None
                        and live['properties'].get(k)==mine['properties'][k]
                        for k in ('Temp','Humi','lampSt'))):
            self.cloud.send(target)
            return
        raise Problem(409, 'simulator_unverified', '未匹配到本次模拟车的最新样本，请等待下一次回读。')


def run_demo(cloud, device_host, *, key=None, port=5081, seconds=600, launch=True, token=None):
    """在专用凭据、离线状态与样本来源均得到检查后才允许发令。"""
    if not 1<=port<=65535 or not 30<=seconds<=1200:
        raise ValueError('请检查端口及演示时长。')
    if launch and not sys.stdout.isatty():
        raise ValueError('请在本机可交互终端运行。')
    if not token:
        if not launch:
            raise ValueError('本机测试需要独立的联调令牌。')
        token=secrets.token_urlsafe(24)
    device_host=device_host.strip().lower()
    if (not cloud.device.endswith('_'+target_node()) or '.iotda-device.' not in device_host
            or 'https://'+device_host.replace('.iotda-device.','.iotda-app.')!=cloud.endpoint):
        raise ValueError('车端域名和应用侧域名必须对应同一实例。')
    sim=simulator_module()
    if sim.read_key(key)[0]!=cloud.device:
        raise ValueError('本机设备凭据与应用侧目标不匹配。')
    initial=read_only_probe(cloud)
    if initial['connection']!='OFFLINE':
        raise ValueError('云端设备尚未离线。为避免占用同一身份，已取消启动。')
    ended=threading.Event()
    monitor=ShadowMonitor()
    guarded=SimulationGateway(cloud,monitor,ended)

    class Stop:
        def exists(self):
            return ended.is_set()

    args=argparse.Namespace(host=device_host, key=key, seconds=seconds, interval=30,
                            verify_shadow=True,stop_file=Stop(),log=None)

    def simulate():
        try:
            sim.run(args,observe=monitor.observe)
        except Exception as e:
            print('模拟车已停止，请检查设备连接。',type(e).__name__,flush=True)
        finally:
            ended.set()

    with tempfile.TemporaryDirectory() as tmp:
        app=create_app(gateway=guarded,token=token,db_path=Path(tmp)/'classroom.db')
        server=create_server(app,host='127.0.0.1',port=port,threads=6,max_request_body_size=16384)
        device=threading.Thread(target=simulate,daemon=True)
        web=threading.Thread(target=server.run,daemon=True)
        try:
            device.start()
            until=time.monotonic()+32
            while not ended.wait(.2):
                if monitor.read()['phase']=='verified':
                    break
                if time.monotonic()>until:
                    raise ValueError('启动等待超时，未开放灯控。')
            if ended.is_set():
                raise ValueError('模拟车未能接入，未开放灯控。')
            web.start()
            url=f'http://127.0.0.1:{server.effective_port}/'
            print('本机模拟车已连入华为云。',url,flush=True)
            print('先开灯，等回读成功后再关灯。关灯后按 Ctrl+C 结束。',flush=True)
            print(f'最长运行 {seconds} 秒。模拟车停止后页面随之关闭服务。',flush=True)
            if launch:
                print('仅复制下一行本机临时令牌到联调台。不要录屏或分享令牌。')
                print(token,flush=True)
                webbrowser.open(url)
            while web.is_alive() and not ended.wait(.5):
                pass
        finally:
            ended.set()
            server.close()
            if web.is_alive():
                web.join(3)
            if device.is_alive():
                device.join(14)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cloud',type=Path,required=True)
    access=p.add_mutually_exclusive_group(required=True)
    access.add_argument('--key-csv',type=Path)
    access.add_argument('--ask-iam',action='store_true')
    p.add_argument('--host',required=True,help='设备侧 MQTTS 域名，不含端口')
    p.add_argument('--key',type=Path,required=True,help='模拟车设备密钥文件')
    p.add_argument('--port',type=int,default=5081)
    p.add_argument('--seconds',type=int,default=600)
    args=p.parse_args()
    logging.getLogger('huaweicloudsdkcore').setLevel(logging.CRITICAL)
    try:
        cloud=cloud_gateway(args.cloud,csv_path=args.key_csv,prompt_token=args.ask_iam)
        run_demo(cloud,args.host,key=args.key,port=args.port,seconds=args.seconds)
    except KeyboardInterrupt:
        pass
    except Problem as exc:
        p.error(exc.message)
    except (OSError,ValueError,ImportError,EOFError):
        p.error('请检查依赖、私有配置、授权、端口及模拟车是否已离线。')


if __name__=='__main__':
    main()
