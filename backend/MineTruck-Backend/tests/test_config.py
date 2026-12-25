"""本机配置读取及只读操作回归检查，不涉及真实凭据或网络。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from cloud_config import ROOT, cloud_gateway, dedicated_credentials, private_path, read_only_probe


class CloudConfigTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict('os.environ', MINE_IAM_USER='demo-service-user'))
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.path = Path(data.name) / 'access.csv'
        self.config = self.path.with_name('connection.json')
        self.config.write_text('{}', encoding='utf8')
        self.header = 'User Name,Access Key Id,Secret Access Key\n'
        self.row = 'demo-service-user,fake-access,fake-secret\n'
        self.path.write_text(self.header + self.row, encoding='utf-8-sig')

    def test_dedicated_key_only(self):
        result = dedicated_credentials(self.path)
        self.assertEqual(result, {'ak': 'fake-access', 'sk': 'fake-secret'})
        with patch('cloud_config.HuaweiGateway') as create:
            cloud_gateway(self.config, csv_path=self.path)
            create.assert_called_once_with(result)
        for line in [self.row.replace('demo-service-user', 'admin'), self.row * 2, '',
                     self.row.replace('fake-secret', '')]:
            self.path.write_text(self.header + line, encoding='utf-8')
            with self.assertRaises(ValueError) as caught:
                dedicated_credentials(self.path)
            self.assertNotIn('fake-secret', str(caught.exception))

    def test_local_files_and_separate_auth(self):
        with self.assertRaises(ValueError):
            private_path(ROOT / 'examples' / 'cloud.example.json')
        with self.assertRaises(ValueError):
            cloud_gateway(self.config)
        for cfg in (dict(iam_token='test'), dict(ak='test'), dict(security_token='test')):
            self.config.write_text(json.dumps(cfg), encoding='utf8')
            with self.assertRaises(ValueError):
                cloud_gateway(self.config, csv_path=self.path)

    def test_probe_no_write_or_old_measurement(self):
        gateway = Mock(source='iotda')
        gateway.read.return_value = {'connection':'OFFLINE', 'sample_time':None,
                                     'properties':{'Temp':44, 'lampSt':'ON'}}
        probe = read_only_probe(gateway)
        self.assertEqual(probe['connection'], 'OFFLINE')
        self.assertNotIn('properties', probe)
        self.assertEqual(probe['commands_sent'], 0)
        gateway.read.assert_called_once()
        gateway.send.assert_not_called()

    def test_policy_example_scope(self):
        example = json.loads((ROOT/'examples/iam5.example.json').read_text(encoding='utf-8'))
        self.assertEqual(example['Version'], '5.0')
        self.assertEqual(len(example['Statement']), 1)
        s = example['Statement'][0]
        self.assertEqual(s['Effect'], 'Allow')
        self.assertEqual(set(s['Action']), {'iotda:devices:query', 'iotda:shadow:query',
                                             'iotda:commands:send'})
        self.assertEqual(s['Resource'], ['iotda:cn-north-4:<account-id>:app:<app-id>'])
