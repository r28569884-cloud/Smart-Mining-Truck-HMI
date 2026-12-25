"""基础数据结构：检测框（与 APK 中 Detection 字段对齐）与告警（与 DmsMonitor.Alarm 对齐）。"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field


def f32(x: float) -> float:
    """按 IEEE-754 单精度取整，复现 Java float 运算在阈值边界上的行为。"""
    return struct.unpack("!f", struct.pack("!f", float(x)))[0]


@dataclass
class Detection:
    """检测框。坐标为原图像素坐标，原点左上角。

    字段与 APK 内 com.chongqing.carinfo.dms.Detection 一一对应：
    label 为英文类别名（pedestrian/pothole/vehicle/animal/... 或 helmet/head/person）。
    """

    label: str
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float = 1.0
    class_id: int = -1

    def h(self) -> float:
        return f32(self.y2 - self.y1)

    def w(self) -> float:
        return f32(self.x2 - self.x1)

    def area(self) -> float:
        return f32(self.w() * self.h())

    def cx(self) -> float:
        return (self.x1 + self.x2) / 2.0

    def cy(self) -> float:
        return (self.y1 + self.y2) / 2.0


@dataclass
class Alarm:
    """告警条目。kinds 为标题（如“车外风险”），text 为正文，level 为 1/2/3，tag 为语音键。"""

    kinds: str
    text: str
    level: int
    tag: str = ""

    def to_dict(self) -> dict:
        return {"kinds": self.kinds, "text": self.text, "level": self.level, "tag": self.tag}