"""v3.0 规则测试。所有框均为规则输入样例，不代表模型识别准确率。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carout import AdasMonitorV11, AdasMonitorV20, AdasMonitorV30
from carout.types import Detection


def box(label="bicycle", bottom=200, conf=0.9):
    return Detection(label, 100, 50, 200, bottom, conf)


class TestV3(unittest.TestCase):
    def setUp(self):
        self.monitor = AdasMonitorV30()

    def frame(self, *dets):
        return self.monitor.update(dets, None, 600, 300, True, False, False, False, 0)

    def step(self, timestamp, *dets):
        return self.monitor.events(dets, 600, 300, timestamp)

    def test_labels_voices_and_boundary(self):
        expected = {
            "pedestrian": ("行人", 3, "f_adas_ped"),
            "bicycle": ("自行车", 2, "f_adas_road"),
            "motorcycle": ("摩托车", 2, "f_adas_road"),
            "vehicle": ("车辆", 2, "f_adas_road"),
            "animal": ("动物", 3, "f_adas_animal"),
            "roadblock": ("交通锥", 2, "f_adas_road"),
            "pothole": ("坑洞", 2, "f_adas_pothole"),
        }
        for label, (name, level, voice) in expected.items():
            with self.subTest(label=label):
                alert, = self.frame(box(label, bottom=200, conf=0.30))
                self.assertTrue(alert.text.startswith(name))
                self.assertEqual((alert.level, alert.tag), (level, voice))
                self.assertEqual(self.frame(box(label, bottom=201))[0].level, 3)
        self.assertEqual(self.frame(box("rockfall"), box("person")), [])
        self.assertEqual(AdasMonitorV11().risk_of(box(), 300), 0)
        self.assertEqual(AdasMonitorV20().risk_of(box(), 300), 0)

    def test_invalid_inputs_and_blank_frame_artifact(self):
        bad = [box(conf=0.299), box(conf=float("nan")), box(conf=1.01),
               box(bottom=50), box(bottom=float("inf")), box(bottom=float("nan")),
               Detection("vehicle", 610, 10, 620, 30),
               Detection("motorcycle", 0, 0, 588, 294)]
        self.assertEqual(self.frame(*bad), [])
        self.assertEqual(self.step(1, *bad), [])
        self.assertEqual(self.step(2, *bad), [])
        self.assertEqual(self.frame(Detection("motorcycle", -1, 0, 587, 300))[0].level, 3)
        self.assertEqual(self.frame(Detection("vehicle", 0, 0, 600, 300))[0].level, 3)

    def test_distance_and_approach_still_work(self):
        def update(dets, ts):
            return self.monitor.update(dets, None, 600, 300, False, True, False, True, ts)

        self.assertEqual(update([box("pedestrian")], 0)[0].kinds, "行人测距")
        self.assertEqual(update([box("animal")], 50)[0].kinds, "动物测距")
        self.assertEqual(update([box("vehicle"), box("bicycle"), box("roadblock")], 100), [])
        for i, bottom in enumerate((215, 236, 270, 300)):
            alarms = update([box("vehicle", bottom=bottom)], 200 + i * 100)
        self.assertEqual([a.kinds for a in alarms], ["碰撞预警"])
        self.monitor.reset()
        self.assertEqual(self.monitor.ttc_level, 0)

    def test_clipped_height_does_not_produce_distance(self):
        clipped = [box("pedestrian", 300), Detection("animal", 10, -10, 110, 150)]
        alerts = self.monitor.update(clipped, None, 600, 300, True, True, False, False, 0)
        self.assertEqual([a.kinds for a in alerts], ["车外风险"])

    def test_activation_peak_clear_and_reentry(self):
        self.assertEqual(self.step(0, box(), box()), [])
        self.assertEqual(self.step(0, box()), [])
        self.assertEqual(self.step(10, box()), [
            dict(label="bicycle", state="active", level=2, eventId="bicycle-10")])
        self.assertEqual(self.step(20, box(), box(bottom=201)), [
            dict(label="bicycle", state="escalated", level=3, eventId="bicycle-10")])
        for t, bottom in ((30, 200), (40, 201)):
            self.assertEqual(self.step(t, box(bottom=bottom)), [])
        self.assertEqual(self.step(50), [])
        self.assertEqual(self.step(60), [])
        self.assertEqual(self.step(70), [
            dict(label="bicycle", state="cleared", level=0, eventId="bicycle-10")])
        self.assertEqual(self.step(80), [])
        self.assertEqual(self.step(90, box()), [])
        self.assertEqual(self.step(100, box())[0]["eventId"], "bicycle-100")

    def test_independent_classes_order_and_max_risk(self):
        labels = "pedestrian bicycle motorcycle vehicle animal roadblock pothole".split()
        dets = [box(x) for x in reversed(labels) if x != "pedestrian"]
        dets += [Detection("pedestrian", 380, 40, 450, 210), box("roadblock", bottom=220)]
        self.assertEqual(self.step(1, *dets), [])
        active = self.step(2, *dets)
        self.assertEqual([x["label"] for x in active], labels)
        self.assertEqual([x["level"] for x in active], [3, 2, 2, 2, 3, 3, 2])
        for t in (3, 4):
            self.assertEqual(self.step(t, box("vehicle")), [])
        cleared = self.step(5, box("vehicle"))
        self.assertEqual([x["label"] for x in cleared], [x for x in labels if x != "vehicle"])
        self.assertTrue(all(x["state"] == "cleared" for x in cleared))

    def test_overlapping_cone_and_person(self):
        users = [box("pedestrian")]
        cones = [box("roadblock", bottom=205)]
        # Red jacket: never suppress the pedestrian or announce a second cone on top of it.
        for t in (1, 2):
            result = self.monitor.events_by_model(users, cones, 600, 300, t)
        self.assertEqual([e["label"] for e in result], ["pedestrian"])
        for t in (3, 4):
            result = self.monitor.events_by_model([], cones, 600, 300, t)
        self.assertEqual([e["label"] for e in result], ["roadblock"])

    def test_missing_or_out_of_order_frames(self):
        self.assertEqual(self.step(10, box()), [])
        self.assertEqual(self.step(9, box()), [])
        self.assertEqual(self.monitor.events(None, 600, 300, 11), [])
        self.assertEqual(self.step(11, box())[0]["state"], "active")
        self.assertEqual(self.step(12), [])
        self.assertEqual(self.step(12), [])
        self.assertEqual(self.monitor.events(None, 600, 300, 13), [])
        self.assertEqual(self.step(14), [])
        self.assertEqual(self.step(15)[0]["state"], "cleared")

    def test_gap_and_reset(self):
        self.assertEqual(self.step(0, box()), [])
        self.assertEqual(self.step(1001, box()), [])
        self.assertEqual(self.step(2001, box())[0]["state"], "active")
        for t in (2100, 2200, 3201, 3300):
            self.assertEqual(self.step(t), [])
        self.assertEqual(self.step(3400)[0]["state"], "cleared")
        self.step(3500, box())
        self.monitor.reset()
        self.assertEqual(self.step(0, box()), [])
        self.assertEqual(self.step(50, box())[0]["eventId"], "bicycle-50")
        self.monitor.reset()
        for t in (0, 1, 2):
            self.assertEqual(self.step(t), [])

    def test_streams_skip_independently_and_ignore_wrong_model(self):
        def step(t, users=None, hazards=None):
            return self.monitor.events_by_model(users, hazards, 600, 300, t)

        bike, cone = [box()], [box("roadblock")]
        self.assertEqual(step(0, users=cone, hazards=bike), [])
        self.assertEqual(step(10, users=bike), [])
        self.assertEqual(step(10, hazards=cone), [])
        self.assertEqual(step(20, users=bike)[0]["eventId"], "bicycle-20")
        self.assertEqual(step(20, hazards=cone)[0]["eventId"], "roadblock-20")
        self.assertEqual(step(30, users=[]), [])
        self.assertEqual(step(40, users=[]), [])
        self.assertEqual(step(50, users=[]), [
            dict(label="bicycle", state="cleared", level=0, eventId="bicycle-20")])
        self.assertEqual(step(60, hazards=cone), [])


if __name__ == "__main__":
    unittest.main()
