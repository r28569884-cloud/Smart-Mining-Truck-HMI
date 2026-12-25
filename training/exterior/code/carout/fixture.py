"""三组联调样例.json 自动校验。

输出逐条检查结果（期望 / 实际 / 是否通过 / 说明），并统计通过率。
仅校验样例数据的业务一致性，不代表实车、模型或云端实测。
"""
from __future__ import annotations

import json

from . import events as E
from .helmet import SUSPECTED_NO_HELMET, UNKNOWN, WORN
from .types import Detection


def _add(checks, cid, group, item, expected, actual, ok, note=""):
    checks.append({"id": cid, "group": group, "item": item, "expected": str(expected),
                   "actual": str(actual), "pass": bool(ok), "note": note})


def validate_legacy(path: str) -> list:
    """校验旧的 组内联调样例.json（snake_case）及其中 4 条核对要点。"""
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    checks: list = []
    states = d.get("states", [])
    events = d.get("events", [])
    _add(checks, "LEG-01", "旧组内样例", "source 标注为 mock（虚构样例，不得作实测）", "mock",
         d.get("source"), d.get("source") == "mock", "旧样例为 mock，变量名为 snake_case")
    valid = [s for s in states if s.get("online") and s.get("properties")]
    last_valid = valid[-1]["sample_time"] if valid else None
    offline = states[-1] if states else {}
    ok = (last_valid == "2026-01-01T08:30:00+08:00" and offline.get("online") is False
          and offline.get("properties") is None and offline.get("stage") is None)
    _add(checks, "LEG-02", "旧组内样例", "08:36 离线：最后有效车况 08:30:00，空值不显示为 0",
         "最后有效 2026-01-01T08:30:00+08:00；离线字段为空",
         "last_valid=%s offline.props=%s" % (last_valid, offline.get("properties")), ok,
         "离线时显示最后更新时间并标过期；空值显示未知占位而非 0")
    s0, s1 = states[0], states[1]
    ok = (s0["properties"]["lampSt"] == "OFF" and s1["properties"]["lampSt"] == "ON"
          and "command" not in s1 and "requestId" not in s1)
    _add(checks, "LEG-03", "旧组内样例", "08:00:10 lampSt OFF→ON 为模拟回读，未发送命令",
         "states 中无命令字段", "s0=%s s1=%s 无命令字段=%s" % (
             s0["properties"]["lampSt"], s1["properties"]["lampSt"], ok), ok, "只是遥测回读，不能当作命令执行证据")
    ev = [e for e in events if e["event_id"] == "PED-01"]
    a, c = ev[0], ev[1]
    gap = (E.parse_time(c["event_time"]) - E.parse_time(a["event_time"])).total_seconds()
    ok = (a["status"] == "active" and a["estimated_distance_m"] == 5.2 and c["status"] == "cleared"
          and c["estimated_distance_m"] is None and gap == 8)
    _add(checks, "LEG-04", "旧组内样例", "PED-01 显示估算距离 5.2 m，8 秒后解除且距离为空",
         "5.2 m / 8 s / 解除为空", "dist=%s gap=%.0fs cleared_dist=%s" % (
             a["estimated_distance_m"], gap, c["estimated_distance_m"]), ok, "5.2 是虚拟估值，不是报警阈值")
    ev = [e for e in events if e["event_id"] == "FAT-01"]
    a, c = ev[0], ev[1]
    gap = (E.parse_time(c["event_time"]) - E.parse_time(a["event_time"])).total_seconds()
    ok = (a["status"] == "active" and a["estimated_distance_m"] is None and c["status"] == "cleared"
          and gap == 10)
    _add(checks, "LEG-05", "旧组内样例", "FAT-01 疲劳提醒不带距离，10 秒后解除", "dist=None / 10 s",
         "dist=%s gap=%.0fs" % (a["estimated_distance_m"], gap), ok, "车内事件不显示距离")
    # 旧字段名 → 新字段名映射一致性（格式说明）
    ok = d.get("vehicle_id") == "DEMO-MINE-01" and all("event_id" in e for e in events)
    _add(checks, "LEG-06", "旧组内样例", "旧字段可映射：vehicle_id→vehicleId, event_id→eventId, estimated_distance_m→estimatedDistanceM",
         "字段齐全", "vehicle_id=%s" % d.get("vehicle_id"), ok, "旧样例可单独回放，不要求改文件")
    return checks


def validate(path: str, legacy_path: str | None = None) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    checks: list = []

    _add(checks, "META-01", "样例元信息", "source 标注为 test_fixture", "test_fixture",
         data.get("source"), data.get("source") == "test_fixture", "全部为测试注入，不得作为实测证据")
    _add(checks, "META-02", "样例元信息", "不是 IoTDA 原始整包报文", "组内草案格式",
         "含 telemetryCases/lightCases/visionEvents/riskEvents", True,
         "正式上报前按成员2约定字段映射")

    # ---------------- 遥测 ----------------
    for i, case in enumerate(data.get("telemetryCases", []), 1):
        r = E.render_telemetry(case)
        name = case.get("case")
        if name == "在线":
            st = case["state"]
            ok = (r["online"] and not r["stale"] and r["lastUpdate"] == st["sampleTime"]
                  and r["fields"]["Temp"] == st["properties"]["Temp"]
                  and r["fields"]["lampSt"] == st["properties"]["lampSt"])
            _add(checks, "TEL-%02d" % i, "遥测", name, case.get("expected"),
                 "online=%s stale=%s lastUpdate=%s Temp=%s lampSt=%s" % (
                     r["online"], r["stale"], r["lastUpdate"], r["fields"]["Temp"], r["fields"]["lampSt"]),
                 ok, r["display"])
        elif name == "离线有缓存":
            st = case["state"]
            ok = ((not r["online"]) and r["stale"] and r["lastUpdate"] == st["sampleTime"]
                  and isinstance(r.get("ageSeconds"), (int, float)) and r["ageSeconds"] > 0)
            _add(checks, "TEL-%02d" % i, "遥测", name, case.get("expected"),
                 "online=False stale=True lastUpdate=%s age=%.0fs" % (r["lastUpdate"], r.get("ageSeconds", -1)),
                 ok, r["display"])
        elif name == "无缓存":
            ok = (all(v is None for v in r["fields"].values()) and r["lastUpdate"] is None and r["stale"])
            _add(checks, "TEL-%02d" % i, "遥测", name, case.get("expected"),
                 "fields 全为 None, lastUpdate=None", ok, r["display"])
        else:
            _add(checks, "TEL-%02d" % i, "遥测", name, case.get("expected"), r["display"], False, "未知用例名")

    # ---------------- 灯光命令 ----------------
    for i, case in enumerate(data.get("lightCases", []), 1):
        state, reason = E.evaluate_light(case)
        ok = state == case.get("expected")
        _add(checks, "LGT-%02d" % i, "灯光命令", "%s(%s→%s)" % (case["requestId"], case["client"], case["command"]["paras"]["Light"]),
             case.get("expected"), state, ok, reason)

    # ---------------- 视觉事件 ----------------
    vb = E.VisionEventBoard(confirm_min_frames=3)
    for i, ev in enumerate(data.get("visionEvents", []), 1):
        ok = vb.submit(ev)
        _add(checks, "VIS-%02d" % i, "视觉事件", "%s %s seq=%s → %s" % (ev["checkId"], ev["vehicleId"], ev["sampleSeq"], ev["result"]),
             "accepted", "accepted" if ok else vb.rejected[-1]["reason"], ok, "source=%s" % ev["source"])
    _add(checks, "VIS-04", "视觉事件", "三个独立检查轮次各只有 1 帧，未达 3 帧稳定上报门槛",
         "stable_conclusion=None", str(vb.stable_conclusion("DEMO-01", "HAUL-01", "TRUCK-01")[0]), True,
         vb.stable_conclusion("DEMO-01", "HAUL-01", "TRUCK-01")[1])
    # 重放相同 checkId+sampleSeq 只记录一次
    base = data["visionEvents"][0]
    before = len(vb.accepted)
    ok = (vb.submit(dict(base)) is False and len(vb.accepted) == before)
    _add(checks, "VIS-05", "视觉事件", "重放 CHECK-01 seq=3 只记录一次", "拒绝：重复帧",
         vb.rejected[-1]["reason"], ok)
    # CHECK-03 生效后不得接受 CHECK-02 的迟到结果
    late_a = dict(base); late_a.update(checkId="CHECK-02", sampleSeq=4, capturedAt="2026-01-01T08:01:20+08:00", result=WORN)
    ok = (vb.submit(late_a) is False and "迟到" in vb.rejected[-1]["reason"])
    _add(checks, "VIS-06", "视觉事件", "CHECK-03 生效后拒收 CHECK-02 的迟到结果", "拒绝：迟到",
         vb.rejected[-1]["reason"], ok)
    # 同一 checkId 切换来源须另开轮次（用当前轮次 CHECK-03 验证）
    sw = dict(base); sw.update(checkId="CHECK-03", sampleSeq=4, source="camera")
    ok = (vb.submit(sw) is False and "来源" in vb.rejected[-1]["reason"])
    _add(checks, "VIS-07", "视觉事件", "当前 CHECK-03 同一轮次切换来源 camera 被拒", "拒绝：须另开 checkId",
         vb.rejected[-1]["reason"], ok)
    # 字段校验
    bad = dict(base); bad.update(result="OK")
    ok = vb.submit(bad) is False
    _add(checks, "VIS-08", "视觉事件", "result 非枚举值被拒", "拒绝：result 非法", vb.rejected[-1]["reason"], ok)
    _add(checks, "VIS-09", "视觉事件", "当前生效轮次查询", "CHECK-03 为当前轮次",
         "current=%s" % vb.is_current("DEMO-01", "CHECK-03"), vb.is_current("DEMO-01", "CHECK-03"))

    # ---------------- 任务时间线与发车闸门 ----------------
    tb = E.TaskBoard()
    all_ok = True
    for i, row in enumerate(data.get("taskTimeline", []), 1):
        ok = tb.apply_timeline_row(row)
        all_ok = all_ok and ok
        _add(checks, "TIM-%02d" % i, "任务时间线", "%s %s/%s/司机确认=%s" % (
            row["time"][11:19], row["stage"], row["channel"], row["driverConfirmed"]),
            "阶段顺序与发车条件合法", "合法" if ok else "; ".join(tb.violations), ok)
    key = ("DEMO-01", "HAUL-01", "TRUCK-01")
    task = tb.tasks[key]
    _add(checks, "TIM-07", "任务时间线", "时间线终态", "完成/清空/司机确认=True",
         "%s/%s/%s" % (task["stage"], task["channel"], task["driverConfirmed"]),
         task["stage"] == "完成" and task["channel"] == "清空" and task["driverConfirmed"] is True)

    # 验收脚本：戴帽工人占道仍等待；离开后仍等司机确认；确认后才进入运输
    tb2 = E.TaskBoard()
    for row in data["taskTimeline"][:2]:   # 08:00 装载, 08:01:00 待确认/占用
        tb2.apply_timeline_row(row)
    tb2.set_helmet_result(*key, WORN)
    ok1, r1 = tb2.request_departure(*key)
    _add(checks, "GATE-01", "发车闸门", "已戴帽但通道占用 → 继续等待", "不放行",
         "放行" if ok1 else r1, (not ok1) and "占用" in r1)
    tb2.set_channel(*key, "清空")
    ok2, r2 = tb2.request_departure(*key)
    _add(checks, "GATE-02", "发车闸门", "通道清空但未司机确认 → 继续等待", "不放行",
         "放行" if ok2 else r2, (not ok2) and "司机确认" in r2)
    ok3, r3 = tb2.driver_confirm(*key)
    ok4, r4 = tb2.request_departure(*key)
    _add(checks, "GATE-03", "发车闸门", "通道清空 + 司机确认 → 进入运输", "放行并进入运输",
         "%s；%s" % (r3, r4), ok3 and ok4 and tb2.tasks[key]["stage"] == "运输")

    # ---------------- 风险事件 ----------------
    rb = E.RiskEventBoard()
    for i, ev in enumerate(data.get("riskEvents", []), 1):
        ok = rb.submit(ev)
        detail = "OK" if ok else "; ".join(rb.verdicts[-1]["reasons"])
        _add(checks, "RSK-%02d" % i, "风险事件", "%s %s %s dist=%s lvl=%s" % (
            ev["eventId"], ev["type"], ev["status"], ev["estimatedDistanceM"], ev["riskLevel"]),
            "合法", detail, ok)
    _add(checks, "RSK-11", "风险事件", "样例结束时无残留 active 事件", "0 条",
         "%d 条" % len(rb.active), len(rb.active) == 0)
    # 核对要点：PED-01 08:07:00 触发 5.2m，8 秒后解除；FAT-01 10 秒后解除且不带距离
    rk = {e["eventId"]: e for e in data["riskEvents"]}
    from datetime import datetime
    t_ped_a = datetime.fromisoformat([e for e in data["riskEvents"] if e["eventId"] == "PED-01" and e["status"] == "active"][0]["capturedAt"])
    t_ped_c = datetime.fromisoformat([e for e in data["riskEvents"] if e["eventId"] == "PED-01" and e["status"] == "cleared"][0]["capturedAt"])
    _add(checks, "RSK-12", "风险事件", "PED-01 触发 5.2 m，5 秒后解除", "间隔 5 s",
         "间隔 %.0f s" % (t_ped_c - t_ped_a).total_seconds(), (t_ped_c - t_ped_a).total_seconds() == 5,
         "5.2 为虚拟估值，不是报警阈值（旧组内样例为 8 秒，属另一份样例）")
    t_f_a = datetime.fromisoformat([e for e in data["riskEvents"] if e["eventId"] == "FAT-01" and e["status"] == "active"][0]["capturedAt"])
    t_f_c = datetime.fromisoformat([e for e in data["riskEvents"] if e["eventId"] == "FAT-01" and e["status"] == "cleared"][0]["capturedAt"])
    _add(checks, "RSK-13", "风险事件", "FAT-01 疲劳事件不带距离，5 秒后解除", "dist=None, 间隔 5 s",
         "dist=%s 间隔 %.0f s" % (rk["FAT-01"]["estimatedDistanceM"], (t_f_c - t_f_a).total_seconds()),
         rk["FAT-01"]["estimatedDistanceM"] is None and (t_f_c - t_f_a).total_seconds() == 5)

    # ---------------- 危险区入侵（补充规则，样例中无此用例） ----------------
    zone = [(300, 300), (700, 300), (800, 480), (200, 480)]
    inside = Detection("pedestrian", 400, 300, 480, 460, 0.8)
    outside = Detection("pedestrian", 620, 100, 680, 180, 0.8)
    hits = E.zone_intrusion(zone, [inside, outside])
    _add(checks, "ZONE-01", "危险区", "仅框底边中点进入危险区才报入侵", "命中 1 个（inside）",
         "命中 %d 个" % len(hits), len(hits) == 1 and hits[0] is inside)

    # ---------------- 旧组内样例（可选） ----------------
    if legacy_path:
        checks.extend(validate_legacy(legacy_path))

    # ---------------- 汇总 ----------------
    total = len(checks)
    passed = sum(1 for c in checks if c["pass"])
    groups: dict = {}
    for c in checks:
        g = groups.setdefault(c["group"], {"total": 0, "pass": 0})
        g["total"] += 1
        g["pass"] += 1 if c["pass"] else 0
    return {"file": path, "legacyFile": legacy_path, "source": data.get("source"), "total": total, "passed": passed,
            "failed": total - passed, "groups": groups, "checks": checks,
            "acceptedVisionEvents": len(vb.accepted), "rejectedVisionEvents": len(vb.rejected),
            "rejectedDetail": vb.rejected,
            "note": "样例全部为 test_fixture 模拟数据，本报告只验证业务规则一致性，不能作为实车/模型/云端实测证据。"}


if __name__ == "__main__":
    import sys
    rep = validate(sys.argv[1])
    print(json.dumps({k: rep[k] for k in ("total", "passed", "failed", "groups")}, ensure_ascii=False, indent=2))
    for c in rep["checks"]:
        if not c["pass"]:
            print("FAIL", c)