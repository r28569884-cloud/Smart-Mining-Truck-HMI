"""解码教学主板 SmartCockpit 数据。只读 USB UART，拒收不完整帧。"""

from decimal import Decimal, ROUND_HALF_UP
import json
import re

import serial
from serial.tools import list_ports


NUM = dict(Temp=100, Humi=100, Lumi=5000, carSpd=300, btrNum=100, elecST=60)
SWITCH = ("doorSt", "egnSt", "lampSt", "condiStr", "demiStr", "faceStr")
DIGITS = dict(wheelSt=7, fenDegree=3, tempDegree=3, carstaStr=3)
TRAFFIC = ("ENGIN", "CRASH", "CONTRL", "BLOCK")
KEYS = frozenset((*NUM, *SWITCH, *DIGITS, "traffic"))
START = re.compile(rb"-{20}\s+create JSON tree\s+-{19}")
END = re.compile(rb"-{20}create JSON tree\s+-{19}")
VOICE_LOG = re.compile(rb"info=[0-9a-fA-F]{1,2} *\r?\nusart_su_RXpacket=[0-9a-fA-F]{1,2} *\r?\n")
VOICE_FIRST = re.compile(rb"info=[0-9a-fA-F]{1,2} *\r?$")


def open_board(port):
    """仅打开用户选择的 CH340 主板口，无终端回显或串口写入。"""
    if not isinstance(port, str) or not re.fullmatch(r"COM[1-9][0-9]{0,2}", port.strip().upper()):
        raise ValueError("请填写主板 USB UART 对应的 COM 号。")
    port = port.strip().upper()
    info = next((p for p in list_ports.comports() if p.device.upper() == port), None)
    if info is None or "CH340" not in (info.description or "").upper():
        raise RuntimeError(f"{port} 未找到 CH340。请检查 USB UART 数据线、串口号及驱动。")
    stream = serial.Serial(port=None, baudrate=115200, timeout=0.25, rtscts=False, dsrdtr=False)
    stream.dtr = False
    stream.rts = False
    stream.port = port
    try:
        stream.open()
    except (OSError, serial.SerialException):
        stream.close()
        raise RuntimeError(f"无法打开 {port}。请退出通信猫等占用主板串口的程序。") from None
    return stream


def board_lines(s):
    """按行提供串口数据。空字节串允许主循环在无输入时处理超时和退出。"""
    pending = b""
    while True:
        part = s.read(2048)
        if part:
            pending += part
            if len(pending) > 12000:
                pending = b""
                yield b""
                continue
            # 语音中断可能在 JSON 键名中间插入两行调试信息，只移除已知成对标记。
            pending = VOICE_LOG.sub(b"", pending)
            while b"\n" in pending:
                line, rest = pending.split(b"\n", 1)
                if VOICE_FIRST.search(line) and b"\n" not in rest:
                    break
                pending = rest
                yield line
        yield b""


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("JSON 键重复")
    return result


def parse_frame(raw):
    """限定实训程序的服务、字符串字段、取值范围及枚举。"""
    try:
        root = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
        service, = root["services"]
        if service["service_id"] != "SmartCockpit":
            return None
        p = service["properties"]
        if not isinstance(p, dict) or set(p) != KEYS or not all(isinstance(v, str) for v in p.values()):
            return None
        out = {}
        for name, limit in NUM.items():
            pattern = r"[0-9]{1,4}(?:\.[0-9]{1,3})?" if name in ("Temp", "Humi") else r"[0-9]{1,4}"
            if not re.fullmatch(pattern, p[name]):
                return None
            value = Decimal(p[name])
            if value > limit:
                return None
            out[name] = int(value.to_integral_value(rounding=ROUND_HALF_UP))
        for name in SWITCH:
            if p[name] not in ("ON", "OFF"):
                return None
            out[name] = p[name]
        for name, size in DIGITS.items():
            if not re.fullmatch(r"[0-9]{1,%d}" % size, p[name]):
                return None
            out[name] = p[name]
        if p["traffic"] not in TRAFFIC:
            return None
        out["traffic"] = p["traffic"]
        return out
    except (TypeError, ValueError, KeyError, RecursionError):
        return None


class Frames:
    """遇到开头标记重新同步，收到结尾标记后才允许输出属性。"""

    def __init__(self):
        self.buf = None
        self.bad = 0
        self.good = 0

    def feed(self, line):
        line = line.strip()
        if START.fullmatch(line):
            if self.buf is not None:
                self.bad += 1
            self.buf = bytearray()
        elif self.buf is not None:
            if END.fullmatch(line):
                props = parse_frame(self.buf)
                self.buf = None
                if props is None:
                    self.bad += 1
                else:
                    self.good += 1
                return props
            if len(line) + len(self.buf) > 1800:
                self.buf = None
                self.bad += 1
            else:
                self.buf.extend(line + b"\n")
        return None


def payload(props):
    """仅序列化与解析器一致的 17 项属性。"""
    if not isinstance(props, dict) or set(props) != KEYS:
        raise ValueError("座舱属性缺失或有多余字段")
    for key, limit in NUM.items():
        if type(props[key]) is not int or not 0 <= props[key] <= limit:
            raise ValueError("数值属性不合法")
    if any(props[key] not in ("ON", "OFF") for key in SWITCH) or props["traffic"] not in TRAFFIC:
        raise ValueError("枚举属性不合法")
    for key, digits in DIGITS.items():
        if not isinstance(props[key], str) or not re.fullmatch(r"[0-9]{1,%d}" % digits, props[key]):
            raise ValueError("数字字符串属性不合法")
    return json.dumps({"services": [{"service_id": "SmartCockpit", "properties": props}]},
                      separators=(",", ":"), allow_nan=False)
