"""单进程、多线程 SQLite 时序记录。每次请求独立连接，写操作显式加锁。"""
from contextlib import contextmanager
import sqlite3

from domain import Problem, iso


class Journal:
    def __init__(self, path):
        self.path = path
        with self.db(write=True) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL,
                event_time TEXT NOT NULL, type TEXT NOT NULL, status TEXT NOT NULL,
                estimated_distance_m REAL, received_at TEXT NOT NULL,
                UNIQUE(event_id,event_time))''')
            conn.execute('''CREATE TABLE IF NOT EXISTS commands (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT UNIQUE NOT NULL,
                Light TEXT NOT NULL, requested_at TEXT NOT NULL, finished_at TEXT,
                status TEXT NOT NULL, observed_lamp TEXT, sample_time TEXT,
                http_status INTEGER, error TEXT, message TEXT)''')
            cols = {r['name'] for r in conn.execute('PRAGMA table_info(commands)')}
            for name in ('client','device_alias','vehicle_alias','baseline_at','sent_at',
                         'accepted_at','ack_at','ack_code','accepted','link','new_report_at'):
                if name not in cols:
                    conn.execute(f'ALTER TABLE commands ADD COLUMN {name} TEXT')
            conn.execute("""UPDATE commands SET status='unconfirmed', finished_at=?,
                http_status=504, error='interrupted', message='服务重启，原命令结果未知。'
                WHERE status='pending'""", (iso(),))
            conn.execute('''CREATE TABLE IF NOT EXISTS controls (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT UNIQUE NOT NULL,
                command_name TEXT NOT NULL, param_name TEXT NOT NULL, target_value TEXT NOT NULL,
                readback_key TEXT NOT NULL, requested_at TEXT NOT NULL, finished_at TEXT,
                status TEXT NOT NULL, observed TEXT, sample_time TEXT, http_status INTEGER,
                error TEXT, message TEXT, client TEXT, device_alias TEXT, vehicle_alias TEXT,
                baseline_at TEXT, sent_at TEXT, accepted_at TEXT, ack_at TEXT, ack_code TEXT,
                accepted TEXT, link TEXT, new_report_at TEXT)''')
            conn.execute("""UPDATE controls SET status='unconfirmed', finished_at=?,
                http_status=504, error='interrupted', message='服务重启，原控制结果未知。'
                WHERE status='pending'""", (iso(),))

    @contextmanager
    def db(self, write=False):
        conn = sqlite3.connect(self.path, timeout=4)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                if write:
                    conn.execute('BEGIN IMMEDIATE')
                yield conn
        finally:
            conn.close()

    def update_event(self, event):
        ident = event['event_id']
        with self.db(write=True) as db:
            old = db.execute('SELECT * FROM events WHERE event_id=? AND event_time=?',
                             (ident, event['event_time'])).fetchone()
            if old:
                if all(old[k] == v for k, v in event.items()):
                    return dict(old), False
                raise Problem(409, 'event_conflict', '同编号同时间已有不同内容。')
            last = db.execute('SELECT * FROM events WHERE event_id=? ORDER BY seq DESC LIMIT 1',
                              (ident,)).fetchone()
            if not last and event['status'] == 'cleared':
                raise Problem(409, 'not_active', '找不到此编号的触发记录。')
            if last:
                if last['type'] != event['type']:
                    raise Problem(409, 'type_conflict', '同一编号不能改变事件类型。')
                if event['event_time'] < last['event_time']:
                    raise Problem(409, 'out_of_order', '事件时间早于现有记录。')
                if last['status'] == 'cleared':
                    raise Problem(409, 'already_cleared', '该事件已解除，重新触发请换编号。')
            cur = db.execute('''INSERT INTO events
                (event_id,event_time,type,status,estimated_distance_m,received_at)
                VALUES (:event_id,:event_time,:type,:status,:estimated_distance_m,:received_at)''',
                             dict(event, received_at=iso()))
            return dict(db.execute('SELECT * FROM events WHERE seq=?', (cur.lastrowid,)).fetchone()), True

    def events(self, *, active=False, after=None, limit=50):
        with self.db() as db:
            if active:
                rows = db.execute("""SELECT * FROM events WHERE status='active' AND
                    seq IN (SELECT MAX(seq) FROM events GROUP BY event_id) ORDER BY seq DESC""")
            elif after is not None:
                rows = db.execute('SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT ?', (after, limit))
            else:
                rows = db.execute('SELECT * FROM events ORDER BY seq DESC LIMIT ?', (limit,))
            return [dict(r) for r in rows]

    def commands(self, limit=10):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM commands ORDER BY seq DESC LIMIT ?', (limit,))]

    def controls(self, limit=20):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM controls ORDER BY seq DESC LIMIT ?', (limit,))]

    def begin_control(self, request_id, command_name, param_name, target, readback_key,
                      client='legacy', device_alias=None, vehicle_alias=None, link=None):
        with self.db(write=True) as db:
            old = db.execute('SELECT * FROM controls WHERE request_id=?', (request_id,)).fetchone()
            if old:
                if (command_name != old['command_name'] or param_name != old['param_name']
                        or target != old['target_value'] or readback_key != old['readback_key']
                        or (old['client'] or 'legacy') != client
                        or old['device_alias'] != device_alias or old['vehicle_alias'] != vehicle_alias
                        or (old['link'] and old['link'] != link)):
                    raise Problem(409, 'request_conflict', '该 request_id 已用于另一条控制指令。')
                return dict(old)
            db.execute('''INSERT INTO controls(request_id,command_name,param_name,target_value,
                          readback_key,requested_at,status,client,device_alias,vehicle_alias,link)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                       (request_id, command_name, param_name, target, readback_key, iso(),
                        'pending', client, device_alias, vehicle_alias, link))
            return None

    def mark_control(self, request_id, **changes):
        if not changes or not set(changes) <= {'baseline_at','sent_at','accepted_at','ack_at',
                                               'ack_code','accepted'}:
            raise ValueError('无效的控制时间线字段')
        with self.db(write=True) as db:
            sql = ','.join(k+'=?' for k in changes)
            db.execute(f'UPDATE controls SET {sql} WHERE request_id=?', (*changes.values(), request_id))

    def finish_control(self, request_id, sample, readback_key, problem=None):
        status = 'confirmed'
        if problem:
            status = 'unconfirmed' if problem.http >= 500 else 'rejected'
            if problem.code in ('cloud_rejected','device_rejected','cloud_auth','cloud_target','cloud_throttled'):
                status = 'rejected'
        observed = (sample.get('properties') or {}).get(readback_key)
        with self.db(write=True) as db:
            db.execute("""UPDATE controls SET finished_at=?, status=?, observed=?, sample_time=?,
                http_status=?, error=?, message=?, new_report_at=? WHERE request_id=?""",
                       (iso(), status, observed, sample.get('sample_time'),
                        problem.http if problem else 200, problem.code if problem else None,
                        problem.message if problem else None,
                        sample.get('sample_time') if not problem else None, request_id))
            return dict(db.execute('SELECT * FROM controls WHERE request_id=?', (request_id,)).fetchone())

    def begin(self, request_id, target, client='legacy', device_alias=None, vehicle_alias=None, link=None):
        with self.db(write=True) as db:
            old = db.execute('SELECT * FROM commands WHERE request_id=?', (request_id,)).fetchone()
            if old:
                if (target != old['Light'] or (old['client'] or 'legacy') != client
                        or old['device_alias'] != device_alias or old['vehicle_alias'] != vehicle_alias
                        or (old['link'] and old['link'] != link)):
                    raise Problem(409, 'request_conflict', '该 request_id 已用于另一条指令。')
                return dict(old)
            db.execute('''INSERT INTO commands(request_id,Light,requested_at,status,client,
                          device_alias,vehicle_alias,link) VALUES (?,?,?,?,?,?,?,?)''',
                         (request_id, target, iso(), 'pending', client, device_alias, vehicle_alias, link))
            return None

    def mark(self, request_id, **changes):
        if not changes or not set(changes) <= {'baseline_at','sent_at','accepted_at','ack_at','ack_code','accepted'}:
            raise ValueError('无效的灯控时间线字段')
        with self.db(write=True) as db:
            sql = ','.join(k+'=?' for k in changes)
            db.execute(f'UPDATE commands SET {sql} WHERE request_id=?', (*changes.values(),request_id))

    def finish(self, request_id, sample, problem=None):
        status = 'confirmed'
        if problem:
            status = 'unconfirmed' if problem.http >= 500 else 'rejected'
            if problem.code in ('cloud_rejected','device_rejected','cloud_auth','cloud_target','cloud_throttled'):
                status = 'rejected'
        with self.db(write=True) as db:
            db.execute("""UPDATE commands SET finished_at=?, status=?, observed_lamp=?, sample_time=?,
                http_status=?, error=?, message=?, new_report_at=? WHERE request_id=?""",
                       (iso(), status, (sample.get('properties') or {}).get('lampSt'),
                        sample.get('sample_time'), problem.http if problem else 200,
                        problem.code if problem else None, problem.message if problem else None, sample.get('sample_time') if not problem else None, request_id))
            return dict(db.execute('SELECT * FROM commands WHERE request_id=?', (request_id,)).fetchone())
