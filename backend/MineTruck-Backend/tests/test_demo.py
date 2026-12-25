"""离线检查云端控制的限制和报告数据。测试不使用本机的任何密钥。"""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock

from app import create_app
from cloud_demo import SimulationGateway
from domain import Problem, iso, now, parse_time

DATA = Path(__file__).resolve().parent / 'fixtures'


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.cloud, self.local = Mock(), Mock()
        self.stop = threading.Event()
        self.sim = SimulationGateway(self.cloud, self.local, self.stop)
        self.values = dict(Temp=22, Humi=44, lampSt='OFF')
        self.sample = dict(online=True, properties=self.values, sample_time=iso(), stage=None)
        self.local.read.return_value = dict(self.sample, phase='verified')
        self.cloud.read.return_value = self.sample.copy()

    def test_only_light_with_matching_observation(self):
        for target in ('START', 'on', 'LampST'):
            with self.assertRaises(Problem) as caught:
                self.sim.send(target)
            self.assertEqual(caught.exception.code, 'light_only')
        self.cloud.read.assert_not_called()
        self.sim.send('ON')
        self.cloud.send.assert_called_once_with('ON')

    def test_refuse_different_or_incomplete_readback(self):
        changes = [dict(sample_time=iso(now()-timedelta(seconds=2))), dict(online=False),
                   dict(properties=None)]
        for change in [dict(Temp=23), dict(Humi=45), dict(lampSt='ON')]:
            changes.append(dict(properties=dict(self.values, **change)))
        for change in changes:
            with self.subTest(change=change), self.assertRaises(Problem) as caught:
                self.cloud.read.return_value = dict(self.sample, **change)
                self.sim.send('ON')
            self.assertEqual(caught.exception.code, 'simulator_unverified')
        for change in [dict(properties={'lampSt':'OFF'}), dict(sample_time=None)]:
            self.local.read.return_value = dict(self.sample, phase='verified', **change)
            self.cloud.read.return_value = dict(self.sample, **change)
            with self.assertRaises(Problem):
                self.sim.send('ON')
        self.cloud.send.assert_not_called()

    def test_no_command_after_disconnect_or_pending_shadow(self):
        for phase, online in [('verified', False), ('checking', True), ('unconfirmed', True)]:
            self.local.read.return_value = dict(self.sample, phase=phase, online=online)
            with self.assertRaises(Problem):
                self.sim.send('OFF')
        self.local.read.return_value = dict(self.sample, phase='verified')
        self.stop.set()
        self.cloud.read.reset_mock()
        with self.assertRaises(Problem):
            self.sim.send('ON')
        self.assertFalse(self.sim.read()['online'])
        self.assertIsNone(self.sim.read()['properties'])
        self.cloud.read.assert_not_called()
        self.cloud.send.assert_not_called()

    def test_control_requires_local_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(gateway=self.sim, db_path=Path(tmp)/'test.db', token='x'*32)
            client = app.test_client()
            health = client.get('/api/v1/health').get_json()
            self.assertEqual(health['source'], 'iotda')
            self.assertTrue(health['simulation_only'] and health['auth_required'])
            self.assertFalse(health['has_report'])
            self.assertEqual(client.get('/api/v1/status').status_code, 401)
            self.assertEqual(client.post('/api/v1/light', json={}).status_code, 401)
            self.cloud.read.assert_not_called()
            self.cloud.send.assert_not_called()
            headers = {'Authorization':'Bearer '+'x'*32}
            self.assertEqual(client.get('/api/v1/status', headers=headers).json['state'], 'fresh')

    def test_compare_cloud_report_with_both_logs(self):
        report = json.loads((DATA/'iotda-summary.json').read_text(encoding='utf8'))
        def rows(name):
            return [json.loads(line) for line in (DATA/name).read_text(encoding='utf8').splitlines()]
        device = rows('iotda-simulator.jsonl')
        server = rows('iotda-flask.jsonl')
        verified = [s for s in device if s['event']=='shadow_verified']
        self.assertEqual((len(verified),len(report['samples'])), (4,4))
        for original, sample in zip(verified, report['samples']):
            self.assertEqual(iso(parse_time(original['event_time'])),sample['sample_time'])
            self.assertEqual(original['time'],sample['device_checked'])
            for field in ('Temp','Humi','lampSt','trigger'):
                self.assertEqual(original[field],sample[field])
        commands = [s for s in server if s['action']=='light']
        self.assertEqual([c['Light'] for c in commands],['ON','OFF'])
        self.assertEqual([c['elapsed_ms'] for c in report['commands']],[1200,1500])
        for log, cmd in zip(commands,report['commands']):
            for field in ('request_id','sample_time','status','Light'):
                self.assertEqual(log[field],cmd[field])
            self.assertEqual((cmd['http_status'],cmd['result_code'],cmd['status']),(200,0,'confirmed'))
            self.assertEqual(log['lampSt'],cmd['Light'])
            delta = parse_time(cmd['finished_at'])-parse_time(cmd['requested_at'])
            self.assertEqual(delta,timedelta(milliseconds=cmd['elapsed_ms']))
        events = [s for s in server if s['action']=='event']
        self.assertEqual([s['status'] for s in events],['active','cleared'])
        self.assertEqual(events[0]['event_id'],events[1]['event_id'])
        self.assertEqual(events[0]['estimated_distance_m'],5.2)
        self.assertEqual(report['final_status'],server[-2])
        self.assertEqual(server[-2]['state'],'offline')
        self.assertIsNone(server[-2]['properties'])
        self.assertTrue(server[-1]['simulator_stopped'])
        self.assertFalse(server[-1]['hardware'])
