"""模拟网关与真实 IoTDA 应用侧网关。后者不使用设备 MQTT 私钥或浏览器会话。"""
from datetime import timedelta
from threading import RLock
import re
import time

from domain import SERVICE, STAGES, VEHICLE, target_node, Problem, iso, normalize, now, parse_time, require


class MockGateway:
    source = 'mock'
    cache_seconds = 0
    verify_seconds = 2.5

    def __init__(self, delay=0.65):
        self.lock = RLock()
        self.delay = delay
        self.online = True
        self.stage = STAGES[0]
        self.sample_time = now()
        self.values = dict(Temp=21, Humi=41, Lumi=6, carSpd=0, btrNum=75,
                           egnSt='OFF', lampSt='OFF', condiStr='OFF',
                           tempDegree='24', fenDegree='1')
        self.fault = 'normal'
        self.pending = None
        self.pending_control = None

    def _advance(self):
        if not self.online:
            return
        if self.pending and time.monotonic() >= self.pending[0]:
            self.values['lampSt'] = self.pending[1]
            self.pending = None
            self.sample_time = now()
        if self.pending_control and time.monotonic() >= self.pending_control[0]:
            key, value = self.pending_control[1], self.pending_control[2]
            self.values[key] = value
            self.pending_control = None
            self.sample_time = now()
        if self.fault not in ('stale','timeout') and (now() - self.sample_time).total_seconds() >= 10:
            self.sample_time = now()

    def read(self):
        with self.lock:
            self._advance()
            return dict(online=self.online, sample_time=iso(self.sample_time),
                        stage=self.stage, properties=normalize(self.values), mock_fault=self.fault)

    def send(self, target):
        with self.lock:
            if not self.online:
                raise Problem(409, 'offline', '模拟车已离线。')
            if self.fault == 'refuse':
                raise Problem(502, 'cloud_rejected', '模拟云端未受理，未向车端下发。')
            if self.fault == 'reject':
                raise Problem(502, 'device_rejected', '模拟设备拒绝了指令。')
            if self.fault == 'timeout':
                return  # 模拟命令已应答，但没有新的状态回读
            self.pending = (time.monotonic() + self.delay, target)

    def send_command(self, command_name, paras):
        spec = {'enGin': ('engin', 'egnSt', 'ON', 'OFF', None),
                'ACon': ('AC', 'condiStr', 'ON', 'OFF', None),
                'Temp': ('degree', 'tempDegree', None, None, (16, 30)),
                'Fen': ('degree', 'fenDegree', None, None, (0, 8))}.get(command_name)
        if spec is None:
            raise Problem(400, 'invalid_command', '不支持的车辆控制命令。')
        param_name, readback_key, low, high, span = spec
        require(set(paras) == {param_name}, '控制参数不匹配。')
        value = paras[param_name]
        if command_name in ('enGin', 'ACon'):
            require(value in ('ON', 'OFF'), '开关量只能是 ON 或 OFF。')
            stored = value
        else:
            require(type(value) is int and span[0] <= value <= span[1], '数值参数超出范围。')
            stored = str(value)
        with self.lock:
            if not self.online:
                raise Problem(409, 'offline', '模拟车已离线。')
            if self.fault == 'refuse':
                raise Problem(502, 'cloud_rejected', '模拟云端未受理，未向车端下发。')
            if self.fault == 'reject':
                raise Problem(502, 'device_rejected', '模拟设备拒绝了指令。')
            if self.fault == 'timeout':
                return
            self.pending_control = (time.monotonic() + self.delay, readback_key, stored)

    def configure(self, body, ttl):
        require(set(body) <= {'vehicle_id','online','stage','fault','Temp','Humi','carSpd'}
                and len(body) > 1, '请提供模拟车的有效配置项。')
        if 'online' in body:
            require(type(body['online']) is bool, 'online 必须是布尔值。')
        if 'stage' in body:
            require(body['stage'] in STAGES, '作业阶段不合法。')
        if 'fault' in body:
            require(body['fault'] in ('normal','timeout','reject','refuse','stale'), '模拟故障类型不合法。')
        for key in ('Temp', 'Humi'):
            if key in body:
                require(type(body[key]) is int and 0 <= body[key] <= 100, '温湿度需为 0 至 100 的整数。')
        if 'carSpd' in body:
            require(type(body['carSpd']) is int and 0 <= body['carSpd'] <= 300,
                    '模拟车速须为 0 至 300 的整数。')
        with self.lock:
            if 'carSpd' in body:
                require(body.get('online', self.online) and body.get('fault',self.fault) != 'stale',
                        '请先将模拟车恢复在线并刷新采样。')
            self.online = body.get('online', self.online)
            self.fault = body.get('fault', self.fault)
            self.stage = body.get('stage', self.stage)
            self.values.update({k: body[k] for k in ('Temp','Humi','carSpd') if k in body})
            self.pending = None
            self.pending_control = None
            if self.online:
                self.sample_time = now()
                if self.fault == 'stale':
                    self.sample_time -= timedelta(seconds=ttl+10)


def shadow_state(detail, shadow, device):
    """只读 reported，不把 desired 或查询服务器的时间当作车辆采样。"""
    if detail.get('device_id') != device or shadow.get('device_id') != device:
        raise Problem(502, 'device_mismatch', '云端设备标识不一致，已停止处理。')
    state = detail.get('status')
    if state not in ('ONLINE', 'OFFLINE', 'ABNORMAL', 'INACTIVE', 'FROZEN'):
        raise Problem(502, 'unknown_connection', '云端没有返回可识别的连接状态。')
    service = next((s for s in shadow.get('shadow') or [] if s.get('service_id') == SERVICE), {})
    reported = service.get('reported') or {}
    props = reported.get('properties') or {}
    if not isinstance(props, dict):
        raise Problem(502, 'bad_shadow', '设备影子格式异常。')
    try:
        stamp = iso(parse_time(reported.get('event_time')))
    except (ValueError, OverflowError):
        stamp = None
    return dict(online=state == 'ONLINE', connection=state, stage=None, sample_time=stamp,
                properties=normalize(props))


def check_response(reply):
    resp = reply.get('response')
    if reply.get('error_code') not in (None, '', '0', 0) or not isinstance(resp, dict):
        raise Problem(502, 'command_failed', '云端未返回有效的设备应答，请检查命令记录。')
    code = resp.get('result_code')
    if type(code) not in (int, str) or code not in (0, '0'):
        raise Problem(502, 'device_rejected', '设备应答未明确成功，不能确认执行。')


def upstream_problem(status):
    if status in (401, 403):
        return Problem(502, 'cloud_auth', '应用侧凭据无效、过期或没有相应权限。')
    if status == 404:
        return Problem(502, 'cloud_target', '请核对项目、实例与设备 ID。')
    if status == 429:
        return Problem(503, 'cloud_throttled', '云端限流，请稍后重试。')
    if status in (408,504):
        return Problem(504, 'cloud_timeout', '云端请求超时，请先查询状态，避免重复下发。')
    return Problem(502, 'cloud_error', '无法完成华为云请求，请检查应用侧配置与网络。')


class HuaweiGateway:
    source = 'iotda'
    cache_seconds = 10
    verify_seconds = 6

    def __init__(self, cfg):
        import requests
        from huaweicloudsdkcore.auth.credentials import BasicCredentials, DerivedCredentials
        from huaweicloudsdkcore.http.http_config import HttpConfig
        from huaweicloudsdkcore.region.region import Region
        from huaweicloudsdkiotda.v5 import IoTDAClient

        self.device = cfg.get('device_id', '')
        # 客户端只见同一设备的公开别名。真实设备 ID 始终只在服务端读取。
        self.public_device = cfg.get('deviceAlias', VEHICLE)
        self.public_vehicle = cfg.get('vehicleId', 'TRUCK-01')
        if self.public_device == self.device or self.device in self.public_device or self.device in self.public_vehicle:
            raise ValueError('请配置与云端完整标识不同的脱敏别名。')
        self.instance = cfg.get('instance_id', '')
        self.project = cfg.get('project_id', '')
        host = cfg.get('host', '').strip().lower()
        if not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.iotda-app\.cn-north-4\.myhuaweicloud\.com', host):
            raise ValueError('host 需为北京四应用侧 HTTPS 域名，不能带协议、路径或端口。')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,110}_' + re.escape(target_node()), self.device):
            raise ValueError('device_id 需与本机指定的设备标识码匹配。')
        if not re.fullmatch(r'[a-fA-F0-9]{32}', self.project):
            raise ValueError('project_id 应为北京四的 32 位项目 ID。')
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', self.instance):
            raise ValueError('请填写实例 ID。')
        self.endpoint = 'https://' + host
        self.token = cfg.get('iam_token')
        self.api_root = f'{self.endpoint}/v5/iot/{self.project}/devices/{self.device}'
        self.lock = RLock()
        if self.token:
            self.session = requests.Session()
            self.session.trust_env = False  # 不读 .netrc 或环境代理
            self.session.headers.update({'X-Auth-Token': self.token, 'Instance-Id': self.instance})
        else:
            if not cfg.get('ak') or not cfg.get('sk'):
                raise ValueError('请通过本机私有配置提供项目级 IAM Token 或受限 AK/SK。')
            auth = BasicCredentials(cfg['ak'], cfg['sk'], self.project)
            auth.with_derived_predicate(DerivedCredentials.get_default_derived_predicate())
            if cfg.get('security_token'):
                auth.with_security_token(cfg['security_token'])
            def build(timeout):
                return (IoTDAClient.new_builder().with_credentials(auth)
                        .with_region(Region('cn-north-4', self.endpoint))
                        .with_http_config(HttpConfig(timeout=(3,timeout), retry_times=0,
                                                    allow_redirects=False)).build())
            self.query_client = build(5)
            self.command_client = build(23)

    def _call(self, action, body=None):
        import requests
        from huaweicloudsdkcore.exceptions import exceptions as errors
        from huaweicloudsdkiotda.v5 import (ShowDeviceRequest, ShowDeviceShadowRequest,
                                            CreateCommandRequest, DeviceCommandRequest)
        try:
            if self.token:
                uri = self.api_root + {'detail': '', 'shadow': '/shadow', 'send': '/commands'}[action]
                res = self.session.request('POST' if body else 'GET', uri, json=body,
                                           timeout=(3, 23 if body else 5), allow_redirects=False)
                if res.status_code != 200:
                    raise upstream_problem(res.status_code)
                return res.json()
            kwargs = dict(device_id=self.device, instance_id=self.instance)
            if action == 'detail':
                return self.query_client.show_device(ShowDeviceRequest(**kwargs)).to_json_object()
            if action == 'shadow':
                return self.query_client.show_device_shadow(ShowDeviceShadowRequest(**kwargs)).to_json_object()
            request = CreateCommandRequest(**kwargs, body=DeviceCommandRequest(**body))
            return self.command_client.create_command(request).to_json_object()
        except Problem:
            raise
        except (requests.Timeout, errors.RequestTimeoutException, errors.CallTimeoutException):
            raise upstream_problem(504) from None
        except errors.ServiceResponseException as exc:
            raise upstream_problem(exc.status_code) from None
        except (errors.SdkException, requests.RequestException, ValueError, OSError):
            raise upstream_problem(502) from None

    def read(self):
        with self.lock:
            try:
                return shadow_state(self._call('detail'), self._call('shadow'), self.device)
            except (AttributeError, TypeError, KeyError):
                raise Problem(502, 'bad_shadow', '云端数据结构异常。') from None

    def send(self, target):
        body = {'service_id': SERVICE, 'command_name': 'Light', 'paras': {'Light': target}}
        with self.lock:
            response = self._call('send', body)
            if not isinstance(response, dict):
                raise upstream_problem(502)
            check_response(response)
