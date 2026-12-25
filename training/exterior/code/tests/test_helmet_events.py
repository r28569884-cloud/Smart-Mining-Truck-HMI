"""安全帽三态判定与联调事件状态机测试。"""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
if CODE not in sys.path:
    sys.path.insert(0, CODE)

from carout import events as E  # noqa: E402
from carout.helmet import (HelmetConfig, HelmetCycle, HelmetDecision, SUSPECTED_NO_HELMET,  # noqa: E402
                           UNKNOWN, WORN, decide_helmet)
from carout.types import Detection  # noqa: E402


def D(label, x1, y1, x2, y2, conf=0.9):
    return Detection(label, x1, y1, x2, y2, conf)


class TestHelmetThreeState(unittest.TestCase):
    def test_worn(self):
        dets = [D("person", 300, 100, 420, 460), D("helmet", 320, 105, 400, 190)]
        r = decide_helmet(dets)
        self.assertEqual(r.state, WORN)

    def test_bare_head(self):
        dets = [D("person", 300, 100, 420, 460), D("head", 320, 105, 400, 190)]
        r = decide_helmet(dets)
        self.assertEqual(r.state, SUSPECTED_NO_HELMET)

    def test_handheld_helmet_not_worn(self):
        dets = [D("person", 300, 100, 420, 460), D("head", 320, 105, 400, 190),
                D("helmet", 350, 300, 430, 380)]
        r = decide_helmet(dets)
        self.assertNotEqual(r.state, WORN)
        self.assertEqual(r.state, SUSPECTED_NO_HELMET)
        self.assertIn("手持", r.reason)

    def test_handheld_only_no_head_is_unknown(self):
        dets = [D("person", 300, 100, 420, 460), D("helmet", 350, 300, 430, 380)]
        self.assertEqual(decide_helmet(dets).state, UNKNOWN)

    def test_person_only_is_unknown_not_no_helmet(self):
        dets = [D("person", 300, 100, 420, 460)]
        r = decide_helmet(dets)
        self.assertEqual(r.state, UNKNOWN)
        self.assertIn("只见人员框", r.reason)

    def test_multiple_persons_unknown(self):
        dets = [D("person", 100, 100, 220, 460), D("person", 300, 100, 420, 460),
                D("helmet", 120, 105, 200, 190)]
        self.assertEqual(decide_helmet(dets).state, UNKNOWN)

    def test_helmet_only_unknown(self):
        self.assertEqual(decide_helmet([D("helmet", 320, 105, 400, 190)]).state, UNKNOWN)

    def test_helmet_only_upper_region_with_image_is_worn(self):
        # 测试包 OUT-05 实测：戴帽半身像 helmet3 仅检出 1 个 helmet 框（y 87~388 / 图高 720）
        r = decide_helmet([D("helmet", 370.03, 87.18, 608.5, 388.17)], img_size=(960, 720))
        self.assertEqual(r.state, WORN)

    def test_helmet_only_lower_region_with_image_is_unknown(self):
        r = decide_helmet([D("helmet", 370, 420, 608, 650)], img_size=(960, 720))
        self.assertEqual(r.state, UNKNOWN)

    def test_head_helmet_overlap_is_worn(self):
        dets = [D("person", 300, 100, 420, 460), D("head", 320, 105, 400, 190),
                D("helmet", 322, 107, 398, 192)]
        self.assertEqual(decide_helmet(dets).state, WORN)

    def test_conflict_head_and_worn_helmet_with_extra_helmet(self):
        dets = [D("person", 300, 100, 420, 460), D("head", 320, 105, 400, 190),
                D("helmet", 322, 107, 398, 192), D("helmet", 350, 300, 430, 380)]
        self.assertEqual(decide_helmet(dets).state, UNKNOWN)

    def test_truncated_edge_unknown(self):
        dets = [D("person", 0, 100, 120, 460), D("helmet", 20, 105, 100, 190)]
        r = decide_helmet(dets, img_size=(640, 480))
        self.assertEqual(r.state, UNKNOWN)
        self.assertIn("边缘", r.reason)

    def test_low_conf_filtered(self):
        dets = [D("person", 300, 100, 420, 460), D("helmet", 320, 105, 400, 190, conf=0.2)]
        self.assertEqual(decide_helmet(dets).state, UNKNOWN)

    def test_zone(self):
        cfg = HelmetConfig(zone=(250, 80, 470, 480))
        dets = [D("person", 300, 100, 420, 460), D("helmet", 320, 105, 400, 190)]
        self.assertEqual(decide_helmet(dets, cfg=cfg).state, WORN)
        cfg2 = HelmetConfig(zone=(0, 0, 250, 480))   # 人不在检查区
        self.assertEqual(decide_helmet(dets, cfg=cfg2).state, UNKNOWN)


class TestHelmetCycle(unittest.TestCase):
    def test_three_frames_consistent(self):
        cyc = HelmetCycle("CHECK-01", 3)
        d = HelmetDecision(WORN, "ok")
        self.assertIsNone(cyc.stable_result()[0])
        self.assertTrue(cyc.add(1, d))
        self.assertTrue(cyc.add(2, d))
        self.assertIsNone(cyc.stable_result()[0])
        self.assertTrue(cyc.add(3, d))
        self.assertEqual(cyc.stable_result()[0], WORN)

    def test_duplicate_seq_ignored(self):
        cyc = HelmetCycle("CHECK-01", 3)
        d1 = HelmetDecision(WORN, "ok")
        d2 = HelmetDecision(SUSPECTED_NO_HELMET, "changed")
        cyc.add(1, d1); cyc.add(2, d1); cyc.add(2, d2)
        self.assertEqual(len(cyc.frames), 2)
        self.assertEqual(cyc.frames[2].state, WORN)
        self.assertEqual(cyc.duplicates, [2])

    def test_conflict_frames_give_unknown(self):
        cyc = HelmetCycle("CHECK-02", 3)
        cyc.add(1, HelmetDecision(WORN, "ok"))
        cyc.add(2, HelmetDecision(WORN, "ok"))
        cyc.add(3, HelmetDecision(SUSPECTED_NO_HELMET, "bare"))
        self.assertEqual(cyc.stable_result()[0], UNKNOWN)


class TestVisionBoard(unittest.TestCase):
    def _ev(self, check, seq, result=WORN, source="test_fixture"):
        return {"runId": "DEMO-01", "taskId": "HAUL-01", "vehicleId": "TRUCK-01",
                "checkId": check, "sampleSeq": seq, "source": source, "result": result,
                "capturedAt": "2026-01-01T08:01:04+08:00"}

    def test_dedupe_late_source_and_stability(self):
        b = E.VisionEventBoard(3)
        self.assertTrue(b.submit(self._ev("CHECK-01", 1)))
        self.assertTrue(b.submit(self._ev("CHECK-01", 2)))
        self.assertFalse(b.submit(self._ev("CHECK-01", 2)))          # 重复帧
        self.assertTrue(b.submit(self._ev("CHECK-01", 3)))
        self.assertEqual(b.stable_conclusion("DEMO-01", "HAUL-01", "TRUCK-01")[0], WORN)
        self.assertTrue(b.submit(self._ev("CHECK-02", 1, SUSPECTED_NO_HELMET)))
        self.assertFalse(b.submit(self._ev("CHECK-01", 4)))          # CHECK-02 已生效 → 迟到
        self.assertIn("迟到", b.rejected[-1]["reason"])
        self.assertFalse(b.submit(self._ev("CHECK-02", 2, WORN, source="camera")))  # 同轮次换来源
        self.assertIn("来源", b.rejected[-1]["reason"])
        # 切换来源须另开 checkId
        self.assertTrue(b.submit(self._ev("CHECK-03", 1, result=UNKNOWN, source="synthetic_view")))
        self.assertTrue(b.is_current("DEMO-01", "CHECK-03"))
        self.assertFalse(b.is_current("DEMO-01", "CHECK-01"))

    def test_field_validation(self):
        b = E.VisionEventBoard()
        ev = self._ev("CHECK-01", 1); ev.pop("vehicleId")
        self.assertFalse(b.submit(ev))
        ev2 = self._ev("CHECK-01", 1); ev2["source"] = "sim"
        self.assertFalse(b.submit(ev2))
        ev3 = self._ev("CHECK-01", 1); ev3["result"] = "NO"
        self.assertFalse(b.submit(ev3))


class TestTaskBoard(unittest.TestCase):
    KEY = ("DEMO-01", "HAUL-01", "TRUCK-01")

    def _row(self, t, stage, channel, confirmed):
        return {"runId": "DEMO-01", "taskId": "HAUL-01", "vehicleId": "TRUCK-01",
                "time": t, "stage": stage, "channel": channel, "driverConfirmed": confirmed}

    def test_departure_gate_independent_of_helmet(self):
        b = E.TaskBoard()
        b.apply_timeline_row(self._row("08:00:00", "装载", "未知", False))
        b.apply_timeline_row(self._row("08:01:00", "待确认", "占用", False))
        b.set_helmet_result(*self.KEY, WORN)
        ok, why = b.request_departure(*self.KEY)
        self.assertFalse(ok); self.assertIn("占用", why)
        # 通道清空但未确认 → 仍等待
        b.set_channel(*self.KEY, "清空")
        ok, why = b.request_departure(*self.KEY)
        self.assertFalse(ok); self.assertIn("司机确认", why)
        # 未确认时直接置司机确认标记不允许绕过
        ok, why = b.driver_confirm(*self.KEY)
        self.assertTrue(ok)
        ok, why = b.request_departure(*self.KEY)
        self.assertTrue(ok)
        self.assertEqual(b.tasks[self.KEY]["stage"], "运输")

    def test_cannot_depart_with_unknown_channel(self):
        b = E.TaskBoard()
        b.apply_timeline_row(self._row("08:00:00", "待确认", "未知", False))
        ok, why = b.request_departure(*self.KEY)
        self.assertFalse(ok); self.assertIn("未知", why)

    def test_illegal_transition_detected(self):
        b = E.TaskBoard()
        b.apply_timeline_row(self._row("08:00:00", "待确认", "占用", False))
        ok = b.apply_timeline_row(self._row("08:00:10", "运输", "占用", True))
        self.assertFalse(ok)
        self.assertTrue(any("通道未清空" in v for v in b.violations))


class TestRiskBoard(unittest.TestCase):
    def _ev(self, **kw):
        base = {"runId": "DEMO-01", "taskId": "HAUL-01", "vehicleId": "TRUCK-01", "eventId": "PED-01",
                "capturedAt": "2026-01-01T08:02:00+08:00", "source": "test_fixture", "type": "行人横穿",
                "status": "active", "estimatedDistanceM": 5.2, "riskLevel": "warning"}
        base.update(kw)
        return base

    def test_active_cleared(self):
        b = E.RiskEventBoard()
        self.assertTrue(b.submit(self._ev()))
        self.assertFalse(b.submit(self._ev()))   # 重复 active
        self.assertTrue(b.submit(self._ev(status="cleared", estimatedDistanceM=None, riskLevel="none",
                                          capturedAt="2026-01-01T08:02:05+08:00")))
        self.assertEqual(len(b.active), 0)

    def test_cleared_with_distance_or_without_active_rejected(self):
        b = E.RiskEventBoard()
        self.assertFalse(b.submit(self._ev(status="cleared", estimatedDistanceM=3.0, riskLevel="none")))
        self.assertFalse(b.submit(self._ev(status="cleared", estimatedDistanceM=None, riskLevel="warning")))
        b.submit(self._ev())
        self.assertFalse(b.submit(self._ev(status="cleared", estimatedDistanceM=1.0, riskLevel="none")))

    def test_cabin_events_no_distance(self):
        b = E.RiskEventBoard()
        self.assertFalse(b.submit(self._ev(eventId="FAT-01", type="疲劳驾驶", estimatedDistanceM=2.0)))
        self.assertTrue(b.submit(self._ev(eventId="FAT-01", type="疲劳驾驶", estimatedDistanceM=None)))
        self.assertFalse(b.submit(self._ev(eventId="ROCK-01", type="落石占道", estimatedDistanceM=4.0)))
        self.assertTrue(b.submit(self._ev(eventId="ROCK-01", type="落石占道", estimatedDistanceM=None)))

    def test_make_risk_event_rules(self):
        ev = E.make_risk_event("R", "T", "V", "PED-1", "2026-01-01T08:00:00+08:00", "camera", "行人横穿",
                               True, distance_m=6.0, confidence=0.2)
        self.assertIsNone(ev["estimatedDistanceM"])   # 低置信 → 距离留空
        ev2 = E.make_risk_event("R", "T", "V", "PED-1", "2026-01-01T08:00:00+08:00", "synthetic_view", "行人横穿",
                                True, distance_m=6.0, confidence=0.9, distance_basis="sim_truth")
        self.assertIsNone(ev2["estimatedDistanceM"])  # 仿真真值不回填估距
        ev3 = E.make_risk_event("R", "T", "V", "PED-1", "2026-01-01T08:00:00+08:00", "camera", "行人横穿",
                                False, distance_m=6.0)
        self.assertEqual((ev3["estimatedDistanceM"], ev3["riskLevel"]), (None, "none"))

    def test_zone_intrusion(self):
        zone = [(300, 300), (700, 300), (800, 480), (200, 480)]
        inside = D("pedestrian", 400, 300, 480, 460, 0.8)   # 底边中点 (440,460) 在区内
        outside = D("pedestrian", 620, 100, 680, 180, 0.8)  # 底边中点 (650,180) 在区外
        low = D("pedestrian", 400, 300, 480, 460, 0.2)
        hits = E.zone_intrusion(zone, [inside, outside, low])
        self.assertEqual(hits, [inside])


class TestTelemetryLight(unittest.TestCase):
    def test_telemetry_no_cache_is_none_not_zero(self):
        case = {"case": "无缓存", "viewAt": "2026-01-01T08:09:01+08:00",
                "state": {"vehicleId": "TRUCK-01", "online": False, "stale": True, "properties": None, "sampleTime": None}}
        r = E.render_telemetry(case)
        self.assertTrue(all(v is None for v in r["fields"].values()))
        self.assertIsNone(r["lastUpdate"])

    def test_light_old_report_same_value_is_timeout(self):
        case = {"requestId": "LIGHT-03", "requestedAt": "2026-01-01T08:00:40+08:00",
                "command": {"paras": {"Light": "ON"}}, "cloudAccepted": True,
                "lastReport": {"sampleTime": "2026-01-01T08:00:07+08:00", "online": True,
                               "properties": {"lampSt": "ON"}}}
        self.assertEqual(E.evaluate_light(case)[0], "timeout")

    def test_light_rejected(self):
        case = {"requestedAt": "2026-01-01T08:00:50+08:00", "command": {"paras": {"Light": "ON"}},
                "cloudAccepted": False, "lastReport": None}
        self.assertEqual(E.evaluate_light(case)[0], "rejected")


if __name__ == "__main__":
    unittest.main(verbosity=2)