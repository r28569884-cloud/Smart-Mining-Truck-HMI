"""旧版安卓 HTTP 入口。与正式后台共享车况、云端命令、日志和任务。"""
import ipaddress
import json
import re
from collections import deque
from threading import Lock, Thread
from time import monotonic

from flask import Flask, request
from werkzeug.exceptions import HTTPException

from domain import LIGHTS, Problem, VEHICLE
from team_api import FIELDS


# 原 APK 使用 "req-" + UUID.randomUUID().toString()。
_ID = re.compile(r"req-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_STAGES = {"装载": "采场装载", "运输": "重载运输", "卸料": "破碎站卸料"}
_RISK = {"warning": "中风险", "danger": "高风险"}
_LIMIT = 1024


def private_pair(host, phone):
    """旧 APK 没有令牌框，仅在可信热点的同一私有 /24 网段配对。"""
    server, peer = ipaddress.IPv4Address(host), ipaddress.IPv4Address(phone)
    subnet = ipaddress.IPv4Network((server, 24), strict=False)
    if (server == peer or peer not in subnet or
            not any(server in ipaddress.ip_network(net)
                    for net in ("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8"))):
        raise ValueError("请填写同一可信热点下不同的电脑和手机 IPv4 地址。")


def _state(car, scene, device):
    snapshot = car.read()
    if snapshot.get("error"):
        raise Problem(503, "unavailable", "请稍后刷新车况。")
    current = scene.view()
    task = current["task"] or {}
    stage = task.get("stage") or snapshot.get("stage")
    risk = None
    if current["activeRisks"]:
        item = max(current["activeRisks"], key=lambda r: r["riskLevel"] == "danger")
        risk = dict(event_id=item["eventId"], title=item["type"], level=_RISK[item["riskLevel"]],
                    estimated_distance_m=item["estimatedDistanceM"], status="active")
    live = snapshot["state"] == "fresh" and snapshot["online"] is True
    props = snapshot.get("properties") or {}
    mock = car.gateway.source == "mock"
    return dict(vehicle_id=scene.vehicle, deviceId=device, online=live, stale=not live,
                state=snapshot["state"], sample_time=snapshot["sample_time"],
                source="mock" if mock else "http",
                upstream_source="test_fixture" if mock else "iotda",
                properties={k: props.get(k) for k in FIELDS} if live else None,
                stage=_STAGES.get(stage, stage), risk=risk, scene_source=current["source"],
                mockFault=snapshot.get("mock_fault") if mock else None)


class _PhoneCommands:
    """立即回受理结果。只有 Vehicle 在收到新上报后才能写入 confirmed。"""

    def __init__(self, car, device, vehicle, audit):
        self.car, self.device, self.vehicle = car, device, vehicle
        self.audit = audit
        self.lock = Lock()
        self.active = None
        self.worker = None

    def _execute(self, rid, target):
        try:
            entry, _ = self.car.light(rid, target, "android", self.device, self.vehicle)
            status, state = entry["http_status"], entry["status"]
        except Problem as exc:
            status, state = exc.http, exc.code
        except Exception:
            status, state = 503, "unavailable"
        finally:
            with self.lock:
                self.active = None
        self.audit("phone_result", http=status, lamp=target, state=state)

    def _previous(self, rid, target):
        # 重启后也遵守正式命令日志的去重约束，已拒绝的请求不得改报成功。
        with self.car.journal.db() as db:
            db.execute("PRAGMA busy_timeout=150")
            old = db.execute("SELECT * FROM commands WHERE request_id=?", (rid,)).fetchone()
        if old is None:
            return None
        key = (old["Light"], old["client"], old["device_alias"], old["vehicle_alias"], old["link"])
        if key != (target, "android", self.device, self.vehicle, self.car.gateway.source):
            return 409, "该标识已用于另一条请求"
        if old["status"] in ("pending", "confirmed"):
            return 202, ""
        return old["http_status"] or 409, "此前请求未确认，请先刷新车况"

    def submit(self, rid, target):
        if not self.lock.acquire(blocking=False):
            return 409, "灯控忙，请稍后再试"
        try:
            if self.active == (rid, target):
                return 202, ""
            if self.active or self.car.command_lock.locked():
                return 409, "请等待上一条灯控结束"
            previous = self._previous(rid, target)
            if previous:
                return previous
            sample = self.car.read()
            self.car.ensure_ready(sample)
            if sample["online"] is not True:
                return 409, "车辆不在线"
            preflight = getattr(self.car.gateway, "preflight", None)
            if preflight:
                preflight(target)
            self.active = (rid, target)
            try:
                self.worker = Thread(target=self._execute, args=self.active, daemon=True)
                self.worker.start()
            except Exception:
                self.active = self.worker = None
                raise
            return 202, ""
        finally:
            self.lock.release()

    def join(self, timeout=None):
        with self.lock:
            worker = self.worker
        if worker:
            worker.join(timeout)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def _reject(status, reason):
    return {"accepted": False, "reason": reason}, status


def make_front(core, host, phone, audit, *, port=5082):
    private_pair(host, phone)
    car, scene = core.extensions["vehicle"], core.extensions["scene"]
    gateway = car.gateway
    if gateway.source not in ("iotda", "mock") or getattr(gateway, "simulation_only", False):
        raise ValueError("手机入口仅支持本机模拟或已配置的实板网关。")
    if gateway.source == "iotda" and scene.vehicle != gateway.public_vehicle:
        raise ValueError("手机车号与后台不匹配。")
    device = core.extensions.get("team_identity", {}).get("deviceId") or (
        gateway.public_device if gateway.source == "iotda" else VEHICLE)
    commands = _PhoneCommands(car, device, scene.vehicle, audit)
    app = Flask("paired_lamp", static_folder=None)
    app.extensions["phone_commands"] = commands
    app.json.ensure_ascii = False
    app.config.update(MAX_CONTENT_LENGTH=_LIMIT, TRUSTED_HOSTS=[host])
    authority = f"{host}:{port}"
    lock = Lock()
    times = {(ip, verb): deque() for ip in (host, phone) for verb in ("GET", "POST")}

    @app.before_request
    def guard():
        ip, verb = request.remote_addr, request.method
        if ip not in (host, phone) or request.headers.get("Host") != authority:
            return _reject(403, "未配对的设备或地址")
        if (request.headers.get("Origin") not in (None, "http://" + authority)
                or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none")):
            return _reject(403, "禁止跨站请求")
        if verb not in ("GET", "POST"):
            return _reject(405, "不支持该方法")
        if verb == "POST" and (ip != phone or request.path != "/api/light"):
            return _reject(403, "仅配对手机可请求灯控")
        # 允许安卓等待 lampSt 时每 350 ms 刷新一次。
        limit, seconds = (4, 10) if verb == "POST" else (12, 1)
        with lock:
            now = monotonic()
            recent = times[ip, verb]
            while recent and recent[0] <= now - seconds:
                recent.popleft()
            if len(recent) >= limit:
                return _reject(429, "请求过于频繁，请稍后重试")
            recent.append(now)

    @app.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.errorhandler(HTTPException)
    def invalid(exc):
        return _reject(exc.code or 400, "无效请求")

    @app.get("/healthz")
    def health():
        # 仅确认手机与本机服务的连接，云端和实板是否在线以车况接口为准。
        return {"ok": True, "mode": "telemetry" if getattr(gateway, "telemetry_only", False) else "light"}

    @app.get("/api/vehicle/state")
    def state():
        if list(request.args.items(multi=True)) != [("vehicle_id", scene.vehicle)]:
            return _reject(400, "车辆编号应为 " + scene.vehicle)
        try:
            data = _state(car, scene, device)
        except Exception:
            if request.remote_addr == phone:
                audit("phone", http=503, state="unavailable")
            return _reject(503, "云端车况暂不可用")
        if request.remote_addr == phone:
            lamp = (data.get("properties") or {}).get("lampSt")
            audit("phone", http=200, sample=data["sample_time"], state=data["state"],
                  lamp=lamp if lamp in LIGHTS else None)
        return data

    @app.post("/api/light")
    def light():
        if request.query_string:
            return _reject(400, "灯控不接受查询参数")
        if request.mimetype != "application/json" or request.headers.get("Content-Encoding"):
            return _reject(415, "请使用 JSON")
        if request.content_length is None or not 0 < request.content_length <= _LIMIT:
            return _reject(413, "无效内容长度")
        try:
            body = json.loads(request.get_data(cache=False).decode("utf-8"), object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            return _reject(400, "无效 JSON 或字段重复")
        if not isinstance(body, dict) or set(body) != {"vehicle_id", "Light", "request_id"}:
            return _reject(400, "灯控字段不匹配")
        rid, target = body["request_id"], body["Light"]
        if (body["vehicle_id"] != scene.vehicle or target not in LIGHTS
                or not isinstance(rid, str) or not _ID.fullmatch(rid)):
            return _reject(400, "车辆编号、请求编号或灯光目标无效")
        try:
            code, reason = commands.submit(rid, target)
        except Problem as exc:
            code, reason = exc.http, exc.message
        except Exception:
            code, reason = 503, "灯控服务暂不可用，请先查看车况"
        audit("light", http=code, lamp=target)
        reply = {"accepted": code == 202, "request_id": rid}
        if code != 202:
            reply["reason"] = reason or "灯控请求未受理"
        return reply, code

    return app
