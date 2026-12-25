import json
from pathlib import Path
import tempfile
import threading
import unittest
from datetime import timedelta

from app import create_app
from gateways import MockGateway, shadow_state, check_response
from domain import VEHICLE, TYPES, STAGES, Problem, iso, now, normalize

API='/api/v1/'
SAMPLE=json.loads((Path(__file__).resolve().parents[1]/'examples/sample.json').read_text(encoding='utf-8-sig'))


class BackendTests(unittest.TestCase):
    def setUp(self):
        data=tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.db=Path(data.name)/'test.sqlite3'
        self.gateway=MockGateway(delay=0.02)
        self.gateway.verify_seconds=0.3
        self.app=create_app(db_path=self.db, gateway=self.gateway)
        self.a=self.app.test_client()
        self.b=self.app.test_client()

    def post(self, route, **data):
        return self.a.post(API+route, json={'vehicle_id':VEHICLE,**data})

    def state(self):
        return self.b.get(API+'status').get_json()

    def test_two_readers_four_stages_and_offline(self):
        for stage in STAGES:
            self.assertEqual(self.post('mock',stage=stage).status_code,200)
            self.assertEqual(self.state()['stage'],stage)
        self.post('mock',Temp=0,Humi=0)
        old=self.state()
        self.assertEqual(old['properties']['Temp'],0)
        self.post('mock',online=False)
        offline=self.state()
        self.assertIsNone(offline['properties'])
        self.assertEqual(offline['last_valid_time'],old['sample_time'])
        self.assertEqual(offline['last_properties']['Humi'],0)
        self.assertEqual(self.post('light',Light='ON').status_code,409)
        self.post('mock',online=True)
        self.assertEqual(self.state()['state'],'fresh')

    def test_on_off_and_no_resend(self):
        for value in ('ON','OFF'):
            res=self.post('light',Light=value,request_id='id-'+value)
            self.assertEqual(res.json['status'],'confirmed')
            self.assertEqual(self.state()['properties']['lampSt'],value)
        duplicate=self.post('light',Light='ON',request_id='id-ON')
        self.assertTrue(duplicate.json['replayed'])
        self.assertEqual(self.state()['properties']['lampSt'],'OFF')
        self.assertEqual(self.post('light',Light='OFF',request_id='id-ON').status_code,409)
        self.assertEqual(len(self.b.get(API+'commands').json['items']),2)

    def test_waiting_and_concurrent_rejection(self):
        original=self.gateway.send
        started=threading.Event()
        finish=threading.Event()
        def hold(target):
            started.set()
            finish.wait(3)
            original(target)
        self.gateway.send=hold
        thread=threading.Thread(target=lambda:self.post('light',Light='ON'))
        thread.start()
        try:
            self.assertTrue(started.wait(2))
            self.assertEqual(self.state()['last_command']['status'],'pending')
            self.assertEqual(self.state()['properties']['lampSt'],'OFF')
            self.assertEqual(self.b.post(API+'light',json={'vehicle_id':VEHICLE,'Light':'OFF'}).json['error'],'busy')
        finally:
            finish.set()
            thread.join(5)
        self.assertEqual(self.state()['last_command']['status'],'confirmed')

    def test_missing_echo_no_success_even_if_already_matches(self):
        self.post('mock',fault='timeout')
        for target in ('ON','OFF'):
            res=self.post('light',Light=target)
            self.assertEqual((res.status_code,res.json['error']),(504,'readback_timeout'))
            self.assertEqual(self.state()['properties']['lampSt'],'OFF')

    def test_stale_and_reject(self):
        self.post('mock',fault='stale')
        self.assertEqual(self.state()['state'],'stale')
        self.assertEqual(self.post('light',Light='ON').status_code,409)
        self.post('mock',fault='reject')
        self.assertEqual(self.post('light',Light='ON').json['error'],'device_rejected')
        self.assertEqual(self.state()['properties']['lampSt'],'OFF')

    def test_exact_group_events_and_cursor(self):
        for e in SAMPLE['events']:
            res=self.post('events',**e)
            self.assertEqual(res.status_code,201)
            self.assertEqual(self.post('events',**e).status_code,200)
            items=self.state()['active_events']
            self.assertEqual(len(items),int(e['status']=='active'))
            if items:
                self.assertEqual(items[0]['estimated_distance_m'],e['estimated_distance_m'])
        seqs=self.b.get(API+'events?after=0&limit=2').json
        self.assertEqual(seqs['cursor'],2)
        rest=self.b.get(API+'events?after=2').json
        self.assertEqual([item['seq'] for item in rest['items']],[3,4])
        self.assertEqual(self.b.get(API+'events?status=active').json['items'],[])

    def test_all_six_persist_and_clear(self):
        events=[dict(type=t,status='active',event_id='EV'+str(i),event_time=iso(now()-timedelta(seconds=5))) for i,t in enumerate(TYPES)]
        for e in events:
            self.assertEqual(self.post('events',**e).status_code,201)
        restarted=create_app(db_path=self.db).test_client()
        self.assertEqual(len(restarted.get(API+'status').json['active_events']),6)
        for e in events:
            self.assertEqual(self.post('events',**dict(e,status='cleared',event_time=iso())).status_code,201)
        self.assertEqual(self.state()['active_events'],[])

    def test_update_order_conflicts_and_late_delivery(self):
        a=SAMPLE['events'][0]
        self.assertEqual(self.post('events',**SAMPLE['events'][1]).status_code,409)
        self.post('events',**a)
        updated=dict(a, event_time='2026-01-01T00:07:04Z',estimated_distance_m=3.1)
        self.assertEqual(self.post('events',**updated).status_code,201)
        self.assertEqual(self.state()['active_events'][0]['estimated_distance_m'],3.1)
        for wrong in (dict(updated,estimated_distance_m=4),dict(updated,event_time='2026-01-01T00:07:02Z'),
                      dict(updated,type='摩托车接近',event_time='2026-01-01T00:07:05Z')):
            self.assertEqual(self.post('events',**wrong).status_code,409)
        self.post('events',**SAMPLE['events'][1])
        self.assertTrue(self.post('events',**a).json['replayed'])
        self.assertEqual(self.post('events',**dict(a,event_time=iso())).status_code,409)
        self.assertEqual(len(self.state()['active_events']),0)

    def test_invalid_requests(self):
        for bad in [dict(Light='on'),dict(Light=['ON']),dict(lampSt='ON'),dict(Light='ON',vehicle_id='other')]:
            self.assertEqual(self.post('light',**bad).status_code,400)
        for bad in [dict(event_time='昨天'),dict(estimated_distance_m=-1),dict(estimated_distance_m=True),
                    dict(photo='test'),dict(type='疲劳驾驶'),dict(status='cleared'),dict(event_id='a b')]:
            self.assertEqual(self.post('events',**dict(SAMPLE['events'][0],**bad)).status_code,400)
        self.assertEqual(self.a.post(API+'light',data='test').status_code,415)
        self.assertEqual(self.a.post(API+'mock',json={'x':'x'*9000}).status_code,413)
        self.assertEqual(self.a.get(API+'events?after=-1').status_code,400)

    def test_auth_and_origin(self):
        with self.assertRaises(ValueError):
            create_app(db_path=self.db, listen='192.168.0.100')
        c=create_app(db_path=self.db,token='a'*32,origin='http://localhost:8000').test_client()
        self.assertEqual(c.get(API+'status').status_code,401)
        self.assertEqual(c.get(API+'health').status_code,200)
        headers={'Authorization':'Bearer '+'a'*32,'Origin':'http://localhost:8000'}
        r=c.get(API+'status',headers=headers)
        self.assertEqual(r.headers['Access-Control-Allow-Origin'],headers['Origin'])
        headers['Origin']='http://other.invalid'
        self.assertEqual(c.get(API+'status',headers=headers).status_code,403)
        self.assertEqual(c.get(API+'health',headers={'Host':'other.invalid'}).status_code,400)

    def test_shadow_not_desired_and_no_lamp_fallback(self):
        detail={'status':'ONLINE','device_id':'test'}
        reported={'event_time':'20260101T000000Z','properties':{'Temp':'22','Humi':'44','LampST':'ON'}}
        sh={'device_id':'test','shadow':[{'service_id':'SmartCockpit','reported':reported,
                                        'desired':{'properties':{'lampSt':'ON'}}}]}
        result=shadow_state(detail,sh,'test')
        self.assertEqual(result['sample_time'],'2026-01-01T08:00:00.000+08:00')
        self.assertEqual(result['properties']['Temp'],22)
        self.assertIsNone(result['properties']['lampSt'])
        self.assertEqual(normalize({'Lumi':'5000','carSpd':'300','elecST':'60','btrNum':'0'}),
                         dict(Lumi=5000,carSpd=300,elecST=60,btrNum=0,Temp=None,Humi=None,lampSt=None))
        self.assertFalse(any(normalize({'Humi':True,'Temp':'','carSpd':301,'elecST':'61'}).values()))
        with self.assertRaises(Problem):
            shadow_state(detail,sh,'wrong')

    def test_ack_must_be_explicit(self):
        check_response({'response':{'result_code':0}})
        for value in [{},{'response':{}},{'response':{'result_code':1}},
                      {'response':{'result_code':False}},{'error_code':'E','response':{'result_code':0}}]:
            with self.assertRaises(Problem):
                check_response(value)
