"""只解析本机测试数据，测试期间禁用真实 MQTT 客户端。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simulator import NODE, SERVICE, parse_light, read_key, read_report


class SimulatorTests(unittest.TestCase):
    def test_private_key_requires_explicit_path(self):
        with self.assertRaises(ValueError):
            read_key(None)

    def test_device_node_is_local_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", MINE_DEVICE_NODE="demo-other"):
            key = Path(tmp) / 'fake.json'
            key.write_text(json.dumps(dict(device_id="fictional_demo-other", secret="dummy")), encoding='utf-8')
            self.assertEqual(read_key(key)[0], "fictional_demo-other")
            self.assertEqual(NODE, "DEMO-DEVICE-01")
            key.write_text(json.dumps(dict(device_id="fictional_" + NODE, secret="dummy")), encoding='utf-8')
            with self.assertRaises(ValueError):
                read_key(key)

    def setUp(self):
        self.enterContext(patch.dict("os.environ", MINE_DEVICE_NODE=NODE))
        stop = patch('simulator.mqtt.Client', side_effect=AssertionError('离线测试禁止网络连接'))
        stop.start()
        self.addCleanup(stop.stop)
        self.device = 'demo_' + NODE
        self.values = {'Temp':22, 'Humi':44, 'lampSt':'OFF'}
        self.stamp = '20261223T092324Z'
        self.reported = {'properties':self.values, 'event_time':self.stamp}
        self.svc = {'service_id':SERVICE, 'reported':self.reported,
                    'desired':{'properties':{'lampSt':'ON'}}}
        self.doc = {'object_device_id':self.device, 'shadow':[self.svc]}

    def test_commands_are_limited_to_light(self):
        command = {'service_id':SERVICE, 'command_name':'Light', 'paras':{'Light':'ON'}}
        for value in ('ON','OFF','on','Off',1,False,'',None):
            payload = {**command, 'paras':{'Light':value}}
            self.assertEqual(parse_light(json.dumps(payload)), value if value in ('ON','OFF') else None)
        for payload in ({**command,'command_name':'CarSpeed'}, {**command,'service_id':'Other'},
                        {**command,'paras':{'lampSt':'ON'}}, [], None):
            self.assertIsNone(parse_light(json.dumps(payload)))
        self.assertIsNone(parse_light(b'{broken'))

    def test_reported_has_priority_over_desired(self):
        self.doc['shadow'].insert(0, {'service_id':'Other', 'reported':{}})
        result = read_report(json.dumps(self.doc), self.device)
        self.assertEqual(result, dict(self.values, event_time=self.stamp))
        self.svc.pop('reported')
        self.assertIsNone(read_report(json.dumps(self.doc), self.device))

    def test_shadow_is_for_one_device_and_one_service(self):
        self.assertIsNone(read_report(json.dumps(self.doc),'other'))
        self.svc['service_id'] = 'other'
        self.assertIsNone(read_report(json.dumps(self.doc),self.device))
        for value in ('{}','[]','null','{broken'):
            self.assertIsNone(read_report(value, self.device))

    def test_incomplete_properties_and_missing_time(self):
        self.values['LampST'] = self.values.pop('lampSt')
        self.assertIsNone(read_report(json.dumps(self.doc), self.device))
        self.values['lampSt'] = 'OFF'
        self.reported.pop('event_time')
        self.assertIsNone(read_report(json.dumps(self.doc), self.device))

    def test_wrong_node_and_empty_device_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sample.txt'
            for device, secret in [('not-this-node', 'fictional'), (self.device, ' ')]:
                path.write_text(json.dumps(dict(device_id=device, secret=secret)), encoding='utf-8')
                with self.assertRaises(ValueError) as caught:
                    read_key(path)
                self.assertNotIn('fictional', str(caught.exception))
            path.write_text(json.dumps(dict(device_id=self.device, secret='dummy')), encoding='utf-8-sig')
            self.assertEqual(read_key(path), (self.device, 'dummy'))


if __name__ == '__main__':
    unittest.main()
