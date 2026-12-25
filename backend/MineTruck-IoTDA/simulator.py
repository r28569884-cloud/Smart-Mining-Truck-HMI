"""IoTDA · 仅模拟车端，连接真实华为云 IoTDA，不调用硬件。"""
import argparse
import hmac
import os
import json
import queue
import re
import ssl
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt


SERVICE = "SmartCockpit"
NODE = "DEMO-DEVICE-01"


def read_key(path):
    if path is None:
        raise ValueError("请用 --key 指定仓库外的本机设备凭据文件。")
    try:
        root = Path(__file__).resolve().parent
        repo = root.parents[1] if root.parent.name == "backend" else root
        path = Path(path).expanduser().resolve()
        if path.is_relative_to(repo):
            raise ValueError
        target = os.environ.get("MINE_DEVICE_NODE", NODE)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", target):
            raise ValueError
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        device, secret = doc["device_id"], doc["secret"]
        if not isinstance(device, str) or not device.endswith("_" + target):
            raise ValueError
        if not isinstance(secret, str) or not secret.strip():
            raise ValueError
        return device, secret
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("请核对仓库外的设备配置文件和本机 MINE_DEVICE_NODE。") from None


def parse_light(payload):
    try:
        doc = json.loads(payload)
        if doc.get("service_id") != SERVICE or doc.get("command_name") != "Light":
            return None
        value = doc["paras"].get("Light")
        return value if value in ("ON", "OFF") else None
    except (ValueError, AttributeError, KeyError, TypeError):
        return None


def read_report(payload, device):
    """只解析设备本身的 reported 值，不接受另一个设备或期望值。"""
    try:
        doc = json.loads(payload)
        if doc.get("object_device_id") != device:
            return None
        svc = next(s for s in doc["shadow"] if s.get("service_id") == SERVICE)
        reported = svc["reported"]
        props = reported["properties"]
        return {"event_time": reported["event_time"],
                **{k: props[k] for k in ("Temp", "Humi", "lampSt")}}
    except (ValueError, AttributeError, KeyError, TypeError, StopIteration):
        return None


def run(args, observe=None):
    host = args.host.strip().lower()
    if not re.fullmatch(r"[a-z0-9.-]+\.iotda-device\.cn-north-4\.myhuaweicloud\.com", host):
        raise ValueError("请填入北京四的设备侧域名，不带协议和端口。")
    device, secret = read_key(args.key)
    prefix = f"$oc/devices/{device}/sys/"
    inbox = queue.Queue()
    returns = queue.Queue(maxsize=20)
    verify = getattr(args, "verify_shadow", False)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H")
    password = hmac.new(stamp.encode(), secret.encode(), "sha256").hexdigest()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{device}_0_1_{stamp}",
                         protocol=mqtt.MQTTv311, reconnect_on_failure=False)
    client.username_pw_set(device, password)
    client.tls_set_context(ssl.create_default_context())
    client.connect_timeout = 12

    def log(event, **fields):
        item = dict(time=datetime.now().astimezone().isoformat(timespec="milliseconds"),
                    source="python_simulator", node=NODE, event=event, **fields)
        line = json.dumps(item, ensure_ascii=False)
        print(line, flush=True)
        if args.log:
            with args.log.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        if observe is not None:
            observe(item)

    def connected(c, userdata, flags, reason, properties):
        if reason.is_failure:
            inbox.put(("error", "连接被拒绝 " + str(reason)))
            return
        inbox.put(("connected", None))
        topics = [(prefix + "commands/#", 1)]
        if verify:
            topics.append((prefix + "shadow/get/response/#", 1))
        rc, _ = c.subscribe(topics)
        if rc != mqtt.MQTT_ERR_SUCCESS:
            inbox.put(("error", "订阅失败"))

    def subscribed(c, userdata, mid, reasons, props):
        if not reasons or any(r.is_failure for r in reasons):
            inbox.put(("error", "云端拒绝命令订阅"))
        else:
            inbox.put(("ready", None))

    def receive(c, userdata, msg):
        if verify and msg.topic.startswith(prefix + "shadow/get/response/request_id=") and not msg.retain:
            try:
                returns.put_nowait((msg.topic.split("request_id=", 1)[1], read_report(msg.payload, device)))
            except queue.Full:
                pass
            return
        if msg.topic.startswith(prefix + "commands/request_id=") and not msg.retain:
            rid = msg.topic.split("request_id=", 1)[1]
            if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", rid):
                inbox.put(("command", (rid, parse_light(msg.payload))))

    client.on_connect = connected
    client.on_subscribe = subscribed
    client.on_message = receive
    client.on_disconnect = lambda *_: inbox.put(("error", "MQTT 连接已断开"))

    def send(topic, payload):
        result = client.publish(prefix + topic, json.dumps(payload), qos=1)
        result.wait_for_publish(timeout=8)
        if not result.is_published():
            raise TimeoutError("未收到 PUBACK")

    lamp = "OFF"
    sample = 0
    last_stamp = None

    def verify_report(values, stamp, reason):
        # PUBACK 与影子更新可能有时间差。每次请求均使用单独的编号。
        outcome = "timeout"
        for delay in (0.4, 1.0, 1.6):
            time.sleep(delay)
            rid = uuid.uuid4().hex
            send("shadow/get/request_id=" + rid, {"object_device_id": device, "service_id": SERVICE})
            until = time.monotonic() + 1.8
            while time.monotonic() < until:
                try:
                    correlation, cloud = returns.get(timeout=max(0, until - time.monotonic()))
                except queue.Empty:
                    break
                if correlation != rid:
                    continue
                if not cloud:
                    outcome = "missing_reported"
                elif cloud["event_time"] != stamp:
                    outcome = "sample_time_mismatch"
                elif not all(type(cloud[k]) in (int, str) and str(cloud[k]) == str(v)
                             for k, v in values.items()):
                    outcome = "values_mismatch"
                else:
                    log("shadow_verified", trigger=reason, **cloud)
                    return
                break
        log("shadow_unconfirmed", trigger=reason, reason=outcome)

    def report(reason):
        nonlocal last_stamp
        temp, humi = [(22, 44), (23, 46)][max(sample - 1, 0)]
        values = {"Temp": temp, "Humi": humi, "lampSt": lamp}
        utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        # 上报时间精确到秒。同一秒内收到命令时，等到下一秒再上报模拟值。
        if utc == last_stamp:
            time.sleep(1)
            utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        send("properties/report", {"services": [
            {"service_id": SERVICE, "event_time": utc, "properties": values}]})
        last_stamp = utc
        log("report_puback", trigger=reason, event_time=utc, **values)
        if verify:
            verify_report(values, utc, reason)

    log("start", transport="MQTTS", port=8883, service=SERVICE)
    client.connect(host, port=8883, keepalive=60)
    client.loop_start()
    start = time.monotonic()
    ready = False
    try:
        while True:
            now = time.monotonic()
            if args.stop_file and args.stop_file.exists():
                break
            if not ready and now - start > 25:
                raise TimeoutError("等待连接或订阅超时")
            if now - start >= args.seconds:
                break
            if ready and now >= next_sample:
                if sample < 2:
                    sample += 1
                    report("sample_" + str(sample))
                elif args.interval:
                    report("periodic")
                gap = 10 if sample == 1 else args.interval or float("inf")
                next_sample = time.monotonic() + gap
            try:
                kind, data = inbox.get(timeout=0.25)
            except queue.Empty:
                continue
            if kind == "error":
                raise RuntimeError(data)
            if kind == "connected":
                log("connected")
            elif kind == "ready":
                ready = True
                next_sample = time.monotonic()
                log("subscribed")
            elif kind == "command":
                rid, value = data
                code = 0 if value else 1
                log("command_received", Light=value, request_suffix=rid[-6:])
                if value:
                    lamp = value
                send("commands/response/request_id=" + rid,
                     {"result_code": code, "response_name": "COMMAND_RESPONSE",
                      "paras": {"lampSt": lamp}})
                log("response_puback", result_code=code, request_suffix=rid[-6:])
                if value:
                    report("command")
                    if sample >= 2 and args.interval:
                        next_sample = time.monotonic() + args.interval
    finally:
        client.disconnect()
        client.loop_stop()
        log("stopped")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="控制台接入信息中的设备侧 MQTTS 域名")
    parser.add_argument("--key", type=Path, required=True, help="本机私有的云设备凭据文件路径，需在仓库外")
    parser.add_argument("--log", type=Path, help="可选的脱敏 JSONL 日志（追加）")
    parser.add_argument("--seconds", type=int, default=900, help="运行秒数，默认 900")
    parser.add_argument("--interval", type=int, default=0,
                        help="前两次采样后每隔多少秒继续模拟上报，默认 0 为停止周期上报")
    parser.add_argument("--verify-shadow", action="store_true", help="上报后用设备侧 MQTTS 回查本车设备影子")
    parser.add_argument("--stop-file", type=Path, help="检测到此文件时退出")
    options = parser.parse_args()
    if not 20 <= options.seconds <= 7200:
        parser.error("运行时长应为 20 至 7200 秒。")
    if options.interval and not 15 <= options.interval <= 600:
        parser.error("上报间隔应为 0 或 15 至 600 秒。")
    try:
        run(options)
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, RuntimeError) as exc:
        print("模拟器停止", type(exc).__name__, str(exc), file=sys.stderr)
        sys.exit(1)
