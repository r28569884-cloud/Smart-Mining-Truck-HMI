"""离线测试设备侧监看接口。复用脱敏日志，不连接 MQTT。"""
from datetime import timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from app import create_app
from domain import iso, now, VEHICLE
from monitor import ShadowMonitor

API = '/api/v1/'
DATA = Path(__file__).resolve().parent / 'fixtures'


class MonitorTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = Path(root.name) / 'test.db'
        self.monitor = ShadowMonitor()
        self.client = create_app(gateway=self.monitor, db_path=self.db).test_client()
        self.sample = dict(trigger='sample_1', Temp=22, Humi=44, lampSt='OFF',
                           event_time=now().astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))

    def emit(self, kind, **fields):
        self.monitor.observe({**dict(event=kind, node=VEHICLE, source='python_simulator',
                                    time=iso()), **fields})

    def status(self):
        return self.client.get(API+'status').get_json()

    def test_only_verified_readings(self):
        self.emit('subscribed')
        self.emit('report_puback', **self.sample)
        s = self.status()
        self.assertTrue(s['online'] and s['read_only'])
        self.assertEqual((s['source'], s['phase']), ('device_shadow', 'checking'))
        self.assertIsNone(s['properties'])
        self.assertEqual(self.monitor.history(2), [])
        self.emit('shadow_verified', **self.sample)
        s = self.status()
        self.assertEqual(s['state'], 'fresh')
        self.assertEqual(s['properties']['Temp'], 22)
        self.assertEqual(s['verified_count'], 1)

    def test_reject_wrong_vehicle_and_source(self):
        self.emit('subscribed', node='other')
        self.emit('subscribed', source='mock')
        self.assertFalse(self.status()['online'])
        self.emit('subscribed')
        self.emit('report_puback', **self.sample)
        self.emit('shadow_verified', **self.sample, node='other')
        self.emit('shadow_verified', **self.sample, source='mock')
        self.assertIsNone(self.status()['properties'])
        self.assertEqual(self.monitor.history(1), [])

    def test_missing_wrong_or_late_result(self):
        self.emit('subscribed')
        self.emit('shadow_verified', **self.sample)
        for change in [dict(lampSt='ON'), dict(Temp=23), dict(Humi=None),
                       dict(event_time=iso(now()-timedelta(seconds=60))), dict(trigger='command')]:
            self.emit('report_puback', **self.sample)
            self.emit('shadow_verified', **{**self.sample, **change})
        self.emit('report_puback', **self.sample)
        self.emit('shadow_unconfirmed', reason='timeout')
        self.emit('shadow_verified', **self.sample)
        bad = dict(self.sample, event_time='broken')
        self.emit('report_puback', **bad)
        self.emit('shadow_verified', **bad)
        s = self.status()
        self.assertEqual((s['verified_count'], s['unconfirmed_count']), (0, 9))
        self.assertIsNone(s['properties'])
        self.assertFalse(self.monitor.history(2))

    def test_repeated_sample_and_disconnect(self):
        self.emit('subscribed')
        for _ in range(2):
            self.emit('report_puback', **self.sample)
            self.emit('shadow_verified', **self.sample)
        self.assertEqual(self.status()['unconfirmed_count'], 1)
        self.emit('stopped')
        self.emit('shadow_verified', **self.sample)
        s = self.status()
        self.assertEqual(s['state'], 'offline')
        self.assertIsNone(s['properties'])
        self.assertEqual(s['last_properties']['lampSt'], 'OFF')
        self.assertEqual(s['last_valid_time'], self.monitor.history(1)[0]['sample_time'])
        self.emit('failed')
        self.assertEqual(self.status()['phase'], 'failed')

    def test_read_only_local_policy(self):
        for extra in (dict(listen='192.168.1.2'), dict(origin='http://localhost:8100')):
            with self.assertRaises(ValueError):
                create_app(gateway=self.monitor, db_path=self.db, token='x'*32, **extra)
        for route in ('light', 'events', 'mock'):
            response = self.client.post(API+route, json={'vehicle_id':VEHICLE, 'Light':'ON'})
            self.assertEqual(response.status_code, 405)
            self.assertEqual(response.get_json()['error'], 'read_only')
        self.assertEqual(self.client.get(API+'observations?limit=0').status_code, 400)
        self.assertEqual(self.client.get(API+'observations?limit=101').status_code, 400)
        self.assertEqual(self.client.get(API+'status', headers={'Origin':'https://example.org'}).status_code, 403)
        self.assertEqual(create_app(db_path=self.db).test_client().get(API+'observations').status_code, 404)

    def test_replay_actual_log_without_ui_polling(self):
        summary = json.loads((DATA/'monitor-summary.json').read_text(encoding='utf-8'))
        for line in (DATA/'device-shadow.jsonl').read_text(encoding='utf-8').splitlines():
            self.monitor.observe(json.loads(line))
        state = self.status()
        for key in ('state', 'phase', 'properties', 'last_valid_time', 'last_properties',
                    'verified_count', 'unconfirmed_count'):
            self.assertEqual(state[key], summary['status_after_disconnect'][key], key)
        history = self.client.get(API+'observations?limit=100').get_json()
        self.assertEqual(history, summary['observations_after_disconnect'])
        self.assertEqual([r['lampSt'] for r in reversed(history['items'])
                          if r['trigger']=='command'], ['ON', 'OFF'])
        self.assertEqual(self.client.get(API+'observations?limit=1').get_json()['items'],
                         history['items'][:1])

    def test_history_report_only_on_local_mock(self):
        local = create_app(db_path=self.db).test_client()
        self.assertTrue(local.get(API+'health').json['has_report'])
        page = local.get('/report')
        self.assertEqual(page.status_code, 200)
        content = page.get_data(as_text=True)
        self.assertEqual(content.count('<tr class="command">'), 2)
        self.assertIn('离线回读示例', content)
        self.assertNotIn('<script', content.lower())
        self.assertIn("default-src 'none'", page.headers['Content-Security-Policy'])
        lan = create_app(db_path=self.db, listen='192.168.1.2', token='x'*32).test_client()
        for client in (lan, self.client):
            self.assertFalse(client.get(API+'health').json['has_report'])
            self.assertEqual(client.get('/report').status_code, 404)
