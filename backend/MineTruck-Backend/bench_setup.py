"""Local Windows settings. Credentials never enter the JSON or the release tree."""
import ipaddress
import json
import os
from pathlib import Path
import re
import socket

from app import local_data
from bench_lamp import check_driver
from cloud_config import private_path, dedicated_credentials
from gateways import HuaweiGateway
from board_codec import unique

ROOT = Path(__file__).resolve().parent
HOME = local_data() / 'bench21'
CONFIG = HOME / 'bench.local.json'
DEFAULT_DLL = ROOT.parents[1] / '00_tools' / 'driver' / 'x64' / 'ControlCAN.dll'
FIELDS = {
    'host': 'IoTDA 应用接入域名（不含 https:// 和端口）',
    'instance_id': 'IoTDA 实例 ID',
    'project_id': '北京四项目 ID（32 位）',
    'device_id': '设备 ID（完整值，含下划线）',
    'node': '设备标识码（注册时填写的节点名）',
    'iam_user': '项目专用 IAM 用户名（仅核对 CSV）',
    'vehicleId': '安卓车辆编号',
    'deviceAlias': '后台公开设备别名（不要填完整设备 ID）',
}


def validate(cfg):
    if not isinstance(cfg, dict) or set(cfg) != set(FIELDS):
        raise ValueError('配置字段不符合空模板，请勿加入密码、密钥等字段。')
    if any(not isinstance(x, str) or not x.strip() for x in cfg.values()):
        raise ValueError('请完整填写所有配置字段。')
    if not re.fullmatch(r'[a-z0-9-]+\.st1\.iotda-app\.cn-north-4\.myhuaweicloud\.com', cfg['host']):
        raise ValueError('仅支持本次验证的北京四 st1 应用接入域名。')
    if not re.fullmatch(r'[a-fA-F0-9]{32}', cfg['project_id']):
        raise ValueError('请核对项目 ID。')
    for k in ('instance_id','node','vehicleId','deviceAlias'):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', cfg[k]):
            raise ValueError('请核对字段 ' + k)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,110}_' + re.escape(cfg['node']), cfg['device_id']):
        raise ValueError('设备 ID 和设备标识码不对应。')
    if any(cfg['device_id'] in cfg[k] for k in ('vehicleId', 'deviceAlias')):
        raise ValueError('公开车号与别名不能包含完整设备 ID。')
    if not re.fullmatch(r'[a-zA-Z0-9_.@-]{1,64}', cfg['iam_user']):
        raise ValueError('请核对项目专用 IAM 用户名。')
    return cfg


def read_config(path=CONFIG):
    if not Path(path).is_file():
        raise ValueError('尚未完成本机配置，请先运行 03_setup。')
    path = private_path(path)
    try:
        cfg = json.loads(path.read_text('utf-8-sig'), object_pairs_hook=unique)
    except (ValueError, OSError, RecursionError):
        raise ValueError('配置文件格式错误，请重新配置。') from None
    return validate(cfg)


def configure(*, config=CONFIG, alias="LAB-TRUCK-01", hint="下一步可运行 04 检查或 05 联调。"):
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
    root = tk.Tk()
    root.title('智驭矿卡  |  本机接入配置')
    box = ttk.Frame(root, padding=20)
    box.pack()
    ttk.Label(box, text='成员 2  ·  华为云实训台', font=('Microsoft YaHei UI', 15, 'bold')).grid(
        row=0, column=0, columnspan=2, sticky='w')
    ttk.Label(box, text='只填写项目标识。密钥在启动时单独输入，不保存在这里。').grid(
        row=1, column=0, columnspan=2, pady=(5, 15), sticky='w')
    values = {}
    for row, (name, label) in enumerate(FIELDS.items(), start=2):
        ttk.Label(box, text=label).grid(row=row, column=0, padx=(0, 16), pady=6, sticky='w')
        var = tk.StringVar()
        values[name] = var
        ttk.Entry(box, textvariable=var, width=48).grid(row=row, column=1, sticky='ew')
    values['vehicleId'].set('TRUCK-01')
    values['deviceAlias'].set(alias)
    def fill(data):
        for field, value in data.items():
            values[field].set(value)
    if config.is_file():
        try:
            fill(read_config(config))
        except ValueError:
            messagebox.showwarning('本机配置', '上次配置无法使用，请重新填写。', parent=root)
    def load_ids():
        path = filedialog.askopenfilename(parent=root, title='选择不含密钥的项目 JSON',
                                          filetypes=[('项目 JSON', '*.json')])
        if not path:
            return
        try:
            f = Path(path)
            if f.stat().st_size > 16384:
                raise ValueError()
            ids = json.loads(f.read_text('utf-8-sig'), object_pairs_hook=unique)
            if not isinstance(ids, dict) or not set(ids) <= set(FIELDS) or any(
                    not isinstance(x, str) for x in ids.values()):
                raise ValueError()
            fill(ids)
        except (ValueError, OSError, RecursionError):
            messagebox.showerror('未导入', '只接收本项目的无密钥配置模板或旧版六字段 JSON。', parent=root)
    def save():
        try:
            data = validate({k:v.get().strip() for k,v in values.items()})
            config.parent.mkdir(parents=True, exist_ok=True)
            temp = config.with_suffix('.tmp')
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
            temp.replace(config)
        except (ValueError,OSError) as exc:
            return messagebox.showerror('未保存', str(exc) if isinstance(exc,ValueError)
                                        else '无法写入本机设置。', parent=root)
        messagebox.showinfo('已保存', '标识已保存在本机用户目录。' + hint, parent=root)
        root.destroy()
    ttk.Button(box, text='导入无密钥 JSON…', command=load_ids).grid(row=11,column=0,pady=(18,0),sticky='w')
    ttk.Button(box, text='保存到本机', command=save).grid(row=11,column=1,pady=(18,0),sticky='e')
    root.mainloop()


def local_clients(cfg, csv_path):
    validate(cfg)
    os.environ['MINE_DEVICE_NODE'] = cfg['node']
    os.environ['MINE_IAM_USER'] = cfg['iam_user']
    auth = {k:v for k,v in cfg.items() if k not in ('node','iam_user')}
    auth.update(dedicated_credentials(csv_path))
    return HuaweiGateway(auth), HuaweiGateway(auth)


def login(cfg, probe=False, *, shadow_only=False):
    import tkinter as tk
    from tkinter import filedialog, simpledialog
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost',True)
    try:
        path = filedialog.askopenfilename(parent=root,title='只选本机专用 IAM 用户 CSV，勿上传或截图',
                                          filetypes=[('项目凭据', '*.csv')])
        if not path:
            return None
        reader, writer = local_clients(cfg, path)
        snap = reader.read()
        print('应用侧查询成功。设备状态', snap['connection'], '最近采样', snap.get('sample_time') or '暂无')
        if probe:
            return True
        if shadow_only:
            return reader
        if snap['connection'] != 'OFFLINE':
            raise RuntimeError('设备不是离线状态。请核实其他实板和模拟器已退出，不抢占同一设备。')
        key = simpledialog.askstring('设备侧授权', '请输入当前设备已保存的辅密钥。仅本次运行使用。'
                '\n不要填写账号密码、IAM 访问密钥或验证码。', show='*', parent=root)
        if not key:
            return None
        if not re.fullmatch(r'[!-~]{8,128}',key.strip()) or key.strip()==reader.device:
            raise ValueError('设备密钥格式不正确。')
        return reader, writer, key.strip()
    finally:
        root.destroy()


def drivers():
    from serial.tools.list_ports import comports
    found = list(comports())
    uart = [p.device.upper() for p in found if 'CH340' in (p.description or '').upper()]
    can = [p.device.upper() for p in found if (p.vid, p.pid)==(0x2e3c,0x5750)]
    print('主板及语音板 CH340 候选', ', '.join(uart) or '未识别')
    print('教学 USB-CAN', ', '.join(can) or '未识别')
    return uart, can


def choose_driver():
    if DEFAULT_DLL.is_file():
        return check_driver(DEFAULT_DLL)
    from tkinter import Tk, filedialog
    ui = Tk()
    ui.withdraw()
    ui.attributes('-topmost',True)
    try:
        path = filedialog.askopenfilename(parent=ui,title='选择课程 CAN_V2_1216 的 driver/x64/ControlCAN.dll',
                                          filetypes=[('教学 USB-CAN', 'ControlCAN.dll')])
        if not path:
            raise RuntimeError('未选择教学 USB-CAN 库。')
        return check_driver(path)
    finally:
        ui.destroy()


def check_ports(pc):
    for host, port in [('127.0.0.1',5080), (pc,5082)]:
        with socket.socket() as sock:
            try:
                sock.bind((host,port))
            except OSError:
                raise RuntimeError(f'无法绑定 {host} 的 {port} 端口，请核对电脑 IP 和旧服务。') from None


def network():
    from phone_adapter import private_pair
    try:
        ips = {addr for addr in socket.gethostbyname_ex(socket.gethostname())[2]
               if ipaddress.IPv4Address(addr).is_private and not addr.startswith(('127.', '169.254.'))}
        print('本机地址候选', ', '.join(sorted(ips)) or '请通过 ipconfig 查看')
    except OSError:
        pass
    pc = input('本机当前 Wi-Fi IPv4 地址  ').strip()
    phone = input('安卓车机当前 Wi-Fi IPv4 地址  ').strip()
    private_pair(pc,phone)
    check_ports(pc)
    return pc,phone
