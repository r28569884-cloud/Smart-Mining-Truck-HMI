"""隔离的 Flask 双入口测试。仅使用临时库和内存车况。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock
from uuid import uuid4

from app import create_app
from domain import Problem, VEHICLE, iso
from gateways import MockGateway
from phone_adapter import make_front, private_pair
from team_api import FIELDS

HOST = "192.168.15.2"
PHONE = "192.168.15.3"
ADDRESS = "http://" + HOST + ":5082"
STATE = "/api/vehicle/state?vehicle_id=TRUCK-01"


def command():
    return {"request_id": "req-" + str(uuid4()), "vehicle_id": "TRUCK-01", "Light": "ON"}


class PhoneAdapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "lab.sqlite3"
        self.gw = MockGateway(delay=0)
        self.audit = Mock()
        self.bind()

    def bind(self):
        self.core = create_app(gateway=self.gw, db_path=self.db, token="X"*32)
        self.app = make_front(self.core, HOST, PHONE, self.audit)
        self.worker = self.app.extensions["phone_commands"]
        self.addCleanup(self.worker.join, 2)
        self.client = self.app.test_client()
        self.formal = self.core.test_client()
        self.auth = {"Authorization": "Bearer " + "X"*32}

    def get(self, url=STATE, *, ip=PHONE, **kwargs):
        return self.client.get(url, base_url=ADDRESS, environ_base={"REMOTE_ADDR": ip}, **kwargs)

    def send(self, data, *, ip=PHONE, **kwargs):
        return self.client.post("/api/light", base_url=ADDRESS, environ_base={"REMOTE_ADDR": ip},
                                json=data, **kwargs)

    def test_shared_read_and_scope(self):
        data = self.get().json
        self.assertEqual(data["source"], "mock")
        self.assertEqual(data["upstream_source"], "test_fixture")
        self.assertEqual(data["state"], "fresh")
        self.assertEqual(set(data["properties"]), set(FIELDS))
        latest = self.formal.get("/api/hmi/latest", headers=self.auth).json
        self.assertEqual(data["properties"], latest["properties"])
        self.assertEqual(data["sample_time"], latest["sampleTime"])
        self.assertEqual(self.get("/api/hmi/latest").status_code, 404)
        self.assertEqual(self.get("/team").status_code, 404)
        self.assertEqual(self.formal.get("/api/hmi/latest").status_code, 401)
        self.assertEqual(self.get(STATE+"&vehicle_id=other").status_code, 400)

    def test_only_trusted_pair(self):
        private_pair(HOST, PHONE)
        for peer in (HOST,"192.168.25.2","127.0.0.1","1.1.1.1"):
            with self.assertRaises(ValueError):
                private_pair(HOST,peer)
        self.assertEqual(self.get(ip=HOST).status_code, 200)
        self.assertEqual(self.send(command(),ip=HOST).status_code, 403)
        self.assertEqual(self.get(ip="192.168.15.9", headers={"X-Forwarded-For": PHONE}).status_code, 403)
        for headers in ({"Host":HOST+":5080"}, {"Origin":"http://localhost:5080"},
                        {"Sec-Fetch-Site":"cross-site"}):
            self.assertEqual(self.send(command(),headers=headers).status_code, 403)
        self.assertEqual(self.core.extensions["vehicle"].journal.commands(), [])

    def test_reject_malformed_and_throttle(self):
        for data in (dict(command(),Light="BAD"),dict(command(),other="x"),dict(command(),vehicle_id="TRUCK-02")):
            self.assertEqual(self.send(data).status_code,400)
        raw = b'{"Light":"OFF","Light":"ON"}'
        res = self.client.post("/api/light",base_url=ADDRESS,environ_base={"REMOTE_ADDR":PHONE},
                               data=raw,content_type="application/json")
        self.assertEqual(res.status_code,400)
        self.assertEqual(self.send(command()).status_code,429)
        self.assertEqual(self.core.extensions["vehicle"].journal.commands(), [])

    def test_async_shared_history_and_idempotency(self):
        entered, done = Event(), Event()
        real = self.gw.send
        def delayed(target):
            entered.set()
            if not done.wait(3):
                raise AssertionError("POST 等待设备响应")
            real(target)
        self.gw.send = Mock(side_effect=delayed)
        body = command()
        try:
            first = self.send(body)
            self.assertEqual(first.status_code,202)
            self.assertEqual(first.json,dict(accepted=True,request_id=body["request_id"]))
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.get().json["properties"]["lampSt"],"OFF")
            self.assertEqual(self.send(body).status_code,202)
            self.assertEqual(self.send(command()).status_code,409)
        finally:
            done.set()
            self.worker.join(3)
        self.assertEqual(self.get().json["properties"]["lampSt"],"ON")
        items = self.formal.get("/api/hmi/commands",headers=self.auth).json["items"]
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["status"],"confirmed")
        self.assertEqual(items[0]["client"],"android")
        self.assertEqual(items[0]["requestId"],body["request_id"])
        self.assertGreater(items[0]["confirmedSampleTime"],items[0]["sentAt"])
        self.bind()
        self.assertEqual(self.send(body).status_code,202)
        self.assertEqual(self.send(dict(body,Light="OFF")).status_code,409)
        self.gw.send.assert_called_once_with("ON")

    def test_failure_never_sets_lamp(self):
        self.gw.fault="reject"
        body=command()
        self.assertEqual(self.send(body).status_code,202)
        self.worker.join(2)
        self.assertEqual(self.send(body).status_code,502)
        self.assertEqual(self.get().json["properties"]["lampSt"],"OFF")
        self.assertEqual(self.formal.get("/api/hmi/commands",headers=self.auth).json["items"][0]["status"],
                         "rejected")

    def test_offline_and_stale(self):
        self.gw.send = Mock()
        for settings in (dict(online=False),dict(online=True,fault="stale")):
            self.gw.configure(dict(settings, vehicle_id=VEHICLE),60)
            state=self.get().json
            self.assertFalse(state["online"])
            self.assertIsNone(state["properties"])
            self.assertEqual(self.send(command()).status_code,409)
        self.gw.send.assert_not_called()

    def test_preflight_and_alias(self):
        # 模拟实板驱动的内存测试替身。无云端客户端和外网请求。
        self.gw.source = "iotda"
        self.gw.public_device = "BENCH"
        self.gw.public_vehicle = "TRUCK-01"
        self.gw.preflight = Mock(side_effect=Problem(409,"not_ready","等待稳定"))
        self.gw.send=Mock()
        self.bind()
        self.assertEqual(self.get().json["deviceId"],"BENCH")
        reply = self.send(command())
        self.assertEqual(reply.status_code,409)
        self.assertEqual(reply.json["reason"],"等待稳定")
        self.gw.preflight.assert_called_once_with("ON")
        self.gw.send.assert_not_called()

    def test_scene_from_formal_backend(self):
        def submit(uri, body):
            reply=self.formal.post("/api/mine/"+uri,json=body,headers=self.auth)
            self.assertEqual(reply.status_code,201,reply.json)
        ids = dict(vehicleId="TRUCK-01",runId="RUN",taskId="TASK")
        submit("tasks",ids)
        submit("tasks/TASK/progress",dict(ids,revision=1,stage="待确认",channel="占用"))
        submit("hazard-events",dict(ids,eventId="EVENT",capturedAt=iso(),source="test_fixture",
                                    type="行人横穿",status="active",riskLevel="danger",estimatedDistanceM=2))
        status=self.get().json
        self.assertEqual(status["stage"],"待确认")
        self.assertEqual(status["scene_source"],"simulation")
        self.assertEqual(status["risk"]["level"],"高风险")
        self.assertEqual(status["risk"]["estimated_distance_m"],2)


if __name__=="__main__":
    unittest.main()
