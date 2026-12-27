"""仅本机模拟、回放与故障注入，无云端写入。"""
from datetime import timedelta
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import tempfile, json
from app import create_app
from domain import Problem, now, iso
from gateways import MockGateway, shadow_state
from team_api import FIELDS, decide

sample=json.loads((Path(__file__).parents[1]/'examples/team_fixture.json').read_text(encoding='utf-8-sig'))
GROUP=dict(runId='DEMO-01',taskId='HAUL-01',vehicleId='TRUCK-01')
CMD='/api/hmi/command'
STATUS='/api/hmi/latest'
M='/api/mine/'
P=M+'tasks/HAUL-01/'
REQ={k:sample['lightCases'][0][k] for k in ('vehicleId','command','requestId','client')}

class ThreeTeam(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=Path(temp.name)/'t.db'
        self.g=MockGateway(delay=.006)
        self.g.verify_seconds=.34
        self.app=create_app(db_path=self.db,gateway=self.g)
        self.a,self.b=self.app.test_client(),self.app.test_client()

    def state(self):
        return self.b.get(M+'state').json

    def post(self,path,record,expected=201):
        reply=self.a.post(path,json=record)
        self.assertEqual(reply.status_code,expected,reply.json)
        return reply.json

    def step(self,route,expected=201,**fields):
        return self.post(P+route,dict(GROUP,revision=self.state()['task']['revision'],**fields),expected)

    def wait(self):
        self.post(M+'tasks',GROUP)
        self.step('progress',stage='待确认',channel='占用')

    def test_fixture_four_light_outcomes_and_identity(self):
        cases=sample['lightCases']
        self.assertEqual([decide(c,'DEMO-DEVICE-01','TRUCK-01') for c in cases],
                         ['confirmed','confirmed','timeout','rejected'])
        for delta in (dict(sampleTime=cases[0]['requestedAt']),dict(deviceId='WRONG'),
                      dict(stale=True),dict(online=False),dict(vehicleId='WRONG'),dict(properties={'LampST':'ON'})):
            bad=dict(cases[0],lastReport=dict(cases[0]['lastReport'],**delta))
            self.assertEqual(decide(bad,'DEMO-DEVICE-01','TRUCK-01'),'timeout')

    def test_same_vehicle_and_all_telemetry_fields(self):
        a=self.a.get(STATUS).json
        b=self.b.get(STATUS).json
        for k,v in sample['telemetryCases'][0]['state'].items():
            self.assertEqual(a[k],b[k])
            if k!='sampleTime':
                self.assertEqual(a[k],v)
        self.assertEqual(set(a['units']),set(FIELDS))
        self.assertEqual(a['properties']['carSpd'],0)
        self.assertEqual(a['source'],'test_fixture')

    def test_real_mapping_preserves_missing(self):
        state=shadow_state(dict(device_id='local',status='ONLINE'),dict(device_id='local',shadow=[
            dict(service_id='SmartCockpit',reported=dict(properties={'egnSt':'ON','LampST':'OFF'},event_time=iso()))]),'local')
        self.g.read=lambda:state
        raw=self.a.get(STATUS).json
        self.assertEqual(raw['properties']['egnSt'],'ON')
        self.assertIsNone(raw['properties']['lampSt'])
        self.assertIsNone(raw['properties']['Temp'])

    def test_stale_offline_and_no_cache(self):
        self.g.online=False
        self.assertIsNone(self.b.get(STATUS).json['properties'])
        self.g.online=True
        good=self.a.get(STATUS).json
        self.g.configure(dict(vehicle_id='x',fault='stale'),60)
        stale=self.a.get(STATUS).json
        self.assertTrue(stale['cached'] and stale['stale'])
        self.assertEqual(stale['sampleTime'],good['sampleTime'])
        self.assertEqual(self.post(CMD,REQ,409)['status'],'stale')
        self.g.online=False
        self.assertFalse(self.b.get(STATUS).json['online'])

    def test_android_on_dashboard_off_and_retry(self):
        on=self.post(CMD,REQ,200)
        self.assertEqual(on['status'],'confirmed')
        self.assertGreater(on['confirmedSampleTime'],on['sentAt'])
        self.assertIsNone(on['boardExecutedAt'])
        self.assertEqual(self.b.get(STATUS).json['properties']['lampSt'],'ON')
        close={k:sample['lightCases'][1][k] for k in REQ}
        self.assertEqual(self.b.post(CMD,json=close).json['status'],'confirmed')
        self.assertTrue(self.post(CMD,REQ,200)['replayed'])
        self.assertEqual(self.a.get(STATUS).json['properties']['lampSt'],'OFF')
        self.assertEqual(len(self.b.get('/api/hmi/commands').json['items']),2)

    def test_command_mismatch_and_injection(self):
        for change in [dict(vehicleId='x'),dict(deviceId='x'),dict(cloudAccepted=True),dict(client='other'),
                       dict(command={}),dict(command=dict(REQ['command'],command_name='enGin'))]:
            self.post(CMD,dict(REQ,**change),400)
        self.assertEqual(self.b.get('/api/hmi/commands').json['items'],[])

    def test_rejected_offline_and_timeout(self):
        self.g.fault='reject'
        self.assertEqual(self.post(CMD,REQ,502)['status'],'rejected')
        self.g.online=False
        self.assertEqual(self.post(CMD,dict(REQ,requestId='x'),409)['status'],'offline')
        self.g.online=True
        self.g.fault='timeout'
        self.g.values['lampSt']='ON'
        r=self.post(CMD,dict(REQ,requestId='same'),504)
        self.assertEqual((r['status'],r['confirmedSampleTime'],r['cloudAccepted']),('timeout',None,True))

    def test_old_report_within_request_second(self):
        fixed=now().replace(microsecond=600000)
        self.g.sample_time=fixed-timedelta(seconds=4)
        def same_second(target):
            self.g.values['lampSt']=target
            self.g.sample_time=fixed.replace(microsecond=0)
        self.g.send=same_second
        with patch('vehicle.iso',return_value=iso(fixed)):
            r=self.post(CMD,REQ,504)
        self.assertEqual(r['status'],'timeout')
        self.assertLess(r['lastReportTime'],r['sentAt'])

    def test_network_loss_keeps_lan_and_last_value(self):
        self.g.source='iotda'
        self.g.public_vehicle='TRUCK-01'
        self.g.public_device='LAB'
        cloud=create_app(db_path=self.db,gateway=self.g,token='x'*28).test_client()
        hdr={'Authorization':'Bearer '+'x'*28}
        good=cloud.get(STATUS,headers=hdr).json
        with patch.object(self.g,'read',side_effect=Problem(502,'cloud_error','测试注入')):
            r=cloud.get(STATUS,headers=hdr)
            self.assertEqual((r.status_code,r.json['stale'],r.json['online']),(503,True,None))
            self.assertEqual(good['sampleTime'],r.json['sampleTime'])
            self.assertEqual(cloud.post(CMD,json=REQ,headers=hdr).status_code,503)
            self.assertEqual(cloud.post(M+'tasks',json=GROUP,headers=hdr).status_code,201)
            self.assertTrue(cloud.get(M+'state',headers=hdr).json['simulationOnly'])
        self.assertFalse(cloud.get(STATUS,headers=hdr).json['stale'])

    def test_check_order_source_and_duplicate(self):
        self.wait()
        v=sample['visionEvents'][0]
        self.post(M+'vision-events',v)
        self.assertTrue(self.post(M+'vision-events',v,200)['replayed'])
        for change in (dict(sampleSeq=2),dict(result='UNKNOWN'),dict(taskId='x'),dict(runId='x'),dict(source='camera')):
            self.post(M+'vision-events',dict(v,**change),409)
        self.post(M+'vision-events',dict(v,vehicleId='x'),400)
        self.step('checks',source='test_fixture')
        self.post(M+'vision-events',sample['visionEvents'][1])
        self.step('checks',source='test_fixture')
        self.post(M+'vision-events',sample['visionEvents'][2])
        self.assertEqual(self.post(M+'vision-events',sample['visionEvents'][1],409)['error'],'old_check')
        self.assertEqual(self.state()['task']['vision']['result'],'UNKNOWN')
        self.assertEqual(len([e for e in self.state()['events'] if e['kind']=='vision']),3)

    def test_server_check_window(self):
        self.wait()
        self.app.extensions['scene'].expires=0
        self.assertEqual(self.post(M+'vision-events',sample['visionEvents'][0],409)['error'],'expired_check')
        self.assertFalse(self.state()['task']['checkActive'])

    def test_change_source_needs_new_check(self):
        self.wait()
        v=sample['visionEvents'][0]
        self.step('checks',source='camera')
        current=dict(v,checkId='CHECK-02',source='camera',capturedAt=iso())
        self.post(M+'vision-events',current)
        self.step('checks',source='synthetic_view')
        self.post(M+'vision-events',current,409)
        self.post(M+'vision-events',dict(current,checkId='CHECK-03',source='synthetic_view',capturedAt=iso()))

    def test_driver_not_helmet_controls_scene(self):
        with patch.object(self.g,'send') as send:
            self.wait()
            self.post(M+'vision-events',sample['visionEvents'][0])
            self.step('departure',409,driverConfirmed=True)
            self.step('progress',stage='待确认',channel='未知')
            self.step('departure',409,driverConfirmed=True)
            self.step('progress',stage='待确认',channel='清空')
            self.assertEqual(self.state()['task']['stage'],'待确认')
            self.step('progress',409,stage='运输')
            self.step('departure',400,driverConfirmed=False)
            self.step('departure',driverConfirmed=True)
            self.assertEqual(self.state()['task']['stage'],'运输')
            self.step('progress',stage='卸料')
            self.step('progress',stage='完成')
            self.assertEqual(self.state()['task']['stage'],'完成')
            send.assert_not_called()

    def test_task_binding_and_old_revision(self):
        self.wait()
        self.post(M+'tasks',GROUP,409)
        self.post(P+'progress',dict(GROUP,revision=1,stage='待确认',channel='清空'),409)
        self.post(P+'progress',dict(GROUP,revision=2,stage='待确认',channel='清空',taskId='x'),409)
        self.assertEqual(self.state()['task']['channel'],'占用')

    def test_all_five_risk_pairs_and_cursor(self):
        self.post(M+'tasks',GROUP)
        for row in sample['riskEvents']:
            self.post(M+'hazard-events',row)
            self.assertTrue(self.post(M+'hazard-events',row,200)['replayed'])
            self.assertEqual(len(self.state()['activeRisks']),int(row['status']=='active'))
        self.assertEqual(self.state()['cursor'],11)
        self.assertEqual(len(self.b.get(M+'state?after=9').json['events']),2)
        self.post(M+'hazard-events',sample['riskEvents'][0],409)

    def test_late_and_bad_risk(self):
        self.post(M+'tasks',GROUP)
        rows=sample['riskEvents']
        self.post(M+'hazard-events',rows[1],409)
        self.post(M+'hazard-events',rows[0])
        self.post(M+'hazard-events',dict(rows[0],estimatedDistanceM=4),409)
        for item in [dict(rows[-2],estimatedDistanceM=1),dict(rows[1],estimatedDistanceM=1),
                     dict(rows[0],estimatedDistanceM=-1),dict(rows[0],image='forbidden')]:
            self.post(M+'hazard-events',item,400)

    def test_new_endpoints_auth_and_alias(self):
        client=create_app(db_path=self.db,token='x'*32,team=dict(vehicleId='A1',deviceId='D1')).test_client()
        for route in (STATUS,M+'state','/api/hmi/commands'):
            self.assertEqual(client.get(route).status_code,401)
        for route in (CMD,M+'tasks',M+'vision-events'):
            self.assertEqual(client.post(route,json={}).status_code,401)
        ok=client.get(STATUS,headers={'Authorization':'Bearer '+'x'*32}).json
        self.assertEqual((ok['vehicleId'],ok['deviceId']),('A1','D1'))
