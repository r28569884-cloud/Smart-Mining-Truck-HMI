"""离线检查平板接入。无真实网络、云端、串口或指令下发。"""
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock
import secrets
import io

if not all(find_spec(p) for p in ('serial','paho','waitress')):
    raise unittest.SkipTest('平板联调需 requirements-bench.txt')
import run_tablet as entry
from gateways import MockGateway, shadow_state
from domain import Problem, iso

FIX = Path(__file__).resolve().parents[1]/'examples'/'tablet32'
RAW = (FIX/'uart.txt').read_bytes()
REPORT = json.loads((FIX/'report.json').read_text('utf8'))
LATEST = json.loads((FIX/'latest.json').read_text('utf8'))


class ExampleCloud:
    source = 'iotda'
    public_vehicle = 'TRUCK-01'
    public_device = 'DEMO-DEVICE-01'
    cache_seconds = 0
    verify_seconds = 10
    telemetry_only = True

    def read(self):
        report = dict(service_id='SmartCockpit',
                      reported=dict(properties=REPORT['services'][0]['properties'],event_time=iso()))
        return shadow_state(dict(device_id='fiction',status='ONLINE'),
                            dict(device_id='fiction',shadow=[report]),'fiction')

    def send(self,*args):
        raise AssertionError('不可下发')


class Tablet(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.addr = entry.wifi('192.168.88.3')
        self.token = secrets.token_hex(16)
        self.pin = str(secrets.randbelow(9000000000)+1000000000)
        self.logs = []

    def start(self, gateway):
        self.app = entry.tablet_app(gateway,self.folder/'lab.db',self.addr,self.token,self.pin,self.logs.append)
        self.app.testing = True
        self.client = self.app.test_client()

    def via(self, path, addr='192.168.88.4', token=True, **kw):
        return self.client.open(path,base_url=f'http://{self.addr.ip}:{entry.PORT}',
              environ_base={'REMOTE_ADDR':addr},
              headers={'Authorization':'Bearer '+self.token} if token else {},**kw)

    def join(self):
        r = self.via('/'+self.pin,token=False)
        self.assertEqual(r.status_code,200)
        self.assertIn(self.token.encode(),r.data)
        self.assertIn('no-store',r.headers['Cache-Control'])

    def test_same_example_in_all_formats(self):
        parser = entry.board_codec.Frames()
        rows = [row for line in (RAW*2).splitlines() if (row:=parser.feed(line))]
        self.assertEqual((parser.good,parser.bad,len(rows)),(2,0,2))
        self.assertEqual(len(rows[0]),17)
        self.assertEqual(json.loads(entry.board_codec.payload(rows[0])),REPORT)
        self.start(ExampleCloud())
        self.join()
        got = self.via('/api/hmi/latest').get_json()
        for k in ('properties','deviceId','vehicleId','source','online','telemetryOnly','state','stale','cached'):
            self.assertEqual(got[k], LATEST[k],k)
        self.assertEqual(len(got['properties']),10)
        self.assertNotIn(self.token,str(self.logs))

    def test_restricted_to_one_paired_device(self):
        self.start(ExampleCloud())
        self.assertEqual(self.via('/api/hmi/latest').status_code,403)
        for ip in ('192.168.88.3','192.168.89.4'):
            self.assertEqual(self.via('/'+self.pin,addr=ip).status_code,403)
        self.join()
        self.assertEqual(self.via('/'+self.pin,addr='192.168.88.5').status_code,403)
        self.assertEqual(self.via('/api/hmi/latest',addr='192.168.88.5').status_code,403)
        self.assertEqual(self.via('/api/hmi/latest',token=False).status_code,401)
        self.assertEqual(self.via('/api/hmi/latest?query=1').status_code,403)

    def test_cloud_blocks_all_controls(self):
        self.start(ExampleCloud())
        self.join()
        for path in ['/api/hmi/command','/api/v1/light','/api/v1/mock','/api/mine/hazard-events']:
            self.assertEqual(self.via(path,method='POST',json={}).status_code,403)
        self.assertEqual(self.via('/api/mine/state').status_code,403)
        with self.assertRaises(Problem) as cm:
            self.app.extensions['vehicle'].control('test','enGin','ON')
        self.assertEqual(cm.exception.code,'simulation_only')

    def test_expiry_and_wrong_gateway(self):
        self.start(ExampleCloud())
        with patch('run_tablet.time.monotonic',return_value=float('inf')):
            self.assertEqual(self.via('/'+self.pin).status_code,403)
        wrong=ExampleCloud()
        wrong.telemetry_only=False
        with self.assertRaises(ValueError):
            self.start(wrong)
        for ip in ('127.0.0.1','0.0.0.0','192.168.0.1/16'):
            with self.assertRaises(ValueError):
                entry.wifi(ip)

    def test_mock_and_controls(self):
        self.start(MockGateway(delay=.005))
        self.join()
        self.assertEqual(self.via('/api/mine/state').get_json()['task']['stage'],'待确认')
        latest = self.via('/api/hmi/latest').get_json()
        self.assertEqual(latest['source'],'test_fixture')
        v=self.app.extensions['vehicle']
        for speed in (20,41,0):
            with patch('builtins.input',side_effect=[str(speed),'q']), patch('sys.stdout',new=io.StringIO()):
                entry.mock_input(v, entry.threading.Event())
            self.assertEqual(self.via('/api/hmi/latest').get_json()['properties']['carSpd'],speed)
        for n,(name,param,val,key) in enumerate([
                ('Light','Light','ON','lampSt'),('Light','Light','OFF','lampSt'),
                ('enGin','engin','ON','egnSt'), ('ACon','AC','ON','condiStr'),
                ('Temp','degree',26,'tempDegree'), ('Fen','degree',3,'fenDegree'),
                ('ACon','AC','OFF','condiStr'), ('enGin','engin','OFF','egnSt')]):
            body=dict(vehicleId=latest['vehicleId'],deviceId=latest['deviceId'],client='android',
                      requestId=f'CASE-{n}',command=dict(service_id='SmartCockpit',
                      command_name=name,paras={param:val}))
            r=self.via('/api/hmi/command',method='POST',json=body)
            self.assertEqual(r.get_json()['status'],'confirmed')
            self.assertEqual(self.via('/api/hmi/latest').get_json()['properties'][key],str(val))
        with patch('builtins.input',side_effect=['offline','q']), patch('sys.stdout',new=io.StringIO()):
            entry.mock_input(v, entry.threading.Event())
        self.assertTrue(self.via('/api/hmi/latest').get_json()['stale'])
        with patch('builtins.input',side_effect=['online','q']), patch('sys.stdout',new=io.StringIO()):
            entry.mock_input(v, entry.threading.Event())
        self.assertFalse(self.via('/api/hmi/latest').get_json()['stale'])

    def test_uart_smoke_no_network(self):
        with patch.object(entry.board_codec,'open_board',return_value=io.BytesIO(RAW*2)), \
             patch('sys.stdout',new=io.StringIO()),patch.object(entry,'connect_device') as connect:
            entry.check_uart('COM1')
            connect.assert_not_called()

    def test_no_second_publisher(self):
        reader=Mock()
        reader.read.return_value={'connection':'ONLINE'}
        with patch.object(entry.board_codec,'open_board') as uart, patch.object(entry,'connect_device') as mqtt:
            with self.assertRaises(RuntimeError):
                entry.bridge('COM1',{},(reader,Mock(),None),Mock(),Mock())
            uart.assert_not_called()
            mqtt.assert_not_called()
