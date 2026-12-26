"""严格离线。用合成串口、SDK 与 MQTT 替身通过正式车况接口和同一份 SQLite 日志。"""
from datetime import timedelta
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch
from uuid import uuid4

from app import create_app
from domain import VEHICLE, iso, now
from gateways import HuaweiGateway
from phone_adapter import make_front


HOST = "192.168.51.10"
PHONE = "192.168.51.11"
REQUIRED = ("serial", "paho", "huaweicloudsdkiotda", "huaweicloudsdkcore")


def board_state(**changes):
    props = dict(Temp=21, Humi=48, Lumi=30, carSpd=0, btrNum=92, elecST=10,
                 doorSt="OFF", egnSt="OFF", lampSt="OFF", condiStr="OFF",
                 demiStr="OFF", faceStr="OFF", wheelSt="0000001", fenDegree="1",
                 tempDegree="20", carstaStr="1", traffic="ENGIN")
    return {**props, **changes}


def serial_data(rx, **changes):
    props = {k: str(v) for k, v in board_state(**changes).items()}
    raw = json.dumps({"services": [{"service_id": "SmartCockpit", "properties": props}]})
    return (f"[DIAG] can72a=0 canRx={rx}\r\n"
            "-------------------- create JSON tree -------------------\r\n"
            f"{raw}\r\n--------------------create JSON tree -------------------\r\n").encode("ascii")


def response(**fields):
    return SimpleNamespace(to_json_object=lambda: fields)


@unittest.skipUnless(all(find_spec(package) for package in REQUIRED), "需安装台架离线依赖")
class BenchIntegration(unittest.TestCase):
    def setUp(self):
        from bench_gateway import BenchGateway

        self.enterContext(patch.dict("os.environ", MINE_DEVICE_NODE=VEHICLE))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("禁止网络")))
        self.enterContext(patch("serial.Serial", side_effect=AssertionError("禁止硬件")))
        tmp = self.enterContext(TemporaryDirectory())
        self.events = []
        self.polled, self.sent, self.responded = Event(), Event(), Event()
        self.device = "fixture_" + VEHICLE
        self.props = board_state()
        self.when = iso(now() - timedelta(seconds=2))
        self.cloud_code = None
        self.keep_old = False
        self.lamp, self.mqtt = Mock(), Mock()
        self.mqtt.subscribe.return_value = (0, 1)
        self.mqtt.loop.side_effect = self.loop
        self.mqtt.publish.side_effect = self.publish
        cfg = dict(host="example.st1.iotda-app.cn-north-4.myhuaweicloud.com",
                   device_id=self.device, instance_id="fixture", project_id="0"*32,
                   ak="example", sk="example")
        # 使用真实的 SDK 请求对象。替换客户端构造器，禁止建立网络连接。
        with patch("huaweicloudsdkiotda.v5.IoTDAClient.new_builder", side_effect=Mock):
            reader, writer = HuaweiGateway(cfg), HuaweiGateway(cfg)
        reader.query_client.show_device.return_value = response(device_id=self.device, status="ONLINE")
        reader.query_client.show_device_shadow.side_effect = self.shadow
        self.send = writer.command_client.create_command
        self.send.side_effect = self.command
        self.gw = BenchGateway(reader, writer, self.lamp, self.audit)
        self.gw.verify_seconds = 2.5
        core = create_app(gateway=self.gw, db_path=Path(tmp)/"bench.db", token="x"*32)
        self.formal = core.test_client()
        side = make_front(core, HOST, PHONE, self.audit)
        self.client = side.test_client()
        self.worker = side.extensions["phone_commands"]
        self.phone = dict(base_url="http://"+HOST+":5082", environ_base={"REMOTE_ADDR": PHONE})
        self.data = dict(vehicle_id="TRUCK-01", Light="ON", request_id="req-"+str(uuid4()))
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.responded.set()
        self.gw.closed.set()
        self.gw.wake.set()
        if self.gw.poller:
            self.gw.poller.join(2)
        self.worker.join(4)

    def audit(self, kind, **fields):
        self.events.append(kind)
        if kind == "shadow":
            self.polled.set()

    def shadow(self, request):
        return response(device_id=self.device, shadow=[dict(
            service_id="SmartCockpit", reported=dict(event_time=self.when, properties=self.props))])

    def command(self, request):
        self.command_body = request.body.to_dict()
        self.sent.set()
        if not self.responded.wait(4):
            raise AssertionError("没有收到 MQTT 应答")
        return response(response={"result_code": self.cloud_code})

    def loop(self, **kwargs):
        if not self.gw.net:
            self.mqtt.on_subscribe(None, None, 1, [SimpleNamespace(is_failure=False)], None)
        return 0

    def publish(self, topic, payload, qos, retain):
        self.assertEqual((qos, retain), (1, False))
        doc = json.loads(payload)
        if topic == self.gw.base+"properties/report":
            self.assertEqual(doc["services"][0]["service_id"], "SmartCockpit")
            props = doc["services"][0]["properties"]
            self.assertEqual(len(props), 17)
            if not self.keep_old and props != self.props:
                self.props = props
                self.when = iso(now()+timedelta(milliseconds=10))
        elif topic.startswith(self.gw.base+"commands/response/request_id="):
            if topic.endswith("=test"):
                self.cloud_code = doc["result_code"]
                self.responded.set()
        else:
            self.fail("意外的上行主题")
        return SimpleNamespace(rc=0, mid=1, is_published=lambda: True)

    def receive(self, rid="test", payload=None, retain=False):
        data = payload if payload is not None else json.dumps(self.command_body).encode("ascii")
        msg = SimpleNamespace(topic=self.gw.base+"commands/request_id="+rid, payload=data, retain=retain)
        self.mqtt.on_message(None, None, msg)

    def get(self):
        return self.client.get("/api/vehicle/state?vehicle_id=TRUCK-01", **self.phone)

    def post(self):
        return self.client.post("/api/light", json=self.data, **self.phone)

    def history(self):
        result = self.formal.get("/api/hmi/commands", headers={"Authorization": "Bearer "+"x"*32})
        self.assertEqual(result.status_code, 200)
        return result.json["items"]

    def prime(self):
        self.gw.bind(self.mqtt)
        self.gw.update(board_state(), 17)
        self.gw.update(board_state(), 17)
        self.gw.shadow = self.gw.reader.read()

    def start(self):
        self.assertEqual(self.get().json["properties"]["lampSt"], "OFF")
        res = self.post()
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.json, {"accepted": True, "request_id": self.data["request_id"]})
        self.assertTrue(self.sent.wait(3))
        self.assertEqual(self.command_body, dict(service_id="SmartCockpit", command_name="Light",
                                                  paras={"Light": "ON"}))
        self.lamp.light.assert_not_called()

    def test_phone_to_formal_journal_through_full_uart_loop(self):
        def serve():
            self.assertTrue(self.polled.wait(2))
            self.start()
            self.assertEqual(self.post().status_code, 202)
            self.assertEqual(self.get().json["properties"]["lampSt"], "OFF")
            self.receive()
            self.receive()  # 同一 MQTT 命令重投。

        def reads():
            yield serial_data(17)
            yield serial_data(17)
            yield serial_data(17)
            self.lamp.light.assert_called_once_with("OFF")
            yield serial_data(17)
            self.lamp.light.assert_called_once_with("OFF")
            yield serial_data(18)
            self.assertEqual(self.lamp.light.call_args_list, [call("OFF"), call("ON")])
            self.assertFalse(self.responded.is_set())
            yield serial_data(19, lampSt="ON")
            self.worker.join(4)
            self.assertEqual(self.cloud_code, 0)
            self.assertEqual(self.get().json["properties"]["lampSt"], "ON")
            self.assertEqual(self.post().status_code, 202)
            self.gw.closed.set()
            yield b""

        uart = Mock()
        uart.read.side_effect = reads()
        self.gw.run(uart, lambda: self.mqtt, serve)
        uart.write.assert_not_called()
        self.send.assert_called_once()
        self.lamp.close.assert_called_once()
        self.mqtt.disconnect.assert_called_once()
        entry, = self.history()
        self.assertEqual((entry["client"], entry["status"], entry["requestId"]),
                         ("android", "confirmed", self.data["request_id"]))
        self.assertEqual(entry["observedLamp"], "ON")
        self.assertTrue(entry["cloudAccepted"])
        self.assertGreater(entry["confirmedSampleTime"], entry["sentAt"])
        self.assertEqual([e for e in self.events if e in ("mqtt_light", "baseline", "lamp_sent",
                                                          "board_ack", "cloud_ack")],
                         ["mqtt_light", "baseline", "lamp_sent", "board_ack", "cloud_ack"])

    def test_bad_frame_cannot_lend_counter_to_later_sample(self):
        def serve():
            self.assertTrue(self.polled.wait(2))
            self.start()
            self.receive()
        def reads():
            yield serial_data(17)
            yield serial_data(17)
            yield serial_data(17).replace(b"SmartCockpit", b"wrong")
            yield serial_data(17).split(b"\n", 1)[1]
            self.worker.join(3)
            self.assertIsNone(self.gw.rx)
            self.gw.closed.set()
            yield b""
        uart = Mock()
        uart.read.side_effect = reads()
        self.gw.run(uart, lambda: self.mqtt, serve)
        self.assertEqual(self.cloud_code, 1)
        self.lamp.light.assert_not_called()

    def test_speed_display_without_can_or_diagnostics(self):
        from bench_gateway import BenchGateway
        from domain import Problem
        self.gw = BenchGateway(self.gw.reader, self.gw.writer, None, self.audit)
        front = create_app(gateway=self.gw, token="z"*32,
                           db_path=Path(self.enterContext(TemporaryDirectory()))/"speed.db")
        self.client = make_front(front, HOST, PHONE, self.audit).test_client()
        def serve():
            self.assertTrue(self.polled.wait(2))
            self.assertEqual(self.client.get("/healthz", **self.phone).json["mode"], "telemetry")
            self.assertEqual(self.get().json["properties"]["carSpd"], 41)
            local = front.test_client().get("/api/hmi/latest", headers={"Authorization": "Bearer "+"z"*32})
            self.assertIs(local.json["telemetryOnly"], True)
            self.assertEqual(self.post().status_code, 403)
            with self.assertRaises(Problem) as exc:
                self.gw.send("ON")
            self.assertEqual(exc.exception.code, "telemetry_only")
            self.gw.closed.set()
        uart = Mock()
        uart.read.side_effect = [serial_data(1, carSpd=41).split(b"\n", 1)[1], b""]
        self.gw.run(uart, lambda: self.mqtt, serve)
        self.mqtt.subscribe.assert_not_called()
        self.send.assert_not_called()
        uart.write.assert_not_called()
        self.mqtt.disconnect.assert_called_once()

    def test_never_confirms_without_new_shadow(self):
        self.prime()
        self.keep_old = True
        self.gw.verify_seconds = .08
        self.start()
        self.receive()
        self.gw.update(board_state(), 17)
        self.gw.update(board_state(), 18)
        new = board_state(lampSt="ON")
        self.assertTrue(self.gw.update(new, 19))
        self.gw.report(new, forced=True)
        self.worker.join(3)
        self.assertEqual(self.cloud_code, 0)
        self.assertEqual(self.get().json["properties"]["lampSt"], "OFF")
        entry, = self.history()
        self.assertEqual((entry["status"], entry["error"]), ("timeout", "readback_timeout"))
        self.assertIsNone(entry["confirmedSampleTime"])
        self.assertEqual(self.post().status_code, 504)
        self.send.assert_called_once()

    def test_reject_offline_stale_and_moving(self):
        self.prime()
        self.gw.net = False
        self.assertIsNone(self.get().json["properties"])
        self.assertEqual(self.post().status_code, 409)
        self.gw.net = True
        self.gw.shadow["sample_time"] = iso(now()-timedelta(seconds=25))
        self.assertEqual(self.post().status_code, 409)
        self.gw.shadow = self.gw.reader.read()
        for changes in (dict(carSpd=5), dict(egnSt="ON")):
            self.gw.update(board_state(**changes), 17)
            self.assertEqual(self.post().status_code, 409)
        self.send.assert_not_called()
        self.lamp.light.assert_not_called()

    def test_malformed_unmatched_or_retained_command_never_operates(self):
        self.prime()
        self.start()
        self.receive(retain=True)
        self.receive("other", b'{"service_id":"SmartCockpit","command_name":"Light","paras":{"Light":"OFF"}}')
        self.receive("bad", b'{"service_id":"SmartCockpit","command_name":"Light","paras":{"Light":"ON","Light":"ON"}}')
        self.receive("extra", b'{"service_id":"SmartCockpit","command_name":"Light","paras":{"Light":"ON","other":1}}')
        self.receive("unknown", b'{"service_id":"Other","command_name":"Light","paras":{"Light":"ON"}}')
        self.gw.update(board_state(), 17)
        self.lamp.light.assert_not_called()
        self.assertNotIn("mqtt_light", self.events)
        self.receive()
        self.gw.update(board_state(egnSt="ON"), 17)
        self.worker.join(3)
        self.lamp.light.assert_not_called()
        self.assertEqual(self.cloud_code, 1)
        self.assertEqual(self.history()[0]["status"], "rejected")

    def test_busy_bus_blocks_second_step(self):
        self.prime()
        self.start()
        self.receive()
        self.gw.update(board_state(), 17)
        self.gw.update(board_state(), 20)
        self.worker.join(3)
        self.lamp.light.assert_called_once_with("OFF")
        self.assertEqual(self.cloud_code, 1)
        self.assertIsNone(self.history()[0]["confirmedSampleTime"])

    def test_cloud_success_alone_cannot_confirm(self):
        self.prime()
        self.cloud_code = 0
        self.responded.set()
        self.start()
        self.worker.join(3)
        self.assertEqual(self.history()[0]["error"], "device_rejected")
        self.lamp.light.assert_not_called()


if __name__ == "__main__":
    unittest.main()
