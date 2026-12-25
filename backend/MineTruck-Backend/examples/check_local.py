"""两个客户端的 HTTP 检查。只连接指定端口的本机模拟服务，保留产生的联调记录。"""
import argparse
from datetime import datetime, timezone, timedelta
import json
import time
import uuid
import urllib.request
from urllib.error import HTTPError


def stamp():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='milliseconds')


def check(condition, label):
    if not condition:
        raise SystemExit('未通过：' + label)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', type=int, default=5080)
    args = ap.parse_args()
    base = f'http://127.0.0.1:{args.port}/api/v1/'
    car = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    board = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    vehicle = 'DEMO-DEVICE-01'

    def call(reader, route, data=None, expect=200):
        body = None if data is None else json.dumps(dict(vehicle_id=vehicle, **data)).encode()
        request = urllib.request.Request(base+route, body, {'Content-Type':'application/json'})
        try:
            reply = reader.open(request, timeout=10)
        except HTTPError as e:
            reply = e
        with reply:
            doc = json.load(reply)
            check(reply.status == expect and doc['source']=='mock' and doc['vehicle_id']==vehicle, route)
            return doc

    def mark(category, **data):
        print(json.dumps(dict(time=stamp(), source='mock', test=category, **data),
                         ensure_ascii=False), flush=True)

    first = call(board,'status')
    check(first['online'] and first['mock_fault']=='normal' and not first['active_events'],
          '开始前请恢复模拟在线、正常回读并解除所有活动预警')
    original = first['properties']
    tag = uuid.uuid4().hex[:6]
    print_order = [1, 2, 3, 4]
    stages = call(car,'health')['stages']
    for n, stage in zip(print_order, stages):
        call(car, 'mock', {'stage':stage,'Temp':21+n,'Humi':42+n*2})
        status = call(board,'status')
        data = status['properties']
        check((status['stage'],data['Temp'],data['Humi']) == (stage,21+n,42+n*2), stage)
        mark('车况', stage=stage, Temp=data['Temp'], Humi=data['Humi'])
    for target in ['ON','OFF']:
        cmd = {'request_id':'HTTP-'+tag+'-'+target,'Light':target}
        res = call(car,'light',cmd)
        state = call(board,'status')
        check(res['status']=='confirmed' and state['properties']['lampSt']==target, '灯控确认')
        check(call(car,'light',cmd)['replayed'], '防重')
        mark('灯控', Light=target, lampSt=state['properties']['lampSt'], replayed=True)
    call(car,'mock',{'fault':'timeout'})
    failed = call(car,'light',{'Light':'ON'},504)
    check(failed['status']=='unconfirmed' and call(board,'status')['properties']['lampSt']=='OFF','超时不误报')
    mark('回读超时', http=504, error=failed['error'])
    call(car,'mock',{'fault':'normal'})
    latest = call(board,'status')
    call(car,'mock',{'online':False})
    offline = call(board,'status')
    check(not offline['online'] and offline['properties'] is None
          and offline['last_valid_time']==latest['sample_time'], '离线与最后时间')
    blocked = call(car,'light',{'Light':'ON'},409)
    mark('离线', last_valid_time=offline['last_valid_time'], properties=offline['properties'],
         http=409, error=blocked['error'])
    call(car,'mock',{'online':True,'stage':first['stage'],'Temp':original['Temp'],'Humi':original['Humi']})
    if original['lampSt']=='ON':
        call(car,'light',{'Light':'ON'})
    for num, kind in enumerate(call(car,'health')['event_types']):
        ident = f'DEMO-{tag}-{num+1}'
        for action, distance in [('active',5.2),('active',3.1),('cleared',None)]:
            time.sleep(.02)
            if num>=4:
                distance=None
            payload=dict(type=kind,event_id=ident,status=action,event_time=stamp(),estimated_distance_m=distance)
            saved=call(car,'events',payload,201)
            active=call(board,'events?status=active')['items']
            found=next((e for e in active if e['event_id']==ident), None)
            if action=='active':
                check(found and found['seq']==saved['seq'] and found['estimated_distance_m']==distance,kind)
            else:
                check(found is None, kind)
            mark('预警', event_id=ident, type=kind, status=action, distance=distance, seq=saved['seq'])
    check(call(board,'status')['active_events']==[], '结束时无残余预警')
    mark('通过', clients=2, active_events=0, lampSt=call(board,'status')['properties']['lampSt'])


if __name__ == '__main__':
    main()
