"""换机部署回归。配置与授权均使用合成数据，禁止外部请求。"""
from contextlib import redirect_stdout
import io
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

if not all(find_spec(k) for k in ('paho', 'serial', 'waitress')):
    raise unittest.SkipTest('需安装台架依赖')

import bench_setup as cfg
import run_bench


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.data = dict(host='sample.st1.iotda-app.cn-north-4.myhuaweicloud.com',
                         device_id='teaching_lab-node', node='lab-node',
                         deviceAlias='LAB-TRUCK-01', vehicleId='TRUCK-01', instance_id='fixture',
                         iam_user='test-user', project_id='a'*32)
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))

    def test_identifiers_only(self):
        template = json.loads((cfg.ROOT/'examples/bench.example.json').read_text('utf-8'))
        self.assertEqual(set(template), set(self.data))
        self.assertEqual([v for v in template.values() if v], ['TRUCK-01', 'LAB-TRUCK-01'])
        path = self.home/'settings.json'
        with self.assertRaisesRegex(ValueError, '03_setup'):
            cfg.read_config(path)
        path.write_text(json.dumps(self.data), encoding='utf-8-sig')
        self.assertEqual(cfg.read_config(path), self.data)
        for change in (dict(ak='x'), dict(node='another'), dict(project_id='a'*30),
                       dict(host=self.data['host']+'.invalid'), dict(deviceAlias=self.data['device_id'])):
            with self.assertRaises(ValueError):
                cfg.validate(self.data | change)

    def test_iam_not_for_other_project(self):
        self.enterContext(patch.dict('os.environ'))
        csv = self.home/'fake.csv'
        csv.write_text('User Name,Access Key Id,Secret Access Key\nother,a,b\n', encoding='utf-8')
        with patch.object(cfg,'HuaweiGateway') as build:
            with self.assertRaises(ValueError):
                cfg.local_clients(self.data, csv)
            build.assert_not_called()

    def test_probe_and_busy_device_never_prompt_for_key(self):
        if not find_spec('tkinter'):
            self.skipTest('本机未安装 Tk')
        self.enterContext(patch('tkinter.Tk'))
        self.enterContext(patch('tkinter.filedialog.askopenfilename', return_value='dummy.csv'))
        ask = self.enterContext(patch('tkinter.simpledialog.askstring'))
        reader, writer = Mock(), Mock()
        reader.read.return_value = {'connection':'ONLINE'}
        with patch.object(cfg,'local_clients',return_value=(reader,writer)):
            self.assertTrue(cfg.login(self.data, probe=True))
            with self.assertRaisesRegex(RuntimeError,'离线'):
                cfg.login(self.data)
            ask.assert_not_called()
            writer.send.assert_not_called()

    def test_expiry_redaction_and_local_stop(self):
        file = self.home/'stop.flag'
        run = run_bench.LabRun(self.home/'logs',file)
        run.audit('phone',state='fresh',lamp='OFF', key='do-not-log', value='do-not-log')
        self.assertNotIn('do-not-log', run.log.read_text('utf8')+self.out.getvalue())
        self.assertFalse(run.stopping())
        run.last_phone -= 301
        self.assertTrue(run.stopping())
        run = run_bench.LabRun(self.home/'logs',file)
        file.touch()
        self.assertTrue(run.stopping())

    def test_no_telemetry_can_access(self):
        self.enterContext(patch.object(cfg, 'read_config', return_value=self.data))
        self.enterContext(patch.object(cfg, 'drivers', return_value=(['COM4'],[])))
        self.enterContext(patch.object(cfg, 'network', return_value=('192.168.12.5','192.168.12.6')))
        self.enterContext(patch('builtins.input', side_effect=['COM4','1']))
        self.enterContext(patch.object(cfg, 'login', return_value=None))
        with patch.object(cfg,'choose_driver') as select, patch.object(run_bench,'open_board') as port:
            with self.assertRaises(RuntimeError):
                run_bench.start()
            self.assertEqual(run_bench.start(telemetry_only=True), 2)
            select.assert_not_called()
            port.assert_not_called()

    def test_local_web_and_phone_share_the_alias(self):
        gateway = Mock(source='iotda', simulation_only=False, public_vehicle='TRUCK-01',
                       public_device='LAB-TRUCK-01')
        services = run_bench.Services(gateway,'192.168.14.2','192.168.14.3',self.home/'test.db',
                                      Mock(), token='z'*30)
        local = services.core.test_client()
        meta = local.get('/api/v1/health').json
        self.assertEqual(meta['vehicle_id'], gateway.public_device)
        self.assertEqual(local.get('/api/hmi/latest').status_code, 401)
        self.assertIs(services.phone_app.extensions['phone_commands'].car,
                      services.core.extensions['vehicle'])
        self.assertEqual(services.core.extensions['team_identity']['deviceId'], gateway.public_device)
        services.close()
