"""Shared gateway for the teaching bench and the member 2 Vehicle / Journal.

Only the main loop can touch the lamp adapter. An HTTP request alone, an
unpaired MQTT message, or a stale shadow cannot change its state.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import ssl
import threading
import time

import paho.mqtt.client as mqtt

import board_codec as codec
from domain import Problem, SERVICE, now, parse_time


DIAG = re.compile(rb'\[DIAG\]\s+can72a=\d+\s+canRx=(\d{1,10})\b')
RID = re.compile(r'[a-zA-Z0-9_-]{1,128}')
LIGHTS = ('ON', 'OFF')


def stationary(p):
    return bool(p and p.get('egnSt') == 'OFF' and type(p.get('carSpd')) is int
                and p['carSpd'] == 0 and p.get('lampSt') in LIGHTS)


def command_value(payload):
    if len(payload) > 2048:
        return None
    try:
        data = json.loads(payload.decode('utf8'), object_pairs_hook=codec.unique)
        if (isinstance(data, dict) and data.get('service_id') == SERVICE
                and data.get('command_name') == 'Light'):
            for value in LIGHTS:
                if data.get('paras') == {'Light': value}:
                    return value
    except (ValueError, TypeError, RecursionError):
        pass
    return None


def connect_device(device, host, key):
    # Match the already validated IoTDA client. No secret in files or arguments.
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d%H')
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=device + '_0_1_' + stamp,
                         protocol=mqtt.MQTTv311, clean_session=True, reconnect_on_failure=False)
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    client.tls_set_context(context)
    client.username_pw_set(device, hmac.new(stamp.encode(), key.encode('utf8'), hashlib.sha256).hexdigest())
    codes = []
    client.on_connect = lambda _c, _u, _f, code, _p: codes.append(code)
    client.connect_timeout = 9
    try:
        if client.connect(host, 8883, keepalive=60) != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError()
        until = time.monotonic() + 12
        while not codes and time.monotonic() < until:
            if client.loop(timeout=.3) != mqtt.MQTT_ERR_SUCCESS:
                break
        if not codes or codes[0].is_failure:
            raise ConnectionError()
        return client
    except Exception:
        client.disconnect()
        raise RuntimeError('设备接入失败。请核对设备密钥、电脑时间、网络和设备接入地址。') from None


@dataclass
class Pending:
    seq: int
    target: str
    baseline: str
    rx: int
    start: float
    phase: str = 'sending'
    rid: str = ''


class BenchGateway:
    source = 'iotda'
    cache_seconds = 0       # The poller already caches the real reported shadow.
    verify_seconds = 10

    def __init__(self, reader, writer, lamp, audit, stopping=None):
        if (reader is writer or reader.source != 'iotda' or writer.source != 'iotda'
                or reader.device != writer.device or reader.public_vehicle != writer.public_vehicle
                or reader.public_device != writer.public_device):
            raise ValueError('应用侧读写必须使用同一台设备的独立客户端。')
        self.reader, self.writer = reader, writer
        self.device, self.public_vehicle = reader.device, reader.public_vehicle
        self.public_device = reader.public_device
        self.base = '$oc/devices/' + self.device + '/sys/'
        self.lamp, self.audit = lamp, audit
        self.telemetry_only = lamp is None
        self.lock = threading.RLock()
        self.closed, self.wake = threading.Event(), threading.Event()
        self.stopping = stopping or self.closed.is_set
        self.props, self.rx, self.frame_at, self.stable = None, None, 0, 0
        self.shadow, self.errors, self.net = None, 0, False
        self.client, self.job = None, None
        self.seen = set()
        self.count, self.last_lamp, self.last_pub = 0, None, 0
        self.poller = None

    def read(self):
        with self.lock:
            if self.errors >= 3:
                raise Problem(503, 'cloud_unavailable', '读取华为云失败，暂停操作。')
            data = dict(self.shadow or {})
            if (not self.net or time.monotonic() - self.frame_at > 9
                    or not data.get('online') or self.closed.is_set()):
                return dict(online=False, stage=None, sample_time=None, properties=None)
            return data

    def _poll(self):
        while not self.closed.is_set():
            self.wake.clear()
            try:
                data = self.reader.read()
                with self.lock:
                    self.shadow = data
                    self.errors = 0
                    self.audit('shadow', sample=data.get('sample_time'),
                               lamp=(data.get('properties') or {}).get('lampSt'), online=data.get('online'))
            except Exception as exc:
                with self.lock:
                    self.errors += 1
                    self.audit('read_error', err=getattr(exc, 'code', type(exc).__name__))
            self.wake.wait(1.5 if self.job else 7)

    def preflight(self, target):
        with self.lock:
            if self.telemetry_only:
                raise Problem(403, 'telemetry_only', '当前只上报车况。控灯请先退出仿真器并切换到 05。')
            if target not in LIGHTS:
                raise Problem(400, 'invalid_light', '仅允许开关车灯。')
            if self.job or self.count >= 40:
                raise Problem(409, 'busy', '有指令待完成或本次操作已达上限。')
            cloud = self.read()
            try:
                age = (now() - parse_time(cloud.get('sample_time'))).total_seconds()
            except (TypeError, ValueError, OverflowError):
                age = 999
            if (self.stopping() or self.closed.is_set() or self.errors or not -2 <= age <= 20
                    or not cloud['online'] or not stationary(cloud['properties'])
                    or not stationary(self.props) or self.stable < 2 or self.rx is None
                    or time.monotonic() - self.frame_at > 4):
                raise Problem(409, 'offline', '请核对车速为零、引擎关闭、CAN 未被占用且实板在线。')
            original = self.props['lampSt']
            if original != cloud['properties']['lampSt']:
                raise Problem(409, 'stale', '板端与云端暂不同步，请等待更新。')
            if original == target:
                raise Problem(409, 'already_set', '当前已是目标灯态。')

    def send(self, target):
        # Vehicle.light holds the shared command lock and journals this flow.
        # Do not hold self.lock across the blocking cloud call: the MQTT loop
        # must validate the command and respond from another thread.
        with self.lock:
            self.preflight(target)
            self.count += 1
            job = Pending(self.count, target, self.props['lampSt'], self.rx, time.monotonic())
            self.job = job
            self.audit('queued', seq=job.seq, lamp=target)
        try:
            self.writer.send(target)
            with self.lock:
                if job.phase != 'reported':
                    raise Problem(502, 'device_rejected', '未核实本机主板的新回报。')
                self.audit('cloud_ack', seq=job.seq, lamp=target)
                self.wake.set()
        finally:
            with self.lock:
                if self.job is job:
                    self.job = None

    def bind(self, client):
        self.client = client
        if self.telemetry_only:
            # This mode never subscribes to commands and never opens USB-CAN.
            self.net = True
            self.audit('telemetry_only')
            return
        def ready(_c, _u, _mid, codes, _props):
            self.net = bool(codes) and all(not code.is_failure for code in codes)
        client.on_subscribe = ready
        client.on_message = self.incoming
        if client.subscribe(self.base + 'commands/#', 1)[0] != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError()
        until = time.monotonic() + 8
        while not self.net and time.monotonic() < until:
            if client.loop(timeout=.3) != mqtt.MQTT_ERR_SUCCESS:
                break
        if not self.net:
            raise RuntimeError('命令订阅未通过，请检查网络和设备端配置。')
        self.audit('subscribed')

    def incoming(self, _c, _u, msg):
        if self.telemetry_only:
            return
        prefix = self.base + 'commands/request_id='
        if msg.retain or not msg.topic.startswith(prefix):
            return
        rid = msg.topic[len(prefix):]
        if not RID.fullmatch(rid):
            return
        value = command_value(msg.payload)
        with self.lock:
            if rid in self.seen:
                return
            self.seen.add(rid)
            job = self.job
            if (job and job.phase == 'sending' and value == job.target and time.monotonic() - job.start < 6
                    and self.net and not self.stopping() and not self.closed.is_set()):
                job.phase, job.rid = 'received', rid
                self.audit('mqtt_light', seq=job.seq, lamp=value)
            else:
                self.audit('ignored_command')
                self.reply(rid, False)

    def reply(self, rid, success):
        payload = {'result_code': 0 if success else 1, 'response_name': 'COMMAND_RESPONSE', 'paras': {}}
        pub = self.client.publish(self.base + 'commands/response/request_id=' + rid,
                                  json.dumps(payload), qos=1, retain=False)
        if pub.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError()

    def reject(self, job, why):
        job.phase = 'failed'
        self.audit('failed', seq=job.seq, err=why)
        if job.rid:
            self.reply(job.rid, False)

    def update(self, props, rx):
        """Only called in the UART loop. Each step needs a complete new board sample."""
        with self.lock:
            old = self.props or {}
            idle = stationary(props) and rx is not None
            if idle and rx == self.rx and old.get('lampSt') == props['lampSt']:
                self.stable += 1
            else:
                self.stable = int(idle)
            self.props, self.rx, self.frame_at = props, rx, time.monotonic()
            job = self.job
            if not job or job.phase not in ('received', 'sync', 'applied'):
                return False
            if (not idle or self.stopping() or self.closed.is_set() or not self.net
                    or time.monotonic() - job.start > 14):
                self.reject(job, 'interlock')
                return False
            if job.phase == 'received':
                if job.rx != rx or props['lampSt'] != job.baseline:
                    self.reject(job, 'baseline_changed')
                    return False
                # The teaching firmware latches edges independently from voice.
                self.lamp.light(job.baseline)
                job.phase = 'sync'
                self.audit('baseline', seq=job.seq, rx=rx, lamp=job.baseline)
                return False
            if rx == job.rx:
                return False
            if rx != job.rx + 1:
                self.reject(job, 'unexpected_bus_activity')
                return False
            job.rx = rx
            if job.phase == 'sync':
                if props['lampSt'] != job.baseline:
                    self.reject(job, 'concurrent_change')
                    return False
                self.lamp.light(job.target)
                job.phase = 'applied'
                self.audit('lamp_sent', seq=job.seq, rx=rx, lamp=job.target)
                return False
            if props['lampSt'] != job.target:
                self.reject(job, 'unexpected_lamp')
                return False
            self.audit('board_ack', seq=job.seq, rx=rx, lamp=job.target)
            job.phase = 'observed'
            return True

    def report(self, props, forced=False):
        changed = self.last_lamp != props['lampSt']
        if not forced and not changed and time.monotonic() - self.last_pub < 5:
            return
        pub = self.client.publish(self.base + 'properties/report', codec.payload(props), qos=1, retain=False)
        if pub.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError()
        until = time.monotonic() + 8
        while not pub.is_published():
            if time.monotonic() >= until or self.client.loop(timeout=.2) != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError()
        self.last_lamp, self.last_pub = props['lampSt'], time.monotonic()
        with self.lock:
            self.audit('report', puback=pub.mid, lamp=self.last_lamp, speed=props['carSpd'],
                       engine=props['egnSt'], rx=self.rx, n=len(props))
            job = self.job
            if forced and job and job.phase == 'observed':
                job.phase = 'reported'
                self.reply(job.rid, True)
            if changed or forced:
                self.wake.set()

    def run(self, uart, connect, serve):
        frames, rx = codec.Frames(), None
        start = time.monotonic()
        try:
            for line in codec.board_lines(uart):
                if self.stopping() or self.closed.is_set():
                    break
                if time.monotonic() - (self.frame_at or start) > 15:
                    raise RuntimeError('15 秒未收到完整 17 项主板数据。请检查串口和主板是否完成启动。')
                if self.client:
                    if self.client.loop(timeout=.001) != mqtt.MQTT_ERR_SUCCESS:
                        raise ConnectionError()
                    with self.lock:
                        j = self.job
                        if j and j.phase in ('received','sync','applied') and time.monotonic()-j.start > 14:
                            self.reject(j, 'timeout')
                match = DIAG.search(line)
                if match:
                    rx = int(match[1])
                bad_before = frames.bad
                props = frames.feed(line)
                if frames.bad != bad_before:
                    # Never attach a truncated record's CAN counter to a later sample.
                    rx = None
                    with self.lock:
                        self.rx, self.stable = None, 0
                        if self.job and self.job.phase in ('sending','received','sync','applied'):
                            self.reject(self.job, 'invalid_board_frame')
                    continue
                if props is None:
                    continue
                forced = self.update(props, rx)
                rx = None
                if not self.client:
                    if not self.telemetry_only and self.stable < 2:
                        if time.monotonic() - start > 16:
                            raise RuntimeError('车况未稳定。请检查车速、引擎、CAN 独占和主板诊断计数。')
                        continue
                    if not self.telemetry_only:
                        self.lamp.open()
                    self.audit('board_ready' if self.telemetry_only else 'adapter_ready')
                    self.bind(connect())
                    self.report(props)
                    self.poller = threading.Thread(target=self._poll, daemon=True)
                    self.poller.start()
                    serve()
                else:
                    self.report(props, forced)
        finally:
            self.closed.set()
            self.net = False
            self.wake.set()
            try:
                if self.client:
                    self.client.disconnect()
            finally:
                if not self.telemetry_only:
                    self.lamp.close()
