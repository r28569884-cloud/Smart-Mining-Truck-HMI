"""组内串口桥的离线示例。固定使用 17 项模拟属性，不接串口、不联网、不读取凭据。"""
import json
import re
from decimal import Decimal, ROUND_HALF_UP

NUM = dict(Temp=100, Humi=100, Lumi=5000, carSpd=300, btrNum=100, elecST=60)
SWITCH = ("doorSt", "egnSt", "lampSt", "condiStr", "demiStr", "faceStr")
DIGITS = dict(wheelSt=7, fenDegree=3, tempDegree=3, carstaStr=3)
KEYS = set(NUM) | set(SWITCH) | set(DIGITS) | {"traffic"}

def unique(items):
    out = dict(items)
    if len(out) != len(items):
        raise ValueError("duplicate")
    return out

def parse_frame(raw):
    """只接收完整帧，忽略混入的串口调试文字。"""
    try:
        root = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
        service, = root["services"]
        if service["service_id"] != "SmartCockpit":
            return None
        p = service["properties"]
        if not isinstance(p, dict) or set(p) != KEYS or not all(isinstance(v, str) for v in p.values()):
            return None
        out = {}
        for name,limit in NUM.items():
            pattern = r"[0-9]{1,4}(?:\.[0-9]{1,3})?" if name in ("Temp","Humi") else r"[0-9]{1,4}"
            if not re.fullmatch(pattern, p[name]):
                return None
            value = Decimal(p[name])
            if value > limit:
                return None
            out[name] = int(value.to_integral_value(rounding=ROUND_HALF_UP))
        for name in SWITCH:
            if p[name] not in ("ON","OFF"):
                return None
            out[name] = p[name]
        for name, size in DIGITS.items():
            if not re.fullmatch(r"[0-9]{1,%d}" % size, p[name]):
                return None
            out[name] = p[name]
        if p["traffic"] not in ("ENGIN","CRASH","CONTRL","BLOCK"):
            return None
        out["traffic"] = p["traffic"]
        return out
    except (TypeError, ValueError, KeyError, RecursionError):
        return None

def payload(props):
    return json.dumps({"services":[{"service_id":"SmartCockpit","properties":props}]},
                      separators=(",",":"),allow_nan=False)
if __name__ == "__main__":
    sample = dict(Temp="20.6", Humi="40.6", Lumi="6", carSpd="0", btrNum="75", elecST="0",
                  doorSt="OFF", egnSt="OFF", lampSt="OFF", condiStr="OFF", demiStr="OFF",
                  faceStr="OFF", wheelSt="0", fenDegree="0", tempDegree="0", carstaStr="0", traffic="ENGIN")
    raw = payload(sample).encode("ascii")
    checked = parse_frame(raw)
    if checked is None or len(checked)!=17 or checked["Temp"]!=21 or checked["Humi"]!=41:
        raise RuntimeError("转换校验未通过")
    assert parse_frame(raw[:-1]) is None
    print("模拟输入（主板字符串）", raw.decode("ascii"))
    print("模拟输出（六个整数）", payload(checked))
    print("已拒绝截断帧。仅在离线验证字段转换，未发送任何命令。")
