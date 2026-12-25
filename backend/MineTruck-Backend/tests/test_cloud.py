"""官方 SDK 和 Token 路径都在 HTTP 传输层替换响应，不会连云。"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from domain import VEHICLE, iso, Problem
from gateways import HuaweiGateway


@unittest.skipUnless(importlib.util.find_spec('huaweicloudsdkiotda'), '需安装 requirements-cloud.txt')
class CloudContracts(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict('os.environ', MINE_DEVICE_NODE=VEHICLE))
        self.cfg=dict(host='demo.st1.iotda-app.cn-north-4.myhuaweicloud.com',
                      device_id='test_'+VEHICLE, instance_id='demo', project_id='0'*32,
                      ak='fake-ak',sk='fake-sk')
        self.calls=[]
        self.lamp='OFF'
        self.http_status=200
        self.stamp=iso()
        self.keep_old=False
        self.ack=0

    def fake(self, request, **kwargs):
        import requests
        self.calls.append(request)
        self.assertEqual(kwargs.get('verify',True) is not False,True)
        payload=dict(device_id=self.cfg['device_id'],status='ONLINE')
        if request.url.endswith('/shadow'):
            payload['shadow']=[dict(service_id='SmartCockpit',reported=dict(
                properties={'Temp':'23','Humi':'46','lampSt':self.lamp},event_time=self.stamp))]
        if request.method=='POST':
            doc=json.loads(request.body)
            self.assertEqual(doc,dict(command_name='Light',service_id='SmartCockpit',paras={'Light':'ON'}))
            self.lamp='ON'
            if not self.keep_old:
                self.stamp=iso()
            payload={'command_id':'cmd1','response':{'result_code':self.ack,'paras':{'lampSt':self.lamp}}}
        res=requests.Response()
        res.status_code=self.http_status
        res.request=request
        res.reason='Test'
        res.url=request.url
        res.headers['Content-Type']='application/json'
        res._content=json.dumps(payload).encode()
        res._content_consumed=True
        return res

    def test_sdk_and_iam_token_transport(self):
        with patch('requests.Session.send',self.fake):
            for token in ('','fake-token'):
                self.calls.clear()
                g=HuaweiGateway(dict(self.cfg,iam_token=token))
                self.assertEqual(g.read()['properties']['Temp'],23)
                g.send('ON')
                self.assertEqual(len(self.calls),3)
                for req,method,suffix in zip(self.calls,('GET','GET','POST'),('','/shadow','/commands')):
                    self.assertEqual(req.method,method)
                    self.assertEqual(req.url,g.api_root+suffix)
                    self.assertEqual(req.headers['Instance-Id'],'demo')
                    self.assertIn('X-Auth-Token' if token else 'Authorization',req.headers)

    def test_stale_timestamp_even_after_ack(self):
        self.keep_old=True
        with patch('requests.Session.send',self.fake), tempfile.TemporaryDirectory() as temp:
            g=HuaweiGateway(self.cfg)
            g.verify_seconds=0.2
            c=create_app(db_path=Path(temp)/'check.db',gateway=g,token='x'*30).test_client()
            headers={'Authorization':'Bearer '+'x'*30}
            result=c.post('/api/v1/light',json=dict(Light='ON',vehicle_id=VEHICLE),headers=headers)
            self.assertEqual(result.json['error'],'readback_timeout')
            self.assertEqual(c.post('/api/v1/mock',json=dict(vehicle_id=VEHICLE,online=True),headers=headers).status_code,404)

    def test_cloud_failure_does_not_simulate(self):
        with patch('requests.Session.send',self.fake), tempfile.TemporaryDirectory() as temp:
            g=HuaweiGateway(dict(self.cfg,iam_token='unavailable'))
            self.http_status=403
            c=create_app(db_path=Path(temp)/'check.db',gateway=g,token='x'*30).test_client()
            response=c.get('/api/v1/status',headers={'Authorization':'Bearer '+'x'*30})
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.json['source'],'iotda')
            self.assertEqual(response.json['error'],'cloud_auth')
            self.assertIsNone(response.json['online'])
            self.assertIsNone(response.json['properties'])
            self.assertNotIn(self.cfg['device_id'],response.get_data(as_text=True))

    def test_endpoint_restriction_and_device_rejection(self):
        with self.assertRaises(ValueError):
            HuaweiGateway(dict(self.cfg,host='untrusted.invalid'))
        self.ack=1
        with patch('requests.Session.send',self.fake),self.assertRaises(Problem) as ex:
            HuaweiGateway(self.cfg).send('ON')
        self.assertEqual(ex.exception.code,'device_rejected')
