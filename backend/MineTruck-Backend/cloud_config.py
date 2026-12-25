"""本机读取 IoTDA 应用配置。仅接受明确指定的文件，不扫描下载目录。"""
import csv
import getpass
import os
import json
from pathlib import Path
import sys

from domain import VEHICLE, iso
from gateways import HuaweiGateway

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1] if ROOT.parent.name == 'backend' else ROOT


def private_path(path):
    path = Path(path).expanduser().resolve()
    if path.is_relative_to(REPO):
        raise ValueError('请把云端配置与密钥文件保存在后台项目目录外。')
    if not path.is_file() or path.stat().st_size > 65536:
        raise ValueError('指定的本机配置文件不存在或过大。')
    return path


def dedicated_credentials(path):
    """只识别一个项目专用用户。异常中禁止拼接 CSV 内容或文件路径。"""
    path = private_path(path)
    if path.suffix.lower() != '.csv':
        raise ValueError('请指定为本项目 IAM 用户下载的 CSV 文件。')
    try:
        with path.open(encoding='utf-8-sig', newline='') as src:
            table = [[col.strip() for col in row] for row in csv.reader(src, strict=True)
                     if any(col.strip() for col in row)]
        if len(table) != 2 or len(table[0]) != len(table[1]):
            raise ValueError
        columns = [key.lower().replace(' ', '') for key in table[0]]
        if len(set(columns)) != len(columns):
            raise ValueError
        row = dict(zip(columns, table[1]))
        expected = os.environ.get('MINE_IAM_USER', '').strip()
        if not expected or row['username'] != expected:
            raise ValueError
        ak, sk = row['accesskeyid'], row['secretaccesskey']
        if any(not value or not value.isascii() or not value.isprintable() or ' ' in value
               for value in (ak, sk)):
            raise ValueError
    except (ValueError, UnicodeError, KeyError, csv.Error):
        raise ValueError('请在本机设置 MINE_IAM_USER，核对专用用户和单行 CSV 格式。') from None
    return {'ak': ak, 'sk': sk}


def cloud_gateway(config_path, *, csv_path=None, prompt_token=False):
    cfg = json.loads(private_path(config_path).read_text(encoding='utf-8-sig'))
    if not isinstance(cfg, dict) or any(not isinstance(v, str) for v in cfg.values()):
        raise ValueError('云端配置应为 JSON 对象，各项为字符串。')
    has_token = bool(cfg.get('iam_token'))
    has_key = any(cfg.get(k) for k in ('ak', 'sk', 'security_token'))
    if sum([has_token, has_key, bool(csv_path), prompt_token]) != 1:
        raise ValueError('请选择一种应用侧凭据。设备密钥不能用于后台。')
    if csv_path:
        cfg.update(dedicated_credentials(csv_path))
    elif prompt_token:
        if not sys.stdin.isatty():
            raise ValueError('请在本机交互终端中输入临时令牌。')
        cfg['iam_token'] = getpass.getpass('输入北京四项目的临时 IAM Token（输入时隐藏） ').strip()
        if not cfg['iam_token']:
            raise ValueError('未输入临时 IAM Token。')
    return HuaweiGateway(cfg)


def read_only_probe(gateway):
    """仅执行设备和影子的 GET。离线时不对外提供最后一次影子中的测量值。"""
    snapshot = gateway.read()
    return {'source': gateway.source, 'vehicle_id': VEHICLE, 'checked_at': iso(),
            'query_device': 'ok', 'query_shadow': 'ok', 'connection': snapshot['connection'],
            'reported_at': snapshot['sample_time'], 'commands_sent': 0}
