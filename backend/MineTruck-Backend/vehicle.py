"""同一辆车的多端读写。灯光状态始终取自上报，不能由下发参数覆盖。"""
import threading
import time

from domain import Problem, iso, now, parse_time

# command_name -> (物模型参数名, 回读属性名)
CONTROL_SPECS = {
    'enGin': ('engin', 'egnSt'),
    'ACon': ('AC', 'condiStr'),
    'Temp': ('degree', 'tempDegree'),
    'Fen': ('degree', 'fenDegree'),
}


class Vehicle:
    def __init__(self, gateway, journal, ttl=60):
        self.gateway, self.journal, self.ttl = gateway, journal, ttl
        self.command_lock = threading.Lock()
        self.read_lock = threading.RLock()
        self.last_good = {}
        self.cache = None
        self.cache_until = 0

    def read(self, force=False):
        with self.read_lock:
            if force or not self.cache or time.monotonic() >= self.cache_until:
                try:
                    self.cache = self.gateway.read()
                except Problem as e:
                    self.cache = {'online': None, 'properties': None, 'sample_time': None,
                                  'stage': None, **e.payload()}
                self.cache_until = time.monotonic() + self.gateway.cache_seconds
            snapshot = self.cache.copy()
            stamp = snapshot['sample_time']
            age = (now() - parse_time(stamp)).total_seconds() if stamp else None
            values = snapshot.get('properties') or {}
            if snapshot.get('error'):
                state = 'unavailable'
            elif snapshot['online'] is False:
                state = 'offline'
            elif age is None or not any(v is not None for v in values.values()):
                state = 'missing'
            elif age < -5:
                state = 'clock_error'
            elif age > self.ttl or (self.last_good and stamp < self.last_good['sample_time']):
                state = 'stale'
            else:
                state = 'fresh'
                self.last_good = {'sample_time': stamp, 'properties': values}
            if state != 'fresh':
                snapshot.update(properties=None, stage=None)
            return dict(snapshot, state=state, server_time=iso(), stale_after_s=self.ttl,
                        last_valid_time=snapshot.get('last_valid_time', self.last_good.get('sample_time')),
                        last_properties=snapshot.get('last_properties', self.last_good.get('properties')))

    def change_mock(self, body):
        if self.gateway.source != 'mock':
            raise Problem(404, 'mock_disabled', '云端模式不支持模拟操作。')
        if not self.command_lock.acquire(blocking=False):
            raise Problem(409, 'busy', '正在处理灯控，请稍后再调整模拟车。')
        try:
            self.gateway.configure(body, self.ttl)
            return self.read(force=True)
        finally:
            self.command_lock.release()

    @staticmethod
    def ensure_ready(sample):
        if sample.get('error'):
            raise Problem(503, sample['error'], sample['message'])
        if sample['state'] != 'fresh':
            raise Problem(409, sample['state'], '车辆离线或没有新鲜的车况，未下发命令。')
        if sample['properties']['lampSt'] is None:
            raise Problem(409, 'lamp_missing', '没有有效的 lampSt 回读，未下发命令。')

    @staticmethod
    def ensure_control_ready(sample, readback_key):
        if sample.get('error'):
            raise Problem(503, sample['error'], sample['message'])
        if sample['state'] != 'fresh':
            raise Problem(409, sample['state'], '车辆离线或没有新鲜的车况，未下发控制指令。')
        if sample['properties'].get(readback_key) is None:
            raise Problem(409, 'readback_missing', '没有有效的 ' + readback_key + ' 回读，未下发控制指令。')

    def control(self, request_id, command_name, target, client='legacy',
                device_alias=None, vehicle_alias=None):
        """下发 enGin/ACon/Temp/Fen，并等待晚于发令的新回读。"""
        if self.gateway.source != 'mock':
            raise Problem(403, 'simulation_only', '本版引擎和空调控制仅支持本机模拟。')
        spec = CONTROL_SPECS.get(command_name)
        if spec is None:
            raise Problem(400, 'invalid_command', '不支持的车辆控制命令。')
        param_name, readback_key = spec
        send_value = int(target) if command_name in ('Temp', 'Fen') else target
        if not self.command_lock.acquire(blocking=False):
            raise Problem(409, 'busy', '上一条控制还在等待回读。')
        try:
            sender = getattr(self.gateway, 'send_command', None)
            if sender is None:
                raise Problem(501, 'control_unsupported', '当前网关暂不支持引擎/空调控制。')
            previous = self.journal.begin_control(
                request_id, command_name, param_name, str(target), readback_key,
                client, device_alias, vehicle_alias, self.gateway.source)
            if previous:
                return previous, True
            current = {}
            try:
                current = self.read(force=True)
                self.ensure_control_ready(current, readback_key)
                baseline = current['sample_time']
                sent_at = iso()
                self.journal.mark_control(request_id, baseline_at=baseline, sent_at=sent_at)
                try:
                    sender(command_name, {param_name: send_value})
                except Problem as exc:
                    if exc.code == 'device_rejected':
                        self.journal.mark_control(request_id, accepted='1', accepted_at=iso(),
                                                  ack_at=iso(), ack_code='rejected')
                    elif exc.code in ('cloud_rejected','cloud_auth','cloud_target',
                                      'cloud_throttled','offline','simulator_unverified'):
                        self.journal.mark_control(request_id, accepted='0')
                    raise
                observed_at = iso()
                self.journal.mark_control(request_id, accepted='1', accepted_at=observed_at,
                                          ack_at=observed_at, ack_code='0')
                deadline = time.monotonic() + self.gateway.verify_seconds
                interval = 0.12 if self.gateway.source == 'mock' else 0.8
                while time.monotonic() < deadline:
                    time.sleep(min(interval, max(0, deadline - time.monotonic())))
                    if time.monotonic() >= deadline:
                        break
                    current = self.read(force=True)
                    if current.get('error'):
                        raise Problem(502, current['error'],
                                      '控制指令可能已执行，暂时无法回读，请查询车况。')
                    if not current['online']:
                        raise Problem(502, 'lost_connection', '下发后设备离线，结果未知。')
                    if (current['state'] == 'fresh' and current['sample_time'] > baseline
                            and current['sample_time'] > sent_at
                            and time.monotonic() <= deadline
                            and current['properties'].get(readback_key) == str(target)):
                        return self.journal.finish_control(request_id, current, readback_key), False
                raise Problem(504, 'readback_timeout',
                              '尚未读到更新且一致的引擎/空调状态，请先刷新车况。')
            except Problem as exc:
                return self.journal.finish_control(request_id, current, readback_key, exc), False
            except Exception:
                fault = Problem(500, 'unexpected', '控制处理异常，请先核对回读。')
                return self.journal.finish_control(request_id, current, readback_key, fault), False
        finally:
            self.command_lock.release()

    def light(self, request_id, target, client='legacy', device_alias=None, vehicle_alias=None):
        if not self.command_lock.acquire(blocking=False):
            raise Problem(409, 'busy', '上一条灯控还在等待回读。')
        try:
            previous = self.journal.begin(request_id, target, client, device_alias, vehicle_alias, self.gateway.source)
            if previous:
                return previous, True
            current = {}
            try:
                current = self.read(force=True)
                self.ensure_ready(current)
                baseline = current['sample_time']
                # 保留毫秒，不能把同秒且早于请求的回报判为成功。
                sent_at = iso()
                self.journal.mark(request_id, baseline_at=baseline, sent_at=sent_at)
                try:
                    self.gateway.send(target)
                except Problem as exc:
                    if exc.code == 'device_rejected':
                        self.journal.mark(request_id, accepted='1', accepted_at=iso(), ack_at=iso(), ack_code='rejected')
                    elif exc.code in ('cloud_rejected','cloud_auth','cloud_target','cloud_throttled','offline','simulator_unverified'):
                        self.journal.mark(request_id, accepted='0')
                    raise
                observed = iso()
                self.journal.mark(request_id, accepted='1', accepted_at=observed, ack_at=observed, ack_code='0')
                deadline = time.monotonic() + self.gateway.verify_seconds
                interval = 0.12 if self.gateway.source == 'mock' else 0.8
                while time.monotonic() < deadline:
                    time.sleep(min(interval, max(0,deadline-time.monotonic())))
                    if time.monotonic() >= deadline:
                        break
                    current = self.read(force=True)
                    if current.get('error'):
                        raise Problem(502, current['error'], '指令可能已执行，暂时无法回读，请查询车况。')
                    if not current['online']:
                        raise Problem(502, 'lost_connection', '下发后设备离线，结果未知。')
                    if (current['state'] == 'fresh' and current['sample_time'] > baseline
                            and current['sample_time'] > sent_at and time.monotonic() <= deadline
                            and current['properties']['lampSt'] == target):
                        return self.journal.finish(request_id, current), False
                raise Problem(504, 'readback_timeout', '尚未读到更新且一致的灯光状态，请先刷新车况。')
            except Problem as exc:
                return self.journal.finish(request_id, current, exc), False
            except Exception:
                fault = Problem(500, 'unexpected', '命令处理异常，请先核对回读。')
                return self.journal.finish(request_id, current, fault), False
        finally:
            self.command_lock.release()
