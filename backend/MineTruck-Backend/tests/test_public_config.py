"""公开版的脱敏约束。只使用本机模拟和临时文件。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from cloud_config import ROOT, dedicated_credentials, private_path
from domain import VEHICLE, target_node


class PublicConfigTests(unittest.TestCase):
    def test_real_node_never_used_as_public_default(self):
        with patch.dict(os.environ, MINE_DEVICE_NODE='private-sample-node'):
            self.assertEqual(target_node(), 'private-sample-node')
            with tempfile.TemporaryDirectory() as tmp:
                client = create_app(db_path=Path(tmp) / 'demo.db').test_client()
                for path in ['/api/v1/health', '/api/hmi/latest', '/team']:
                    response = client.get(path)
                    try:
                        self.assertEqual(response.status_code, 200)
                        self.assertNotIn('private-sample-node', response.get_data(as_text=True))
                    finally:
                        response.close()
                self.assertEqual(client.get('/api/v1/health').json['vehicle_id'], VEHICLE)

    def test_no_default_iam_identity(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, MINE_IAM_USER=''):
            demo = Path(tmp) / 'sample.csv'
            demo.write_text('User Name,Access Key Id,Secret Access Key\ndemo-user,x,y\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                dedicated_credentials(demo)

    def test_config_template_only_contains_aliases(self):
        path = ROOT / 'examples' / 'cloud.example.json'
        template = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual({k:v for k,v in template.items() if v},
                         {'vehicleId':'TRUCK-01', 'deviceAlias':'DEMO-DEVICE-01'})
        with self.assertRaises(ValueError):
            private_path(ROOT.parent / 'README.md')

    def test_invalid_node_is_rejected(self):
        with patch.dict(os.environ, MINE_DEVICE_NODE='wrong.*'):
            with self.assertRaises(ValueError):
                target_node()
