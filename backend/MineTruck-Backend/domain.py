"""单车协议。车端物模型保留原大小写，外围字段是组内约定。"""
from datetime import datetime, timedelta, timezone
import math
import os
import re

TZ = timezone(timedelta(hours=8))
SERVICE = 'SmartCockpit'
# 旧版 HTTP 接口与日志使用固定公开别名，真实节点仅在本机校验。
VEHICLE = 'DEMO-DEVICE-01'


def target_node():
    node = os.environ.get('MINE_DEVICE_NODE', VEHICLE)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', node):
        raise ValueError('请核对本机 MINE_DEVICE_NODE。')
    return node


STAGES = ('采场装载', '重载运输', '破碎站卸料', '空载返回')
OUTSIDE = ('行人接近', '摩托车接近', '自行车接近', '野兽接近')
INSIDE = ('疲劳驾驶', '遗忘物品')
TYPES = OUTSIDE + INSIDE
INT_MAX = {'Temp': 100, 'Humi': 100, 'Lumi': 5000, 'carSpd': 300,
           'btrNum': 100, 'elecST': 60}
LIGHTS = ('ON', 'OFF')
ID = re.compile(r'[A-Za-z0-9_-]{1,64}')


class Problem(Exception):
    def __init__(self, http, code, message):
        super().__init__(message)
        self.http = http
        self.code = code
        self.message = message

    def payload(self):
        return {'error': self.code, 'message': self.message}


def require(condition, message):
    if not condition:
        raise Problem(400, 'invalid_request', message)


def now():
    return datetime.now(TZ)


def iso(dt=None):
    return (dt or now()).astimezone(TZ).isoformat(timespec='milliseconds')


def parse_time(raw):
    if not isinstance(raw, str):
        raise ValueError
    if re.fullmatch(r'\d{8}T\d{6}Z', raw):
        return datetime.strptime(raw, '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc).astimezone(TZ)
    if not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)', raw):
        raise ValueError
    return datetime.fromisoformat(raw.replace('Z', '+00:00')).astimezone(TZ)


def normalize(raw):
    """只暴露已约定的遥测字段。空字符串、越界数和布尔值不当作 0。"""
    result = {}
    for key, maximum in INT_MAX.items():
        value = raw.get(key)
        if isinstance(value, str) and re.fullmatch(r'[0-9]{1,6}', value.strip()):
            value = int(value)
        result[key] = value if type(value) is int and 0 <= value <= maximum else None
    if 'egnSt' in raw:
        result['egnSt'] = raw['egnSt'] if raw['egnSt'] in LIGHTS else None
    value = raw.get('lampSt')  # LampST 是另一个属性，禁止用它兜底
    result['lampSt'] = value if value in LIGHTS else None
    if 'condiStr' in raw:
        result['condiStr'] = raw['condiStr'] if raw['condiStr'] in LIGHTS else None
    for key in ('tempDegree', 'fenDegree'):
        if key in raw:
            value = raw.get(key)
            if isinstance(value, str) and re.fullmatch(r'[0-9]{1,3}', value.strip()):
                result[key] = value.strip()
            else:
                result[key] = str(value) if type(value) is int and 0 <= value <= 999 else None
    return result


def parse_event(body):
    require(set(body) <= {'vehicle_id', 'event_id', 'event_time', 'type', 'status',
                          'estimated_distance_m'}, '只接收事件元数据，请勿上传图片或未约定字段。')
    ident = body.get('event_id')
    require(isinstance(ident, str) and ID.fullmatch(ident), 'event_id 需为 1 至 64 位字母、数字、横线或下划线。')
    kind, status = body.get('type'), body.get('status')
    require(kind in TYPES, '预警类型不在本组约定的六类中。')
    require(status in ('active', 'cleared'), 'status 需为 active 或 cleared。')
    try:
        timestamp = parse_time(body['event_time'])
        require(timestamp <= now() + timedelta(seconds=60), '事件时间超前超过 60 秒，请校时。')
    except (KeyError, ValueError, OverflowError):
        raise Problem(400, 'invalid_time', '请提供带时区的 ISO 8601 事件时间。') from None
    distance = body.get('estimated_distance_m')
    if distance is not None:
        require(kind in OUTSIDE and status == 'active', '车内事件或解除事件的距离须为空。')
        require(type(distance) in (int, float) and 0 <= distance <= 100000 and math.isfinite(distance),
                '距离须为非负有限数，单位为米。')
    return dict(event_id=ident, event_time=iso(timestamp), type=kind, status=status,
                estimated_distance_m=distance)
