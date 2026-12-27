"""引擎/空调/温度/风量的本机模拟控制测试（无云端、无实体车）。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from app import create_app
from gateways import MockGateway
from team_api import FIELDS, UNITS


class ClimateControls(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.g = MockGateway(delay=.006)
        self.g.verify_seconds = .34
        self.app = create_app(db_path=Path(temp.name) / 'climate.sqlite3', gateway=self.g)
        self.c = self.app.test_client()
        self.base = dict(vehicleId='TRUCK-01', deviceId='DEMO-DEVICE-01', client='android')

    def command(self, name, paras, request_id, expected=200):
        payload = dict(self.base, requestId=request_id,
                       command={'service_id': 'SmartCockpit', 'command_name': name,
                                'paras': paras})
        reply = self.c.post('/api/hmi/command', json=payload)
        self.assertEqual(reply.status_code, expected, reply.get_json())
        return reply.get_json()

    def test_latest_exposes_hvac_fields(self):
        data = self.c.get('/api/hmi/latest').get_json()
        self.assertEqual(set(data['properties']), set(FIELDS))
        self.assertEqual(set(data['units']), set(UNITS))
        self.assertEqual(data['properties']['egnSt'], 'OFF')
        self.assertEqual(data['properties']['condiStr'], 'OFF')
        self.assertEqual(data['properties']['tempDegree'], '24')
        self.assertEqual(data['properties']['fenDegree'], '1')

    def test_engine_ac_temperature_fan_confirmed_and_history(self):
        for name, paras, rid, observed in (
                ('enGin', {'engin': 'ON'}, 'C-ENGINE', 'ON'),
                ('ACon', {'AC': 'ON'}, 'C-AC', 'ON'),
                ('Temp', {'degree': 24}, 'C-TEMP', '24'),
                ('Fen', {'degree': 3}, 'C-FAN', '3')):
            result = self.command(name, paras, rid)
            self.assertEqual(result['status'], 'confirmed')
            self.assertEqual(result['commandName'], name)
            self.assertEqual(result['observed'], observed)
            self.assertTrue(result['confirmedSampleTime'] > result['sentAt'])
        latest = self.c.get('/api/hmi/latest').get_json()['properties']
        self.assertEqual(latest['egnSt'], 'ON')
        self.assertEqual(latest['condiStr'], 'ON')
        self.assertEqual(latest['tempDegree'], '24')
        self.assertEqual(latest['fenDegree'], '3')
        items = self.c.get('/api/hmi/controls').get_json()['items']
        self.assertEqual([x['commandName'] for x in items[:4]], ['Fen', 'Temp', 'ACon', 'enGin'])
        replay = self.command('enGin', {'engin': 'ON'}, 'C-ENGINE')
        self.assertTrue(replay['replayed'])

    def test_light_still_works(self):
        result = self.command('Light', {'Light': 'ON'}, 'C-LIGHT')
        self.assertEqual(result['status'], 'confirmed')
        self.assertEqual(self.c.get('/api/hmi/latest').get_json()['properties']['lampSt'], 'ON')

    def test_invalid_params_and_ranges(self):
        invalid = (
            ('enGin', {'engin': 'on'}),
            ('enGin', {'Light': 'ON'}),
            ('ACon', {'AC': True}),
            ('Temp', {'degree': 8}),
            ('Temp', {'degree': 31}),
            ('Fen', {'degree': -1}),
            ('Fen', {'degree': 9}),
            ('Fen', {'degree': '3'}),
            ('Unknown', {'x': 1}),
        )
        for index, (name, paras) in enumerate(invalid):
            self.command(name, paras, 'C-BAD-%d' % index, 400)

    def test_timeout_keeps_last_confirmed_value(self):
        self.command('ACon', {'AC': 'ON'}, 'C-AC-ON')
        self.g.fault = 'timeout'
        result = self.command('ACon', {'AC': 'OFF'}, 'C-AC-OFF', 504)
        self.assertEqual(result['status'], 'timeout')
        self.assertEqual(self.c.get('/api/hmi/latest').get_json()['properties']['condiStr'], 'ON')
        self.g.fault = 'normal'
