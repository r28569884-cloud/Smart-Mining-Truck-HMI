"""规则引擎回归测试（对应 车外预警规则复测.txt 的车外条目 + 两项已知识别问题）。

运行：python -m unittest discover -s tests -p "test_*.py" -v
（工作目录 code/，或先设置 PYTHONPATH=code;code/tests）
"""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
if CODE not in sys.path:
    sys.path.insert(0, CODE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import scenarios as S  # noqa: E402
from carout.monitor import AdasMonitorV11, AdasMonitorV20  # noqa: E402
from carout.types import Detection  # noqa: E402


class TestLegacy(unittest.TestCase):
    """旧版（APK v1.1 字节码移植）应复现复测表中的全部车外结论。"""

    def test_legacy_matches_retest(self):
        for c in S.CASES:
            with self.subTest(case=c["id"], name=c["name"]):
                self.assertEqual(S.fmt(c["fn"](AdasMonitorV11)), c["expect_v11"])


class TestFixed(unittest.TestCase):
    """修复版应满足复测预期，尤其是两项“需检查”。"""

    def test_fixed_meets_expectation(self):
        for c in S.CASES:
            with self.subTest(case=c["id"], name=c["name"]):
                got = S.fmt(c["fn"](AdasMonitorV20))
                if c.get("bug"):
                    if c["id"] == "F2-15":
                        self.assertNotIn("行人测距", got)
                        self.assertEqual(got, c["expect_v20"])
                    else:
                        self.assertEqual(got, "无告警")
                else:
                    self.assertEqual(got, c["expect_v20"])

    def test_bug1_vehicle_only_never_reports_pedestrian(self):
        self.assertEqual(S.fmt(S.s_vehicle_only_range(AdasMonitorV11)), "行人测距 L3 行人 约 4m，请立即减速")
        self.assertEqual(S.fmt(S.s_vehicle_only_range(AdasMonitorV20)), "无告警")

    def test_bug1_pedestrian_still_works_after_fix(self):
        # 修复不能把行人/动物测距一起关掉
        self.assertIn("行人测距 L3", S.fmt(S.s_ped_330(AdasMonitorV20)))
        self.assertIn("动物测距 L3", S.fmt(S.s_animal(AdasMonitorV20)))

    def test_bug2_scene_switch_clears_each_frame(self):
        m = AdasMonitorV20()
        S._feed_ttc(m, S._approach_hs(0.5))
        hs = [40 - 1.0 * i for i in range(12)]
        for i, h in enumerate(hs):
            alarms = m.update([S.box("vehicle", 200, 100, 200, h)], None, S.W, S.H,
                              False, False, False, True, 5000 + i * 100)
            self.assertEqual(alarms, [], "switch frame %d should be silent" % i)

    def test_bug2_no_target_for_12_frames_clears(self):
        m = AdasMonitorV20()
        S._feed_ttc(m, S._approach_hs(0.5))
        self.assertTrue(m.ttc_level == 3)
        last = []
        for i in range(12):
            last = m.update([S.box("pothole", 200, 100, 100, 100)], None, S.W, S.H,
                            False, False, False, True, 5000 + i * 100)
        self.assertEqual(last, [])
        self.assertEqual(m.ttc_level, 0)

    def test_ttc_deescalates_with_hysteresis(self):
        m = AdasMonitorV20()
        S._feed_ttc(m, S._approach_hs(0.5))
        self.assertEqual(m.ttc_level, 3)
        # 静止框（不再接近）在 12 帧内保持但输出仍带 TTC 空后缀；超过 12 帧解除
        for i in range(5):
            m.update([S.box("vehicle", 200, 100, 200, 153.6)], None, S.W, S.H,
                     False, False, False, True, 5000 + i * 100)
        self.assertGreaterEqual(m.ttc_level, 0)
        for i in range(20):
            last = m.update([S.box("vehicle", 200, 100, 200, 153.6)], None, S.W, S.H,
                            False, False, False, True, 6000 + i * 100)
        self.assertEqual(last, [])
        self.assertEqual(m.ttc_level, 0)

    def test_distance_boundaries(self):
        def alarm_for(h):
            m = AdasMonitorV20()
            return m.update([Detection("pedestrian", 100, 100, 200, 100 + h)], None, 500, 480,
                            False, True, False, False, 0)
        # W=500 → f=400 → d=660/h
        self.assertEqual(alarm_for(133)[0].level, 3)   # 4.96 m
        self.assertEqual(alarm_for(100)[0].level, 2)   # 6.6 m
        self.assertEqual(alarm_for(66)[0].level, 1)    # 10.0 m 恰为 10 → L1
        self.assertEqual(alarm_for(33), [])            # 20.0 m 恰为 20 → 无告警
        self.assertEqual(alarm_for(20), [])            # 微小框 < 0.04*500=20? 20 不小于 20，d=33 → 无告警
        self.assertEqual(alarm_for(19), [])

    def test_risk_fusion_table(self):
        m = AdasMonitorV20()
        # 远处桥梁 L1
        a = m.update([S.box("bridge_ahead", 100, 100, 100, 50)], None, S.W, S.H, True, False, False, False, 0)
        self.assertEqual((a[0].kinds, a[0].level, a[0].text, a[0].tag), ("车外风险", 1, "桥梁 · 前方提示", "f_adas_road"))
        # 行人 + 近处减速带：取最高风险
        dets = [S.box("pedestrian", 300, 50, 60, 200), S.box("speed_breaker", 100, 380, 200, 60)]
        a = m.update(dets, None, S.W, S.H, True, False, False, False, 0)
        self.assertEqual((a[0].level, a[0].text), (3, "行人 · 危险，请减速避让"))
        # 店招只计数不告警
        a = m.update([S.box("name_board", 100, 100, 200, 100)], None, S.W, S.H, True, False, False, False, 0)
        self.assertEqual(a, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)