"""三组联调事件与状态机（成员3 接口侧）。

覆盖 02_三组联调/三组联调样例.json 中的五类数据：
  telemetryCases  遥测显示（在线 / 离线有缓存 / 无缓存）
  lightCases      灯光命令状态：confirmed / timeout / rejected
  visionEvents    头盔识别事件：字段校验、重复帧去重、迟到结果丢弃、来源切换另开 checkId
  taskTimeline    任务时间线：阶段顺序、通道状态、司机确认、发车闸门
  riskEvents      风险事件：active/cleared 生命周期、距离字段约束、来源标注

约定（与实施方案第 3–5 节一致）：
  * 三种来源：camera 实拍 / synthetic_view 合成画面 / test_fixture 测试注入，必须如实标注。
  * 佩戴提示与车辆通行状态分别记录；即使已戴帽，车道有人仍等待。
  * 仿真真值只作对照，不能回填 visual 估距；低置信时距离为空。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

SOURCE_ENUM = ("camera", "synthetic_view", "test_fixture")
RESULT_ENUM = ("WORN", "SUSPECTED_NO_HELMET", "UNKNOWN")
CHANNEL_ENUM = ("未知", "占用", "清空")
LIGHT_STATES = ("confirmed", "timeout", "rejected")
RISK_TYPES = ("行人横穿", "落石占道", "前车停驻", "疲劳驾驶", "交班遗留背包")
IN_CABIN_TYPES = ("疲劳驾驶", "交班遗留背包")
NO_DISTANCE_TYPES = ("落石占道", "疲劳驾驶", "交班遗留背包")
RISK_LEVELS = ("none", "notice", "warning", "danger")
STAGES = ("装载", "待确认", "运输", "卸料", "完成")
STAGE_ALIASES = {"装载中": "装载", "等待司机确认": "待确认", "等待可通道路": "待确认",
                 "运输中": "运输", "卸料中": "卸料"}
TELEMETRY_FIELDS = ("Temp", "Humi", "Lumi", "carSpd", "btrNum", "egnSt", "lampSt")
UNKNOWN = "未知"


def parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def norm_stage(stage: str) -> str:
    return STAGE_ALIASES.get(stage, stage)


# --------------------------------------------------------------------------
# 1. 遥测显示
# --------------------------------------------------------------------------
def render_telemetry(case: dict, stale_after_s: float = 60.0) -> dict:
    """按样例用例给出界面应显示的结果。"""
    st = case.get("state") or {}
    props = st.get("properties")
    online = bool(st.get("online"))
    sample = st.get("sampleTime")
    view_at = case.get("viewAt")
    out = {"case": case.get("case"), "online": online, "fields": {}, "lastUpdate": None,
           "stale": bool(st.get("stale")), "notes": []}
    if props is None:
        out["fields"] = {k: None for k in TELEMETRY_FIELDS}
        out["display"] = "未知（无缓存，所有字段显示未知，不填零）"
        out["stale"] = True
        return out
    out["fields"] = {k: props.get(k) for k in TELEMETRY_FIELDS}
    out["lastUpdate"] = sample
    if online and not st.get("stale"):
        out["stale"] = False
        out["display"] = "在线：按上报时间和单位显示"
        return out
    # 离线：缓存只作最后一次有效值展示，标过期
    age = None
    if view_at and sample:
        age = (parse_time(view_at) - parse_time(sample)).total_seconds()
    out["ageSeconds"] = age
    out["stale"] = True
    if age is not None and age > stale_after_s:
        out["notes"].append("距最后上报 %.0f s（> %.0f s），标过期" % (age, stale_after_s))
    out["display"] = "离线：保留最后一次更新时间 %s 并标过期，禁止当作新回报" % sample
    return out


# --------------------------------------------------------------------------
# 2. 灯光命令状态
# --------------------------------------------------------------------------
def evaluate_light(case: dict, timeout_s: float = 15.0) -> tuple:
    """返回 (状态, 说明)。状态 ∈ confirmed/timeout/rejected。

    判定规则：
      * cloudAccepted=false → rejected（不发命令，不改显示状态）
      * 只有“晚于本次请求时间”的新回报、且在线、且 lampSt 等于命令目标 → confirmed
      * 回报早于请求时间（哪怕值碰巧相等）→ 不算确认 → timeout
      * 超过约定时间仍无匹配新回报 → timeout（约定超时时间待联调确认，默认 15 s）
    """
    req_at = parse_time(case["requestedAt"])
    target = case["command"]["paras"]["Light"]
    if not case.get("cloudAccepted"):
        return "rejected", "云端未受理（cloudAccepted=false），不发送命令，显示状态不变"
    last = case.get("lastReport")
    if not last or not last.get("sampleTime"):
        return "timeout", "无可用回报，超过 %.0f s 未确认" % timeout_s
    last_t = parse_time(last["sampleTime"])
    lamp = (last.get("properties") or {}).get("lampSt")
    online = bool(last.get("online"))
    if last_t > req_at and online and lamp == target:
        return "confirmed", "新回报 %s 晚于请求 %s，lampSt=%s 与命令一致" % (
            last["sampleTime"], case["requestedAt"], lamp)
    if last_t <= req_at:
        return "timeout", "最后回报时间 %s 不晚于请求时间 %s（旧状态 lampSt=%s 不能当确认），超时" % (
            last.get("sampleTime"), case["requestedAt"], lamp)
    if not online:
        return "timeout", "最新回报离线/缓存，不能作为命令确认"
    return "timeout", "新回报 lampSt=%s 与命令目标 %s 不一致，超时" % (lamp, target)


# --------------------------------------------------------------------------
# 3. 视觉事件（头盔识别结果）
# --------------------------------------------------------------------------
def _check_order(check_id: str) -> int:
    nums = re.findall(r"\d+", check_id or "")
    return int(nums[-1]) if nums else -1


class VisionEventBoard:
    """视觉事件看板：每条 (runId, taskId, vehicleId) 只有最新 checkId 有效。"""

    def __init__(self, confirm_min_frames: int = 3) -> None:
        self.confirm_min_frames = confirm_min_frames
        self.active: dict = {}      # key -> {checkId, source, frames}
        self.seen: set = set()      # (runId, checkId, sampleSeq)
        self.accepted: list = []
        self.rejected: list = []

    def _reject(self, ev, reason: str) -> bool:
        self.rejected.append({"event": dict(ev), "reason": reason})
        return False

    def submit(self, ev: dict) -> bool:
        required = ("runId", "taskId", "vehicleId", "checkId", "sampleSeq", "source", "result", "capturedAt")
        missing = [k for k in required if k not in ev or ev[k] is None]
        if missing:
            return self._reject(ev, "缺少字段：%s" % ",".join(missing))
        if ev["source"] not in SOURCE_ENUM:
            return self._reject(ev, "source 非法：%r" % ev["source"])
        if ev["result"] not in RESULT_ENUM:
            return self._reject(ev, "result 非法：%r" % ev["result"])
        try:
            parse_time(ev["capturedAt"])
        except Exception:
            return self._reject(ev, "capturedAt 不是 ISO 时间")
        if not isinstance(ev["sampleSeq"], int) or ev["sampleSeq"] < 1:
            return self._reject(ev, "sampleSeq 须为正整数")
        key = (ev["runId"], ev["taskId"], ev["vehicleId"])
        seq_key = (ev["runId"], ev["checkId"], ev["sampleSeq"])
        if seq_key in self.seen:
            return self._reject(ev, "重复帧：同一 checkId+sampleSeq 只记录一次")
        cur = self.active.get(key)
        if cur is not None:
            if ev["checkId"] == cur["checkId"]:
                if ev["source"] != cur["source"]:
                    return self._reject(ev, "同一 checkId 不允许切换来源；切换来源须另开检查轮次")
            else:
                new_o, cur_o = _check_order(ev["checkId"]), _check_order(cur["checkId"])
                if new_o < cur_o:
                    return self._reject(ev, "迟到结果：%s 已生效，丢弃 %s 的结果" % (cur["checkId"], ev["checkId"]))
                if new_o == cur_o:
                    return self._reject(ev, "checkId 序号冲突，无法判定新旧")
                self.active[key] = {"checkId": ev["checkId"], "source": ev["source"], "frames": {}}
        else:
            self.active[key] = {"checkId": ev["checkId"], "source": ev["source"], "frames": {}}
        self.seen.add(seq_key)
        self.active[key]["frames"][ev["sampleSeq"]] = ev["result"]
        self.accepted.append(dict(ev))
        return True

    def stable_conclusion(self, run_id: str, task_id: str, vehicle_id: str):
        cur = self.active.get((run_id, task_id, vehicle_id))
        if cur is None:
            return None, "无有效检查轮次"
        n = self.confirm_min_frames
        if len(cur["frames"]) < n:
            return None, "%s 仅收到 %d 个独立采样帧（需要 %d 帧）" % (cur["checkId"], len(cur["frames"]), n)
        seqs = sorted(cur["frames"])[-n:]
        states = [cur["frames"][s] for s in seqs]
        if len(set(states)) == 1:
            return states[0], "%s 连续 %d 帧一致（seq=%s）" % (cur["checkId"], n, seqs)
        return UNKNOWN, "%s 连续 %d 帧不一致（%s），按证据冲突返回未知" % (cur["checkId"], n, "/".join(states))

    def is_current(self, run_id: str, check_id: str) -> bool:
        return any(k[0] == run_id and v["checkId"] == check_id for k, v in self.active.items())


# --------------------------------------------------------------------------
# 4. 任务时间线与发车闸门
# --------------------------------------------------------------------------
class TaskBoard:
    def __init__(self) -> None:
        self.tasks: dict = {}   # key -> {stage, channel, driverConfirmed, helmetResult, violations, rows}
        self.violations: list = []

    def _task(self, run_id, task_id, vehicle_id):
        key = (run_id, task_id, vehicle_id)
        if key not in self.tasks:
            self.tasks[key] = {"stage": None, "channel": "未知", "driverConfirmed": False,
                               "helmetResult": None, "rows": []}
        return key, self.tasks[key]

    def apply_timeline_row(self, row: dict) -> bool:
        """按样例时间线推进任务状态，校验阶段顺序与发车条件。返回该行是否合法。"""
        key, t = self._task(row["runId"], row["taskId"], row["vehicleId"])
        stage = norm_stage(row.get("stage"))
        channel = row.get("channel")
        confirmed = bool(row.get("driverConfirmed"))
        ok = True
        if stage not in STAGES:
            self.violations.append("%s stage 非法：%r" % (row.get("time"), row.get("stage")))
            ok = False
        if channel not in CHANNEL_ENUM:
            self.violations.append("%s channel 非法：%r" % (row.get("time"), channel))
            ok = False
        prev = t["stage"]
        if ok and prev is not None:
            if STAGES.index(stage) < STAGES.index(prev):
                self.violations.append("%s 阶段回退：%s → %s" % (row.get("time"), prev, stage))
                ok = False
        if ok and stage == "运输" and prev in ("装载", "待确认"):
            # 进入运输：必须是通道清空 + 司机确认；上一状态不能是占用/未知
            if t["channel"] != "清空" or channel != "清空":
                self.violations.append("%s 通道未清空（%s）却进入运输" % (row.get("time"), t["channel"]))
                ok = False
            if not confirmed:
                self.violations.append("%s 无司机确认却进入运输" % row.get("time"))
                ok = False
        if ok and stage in ("装载", "待确认") and confirmed:
            self.violations.append("%s 未到运输阶段却标记司机已确认" % row.get("time"))
            ok = False
        if ok:
            t["stage"] = stage
            t["channel"] = channel
            t["driverConfirmed"] = confirmed or (t["driverConfirmed"] if stage in ("运输", "卸料", "完成") else False)
            t["rows"].append(dict(row))
        return ok

    def set_channel(self, run_id, task_id, vehicle_id, channel: str) -> None:
        """通道状态来自场景/人员占道判断，与佩戴结果独立。"""
        if channel not in CHANNEL_ENUM:
            raise ValueError("channel 非法")
        key, t = self._task(run_id, task_id, vehicle_id)
        t["channel"] = channel

    def set_helmet_result(self, run_id, task_id, vehicle_id, result: str) -> None:
        key, t = self._task(run_id, task_id, vehicle_id)
        t["helmetResult"] = result   # 只更新提示，不影响通道与发车阶段

    def driver_confirm(self, run_id, task_id, vehicle_id):
        """司机在 HMI 上确认通道安全。返回 (是否记录, 原因)。"""
        key, t = self._task(run_id, task_id, vehicle_id)
        if t["stage"] != "待确认":
            return False, "当前阶段为 %s，无需司机确认" % t["stage"]
        if t["channel"] != "清空":
            return False, "通道状态为 %s，不能确认发车" % t["channel"]
        t["driverConfirmed"] = True
        return True, "司机已确认通道安全"

    def request_departure(self, run_id, task_id, vehicle_id):
        """司机界面请求发车。返回 (是否放行, 原因)。"""
        key, t = self._task(run_id, task_id, vehicle_id)
        if t["stage"] != "待确认":
            return False, "当前阶段为 %s，不在等待司机确认阶段" % t["stage"]
        if t["channel"] == "占用":
            return False, "通道占用，继续等待（即使已戴帽也不放行）"
        if t["channel"] == "未知":
            return False, "通道状态未知，继续等待"
        if t["channel"] == "清空" and not t["driverConfirmed"]:
            return False, "通道已清空，等待司机确认"
        t["stage"] = "运输"
        t["driverConfirmed"] = True
        return True, "通道清空且司机确认，进入运输"


# --------------------------------------------------------------------------
# 5. 风险事件（车外/矿道）
# --------------------------------------------------------------------------
class RiskEventBoard:
    def __init__(self) -> None:
        self.active: dict = {}
        self.log: list = []
        self.violations: list = []
        self.verdicts: list = []

    def submit(self, ev: dict) -> bool:
        reasons = []
        for k in ("runId", "taskId", "vehicleId", "eventId", "capturedAt", "source", "type", "status"):
            if k not in ev or ev[k] is None:
                reasons.append("缺少字段 %s" % k)
        if ev.get("source") not in SOURCE_ENUM:
            reasons.append("source 非法")
        if ev.get("type") not in RISK_TYPES:
            reasons.append("type 非法：%r" % ev.get("type"))
        status = ev.get("status")
        if status not in ("active", "cleared"):
            reasons.append("status 非法：%r" % status)
        dist = ev.get("estimatedDistanceM")
        level = ev.get("riskLevel")
        if status == "active":
            if ev.get("type") in NO_DISTANCE_TYPES and dist is not None:
                reasons.append("该类型事件距离应为空（车内事件/落石占道不带估距）")
            if ev.get("type") in ("行人横穿", "前车停驻") and dist is not None and not (isinstance(dist, (int, float)) and 0 < dist < 200):
                reasons.append("距离数值不合理：%r" % (dist,))
            if level not in ("notice", "warning", "danger"):
                reasons.append("active 事件 riskLevel 不能为 none/空")
            if ev.get("eventId") in self.active:
                reasons.append("同一 eventId 已处于 active，重复触发只记一次")
        elif status == "cleared":
            if dist is not None:
                reasons.append("解除事件距离应为空")
            if level != "none":
                reasons.append("解除事件 riskLevel 应为 none")
            if ev.get("eventId") not in self.active:
                reasons.append("解除事件没有对应的 active 记录")
        ok = not reasons
        self.verdicts.append({"eventId": ev.get("eventId"), "status": status, "ok": ok, "reasons": reasons})
        if reasons:
            self.violations.append({"event": ev, "reasons": reasons})
            return False
        if status == "active":
            self.active[ev["eventId"]] = dict(ev)
        else:
            self.active.pop(ev["eventId"], None)
        self.log.append(dict(ev))
        return True


def point_in_poly(x: float, y: float, poly) -> bool:
    """射线法判断点是否在多边形内。poly 为 [(x, y), ...] 顶点列表。"""
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def zone_intrusion(zone_poly, dets, conf_min: float = 0.30):
    """只有行人/动物的框底边中点进入危险区才返回命中，用于“进入危险区才报入侵”。"""
    hits = []
    for d in dets:
        if d.label not in ("pedestrian", "animal") or d.confidence < conf_min:
            continue
        if point_in_poly((d.x1 + d.x2) / 2.0, d.y2, zone_poly):
            hits.append(d)
    return hits


def make_risk_event(run_id, task_id, vehicle_id, event_id, captured_at, source, etype,
                    active: bool, distance_m=None, risk_level=None, confidence=None,
                    distance_basis="visual_estimate"):
    """构造风险事件。低置信 / 不支持距离的类型 / 解除时距离强制为空；仿真真值不得写入估距。"""
    if not active:
        distance_m = None
        risk_level = "none"
    else:
        if etype in NO_DISTANCE_TYPES:
            distance_m = None
        if confidence is not None and confidence < 0.30:
            distance_m = None
        if distance_basis != "visual_estimate":
            distance_m = None   # 仿真真值只作对照字段，不回填估距
        if risk_level is None:
            risk_level = "warning"
    return {
        "runId": run_id, "taskId": task_id, "vehicleId": vehicle_id, "eventId": event_id,
        "capturedAt": captured_at, "source": source, "type": etype,
        "status": "active" if active else "cleared",
        "estimatedDistanceM": distance_m, "riskLevel": risk_level,
    }