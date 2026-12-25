"""AdasMonitor 规则引擎。

- AdasMonitorV11：按 CarInfo-Offline-1.1.apk 中 classes2.dex 的
  Lcom/chongqing/carinfo/dms/AdasMonitor; 字节码逐条移植（当前版本行为）。
  包含两处已知缺陷（见 README 与回归报告），仅用于复现旧版测试结果，不要用于新功能。
- AdasMonitorV20：修复两处已知缺陷，用旧九类模型做对照。
- AdasMonitorV30：配套 road_user11 / road_hazard11 的逐帧告警和事件状态。

常量来源（2026-12-25 反编译核对，均为 APK 内联字面量）：
  F_RATIO=0.8, H_PERSON=1.65, H_ANIMAL=0.6, H_VEHICLE=1.5
  距离分级：d<5 L3；d<10 L2；d<20 L1（严格小于，恰为 10 m 落 L1）
  最小目标框高：h >= 0.04 * 图像宽
  ADAS_RISK = [3,2,2,3,1,1,1,1,0]，框底边 y2 > 2/3*图高 且 risk<=2 时升 1 级（上限 3）
  IOU_DEDUP=0.4（head 与 helmet IoU>0.4 视为同一顶帽子，抑制未佩戴计数）
  TTC：窗口 9 帧、至少 4 帧、框高<5 px 不参与、斜率非负返回 NaN；
       升档阈值 2.5/1.5/0.8 各减 0.1（2.4/1.4/0.7），降档阈值 2.9/1.9/1.2
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .types import Alarm, Detection, f32

ADAS_NAMES = [
    "pedestrian", "pothole", "vehicle", "animal", "speed_breaker",
    "left_hand_curve", "right_hand_curve", "bridge_ahead", "name_board",
]
ADAS_CN = ["行人", "坑洞", "车辆", "动物", "减速带", "左弯道", "右弯道", "桥梁", "店招"]
ADAS_RISK = [3, 2, 2, 3, 1, 1, 1, 1, 0]
# 先用实际模型的类别表解码。两个模型的同一编号可表示不同目标。
# 顺序同时定义一次采样内多类事件的返回顺序。
ROAD_USERS = {
    "pedestrian": ("行人", 3),
    "bicycle": ("自行车", 2),
    "motorcycle": ("摩托车", 2),
    "vehicle": ("车辆", 2),
    "animal": ("动物", 3),
}
ROAD_HAZARDS = {
    "roadblock": ("交通锥", 2),
    "pothole": ("坑洞", 2),
}
ROAD_V3 = {**ROAD_USERS, **ROAD_HAZARDS}
HELMET_NAMES = ["helmet", "head", "person"]
HEIGHTS = {"pedestrian": 1.65, "animal": 0.6, "vehicle": 1.5}

F_RATIO = 0.8
H_PERSON = 1.65
H_ANIMAL = 0.6
H_VEHICLE = 1.5
IOU_DEDUP = 0.4
TTC_WIN = 9
TTC_L1, TTC_L2, TTC_L3 = 2.5, 1.5, 0.8
TTC_DL_UP = 0.1      # 升档余量：ttc < 阈值 - 0.1 才升
TTC_DN_OFFSET = 0.4  # 降档余量：字节码内联数组为 2.9/1.9/1.2 = 阈值 + 0.4
TTC_DL_DN = 0.3      # APK 常量字段声明值（未参与 ttcStep 内联数组）
MIN_BOX_W_RATIO = 0.04
TTC_MIN_BOX_H = 5.0

VOICE_OF_LABEL = {
    "pedestrian": "f_adas_ped",
    "animal": "f_adas_animal",
    "pothole": "f_adas_pothole",
}


def _cn_of(label: str) -> str:
    if label in ROAD_V3:
        return ROAD_V3[label][0]
    return ADAS_CN[ADAS_NAMES.index(label)] if label in ADAS_NAMES else label


def _voice_of(label: str) -> str:
    return VOICE_OF_LABEL.get(label, "f_adas_road")


def _fmt0(x: float) -> str:
    """Java String.format("%.0f") 对正数四舍五入。"""
    return "%d" % int(math.floor(x + 0.5))


def _fmt1(x: float) -> str:
    return "%.1f" % (math.floor(x * 10.0 + 0.5) / 10.0)


def height_of(label: str):
    return HEIGHTS.get(label)


def iou(a: Detection, b: Detection) -> float:
    ix1, iy1 = max(a.x1, b.x1), max(a.y1, b.y1)
    ix2, iy2 = min(a.x2, b.x2), min(a.y2, b.y2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = f32(iw * ih)
    union = f32(f32(a.area() + b.area()) - inter)
    return f32(inter / union) if union > 0 else 0.0


class AdasMonitorV11:
    """CarInfo-Offline-1.1 当前版本行为（含两处已知缺陷，仅作对照基线）。"""

    VERSION = "carout-1.1-legacy"

    def __init__(self) -> None:
        self.ttc_ts: list[float] = []
        self.ttc_hs: list[float] = []
        self.ttc_level: int = 0

    # ---------- 基础几何 ----------
    @staticmethod
    def _height_of(label: str):
        return height_of(label)

    def range_by_height(self, det: Detection, img_w: int) -> float:
        hr = self._height_of(det.label)
        if hr is None:
            return -1.0
        f = f32(f32(img_w) * f32(F_RATIO))
        return f32(f32(hr * f) / det.h())

    def nearest_person_or_animal(self, dets, img_w: int, img_h: int | None = None):
        """V11 原版：未按标签过滤（缺陷 #1 根因）。"""
        best = None
        best_d = f32(3.4028234663852886e38)
        min_h = f32(f32(img_w) * f32(MIN_BOX_W_RATIO))
        for det in dets:
            if det.h() < min_h:
                continue
            d = self.range_by_height(det, img_w)
            if 0.0 < d < best_d:
                best_d = d
                best = det
        return best

    # ---------- 风险融合 ----------
    def risk_of(self, det: Detection, img_h: int) -> int:
        if det.label not in ADAS_NAMES:
            return 0
        risk = ADAS_RISK[ADAS_NAMES.index(det.label)]
        near_line = f32(f32(f32(img_h) * 2.0) / 3.0)
        if det.y2 > near_line and risk <= 2:
            risk += 1
        return min(risk, 3)

    def fuse_top(self, dets, img_h: int):
        lv, top = 0, None
        for d in dets:
            r = self.risk_of(d, img_h)
            if r > lv:
                lv, top = r, d
        return top if lv > 0 else None

    # ---------- 头盔（旧版仅计数） ----------
    def count_no_helmet(self, dets) -> int:
        heads = [d for d in dets if d.label == "head"]
        helmets = [d for d in dets if d.label == "helmet"]
        cnt = 0
        for hd in heads:
            covered = any(iou(hd, hm) > IOU_DEDUP for hm in helmets)
            if not covered:
                cnt += 1
        return cnt

    # ---------- TTC ----------
    @staticmethod
    def largest_vehicle(dets):
        best = None
        for d in dets:
            if d.label == "vehicle" and (best is None or d.h() > best.h()):
                best = d
        return best

    def ttc_update(self, h: float, t: float) -> float:
        h = f32(h)
        t = f32(t)
        if h < TTC_MIN_BOX_H:
            return float("nan")
        self.ttc_ts.append(t)
        self.ttc_hs.append(h)
        if len(self.ttc_ts) > TTC_WIN:
            self.ttc_ts.pop(0)
            self.ttc_hs.pop(0)
        n = len(self.ttc_ts)
        if n < 4:
            return float("nan")
        last = self.ttc_ts[-1]
        s_t = s_u = s_tt = s_tu = 0.0
        for i in range(n):
            dt = f32(self.ttc_ts[i] - last)
            u = f32(f32(1000.0) / self.ttc_hs[i])
            s_t = f32(s_t + dt)
            s_u = f32(s_u + u)
            s_tt = f32(s_tt + f32(dt * dt))
            s_tu = f32(s_tu + f32(dt * u))
        denom = f32(f32(f32(n) * s_tt) - f32(s_t * s_t))
        if abs(denom) < 1e-7:
            return float("nan")
        k = f32(f32(f32(f32(n) * s_tu) - f32(s_t * s_u)) / denom / 1000.0)
        if k > -1e-12:  # 斜率不够负 = 未接近（或匀速远离/静止）
            return float("nan")
        return f32(f32(1.0 / self.ttc_hs[-1]) / (-k))

    def ttc_step(self, ttc: float) -> int:
        if math.isnan(ttc):
            return self.ttc_level
        up = (TTC_L1, TTC_L2, TTC_L3)
        dn = (TTC_L1 + TTC_DN_OFFSET, TTC_L2 + TTC_DN_OFFSET, TTC_L3 + TTC_DN_OFFSET)
        while self.ttc_level < 3 and ttc < f32(up[self.ttc_level] - f32(TTC_DL_UP)):
            self.ttc_level += 1
        while self.ttc_level > 0 and ttc > f32(dn[self.ttc_level - 1]):
            self.ttc_level -= 1
        return self.ttc_level

    def reset(self) -> None:
        self.ttc_ts.clear()
        self.ttc_hs.clear()
        self.ttc_level = 0

    # ---------- 主入口 ----------
    def update(self, adas_dets, helmet_dets, img_w: int, img_h: int,
               risk_on: bool, range_on: bool, helmet_on: bool, ttc_on: bool,
               ts_ms: int):
        """返回 Alarm 列表。adas_dets/helmet_dets 为 None 表示该模型本帧未跑。"""
        alarms: list[Alarm] = []
        if adas_dets is not None and (risk_on or range_on):
            top = self.fuse_top(adas_dets, img_h)
            if risk_on and top is not None:
                level = self.risk_of(top, img_h)
                voice = _voice_of(top.label)
                cn = _cn_of(top.label)
                if level >= 3:
                    msg = cn + " · 危险，请减速避让"
                elif level == 2:
                    msg = cn + " · 注意，请减速"
                else:
                    msg = cn + " · 前方提示"
                alarms.append(Alarm("车外风险", msg, level, voice))
            if range_on:
                p = self.nearest_person_or_animal(adas_dets, img_w, img_h)
                if p is not None:
                    d = self.range_by_height(p, img_w)
                    if d > 0:
                        if d < 5.0:
                            lv, voice = 3, "f_ped_close"
                        elif d < 10.0:
                            lv, voice = 2, "f_adas_ped"
                        elif d < 20.0:
                            lv, voice = 1, "f_adas_ped"
                        else:
                            lv, voice = 0, ""
                        if lv > 0:
                            is_animal = p.label == "animal"
                            name = "动物" if is_animal else "行人"
                            kinds = "动物测距" if is_animal else "行人测距"
                            advice = "请立即减速" if lv >= 3 else "请减速避让"
                            msg = "%s 约 %sm，%s" % (name, _fmt0(d), advice)
                            alarms.append(Alarm(kinds, msg, lv, voice))
        if helmet_dets is not None and helmet_on:
            n = self.count_no_helmet(helmet_dets)
            if n > 0:
                alarms.append(Alarm("头盔检测", "检测到 %d 人未佩戴头盔，请注意" % n, 2, "f_helmet_no"))
        if adas_dets is not None and ttc_on:
            v = self.largest_vehicle(adas_dets)
            if v is not None:
                ttc = self.ttc_update(v.h(), f32(f32(ts_ms) / 1000.0))
                level = self.ttc_step(ttc)
                if level > 0:
                    base = ["注意车距", "前方车辆接近，请制动", "紧急制动！"][level - 1]
                    suffix = "" if math.isnan(ttc) else "（TTC %ss）" % _fmt1(ttc)
                    tag = ["f_ttc_l1", "f_ttc_l2", "f_ttc_l3"][level - 1]
                    alarms.append(Alarm("碰撞预警", base + suffix, level, tag))
        return alarms


class AdasMonitorV20(AdasMonitorV11):
    """修复版：

    #1 测距只对 pedestrian / animal 生效（nearest_person_or_animal 按标签过滤），
       纯车辆画面不再误报“行人测距”。
    #2 场景切换 / 持续远离时清理旧 TTC：
       - 目标框高突变（>1.8 倍或 <0.55 倍）或时间间隔 >1 s 视为切换目标，清空窗口并复位等级；
       - 连续 12 帧未接近（远离、静止、框太小、无车辆目标）后解除碰撞告警。
    """

    VERSION = "carout-2.0-fixed"
    RECEDE_CLEAR_FRAMES = 12
    SWITCH_RATIO_HI = 1.8
    SWITCH_RATIO_LO = 0.55
    SWITCH_GAP_S = 1.0

    def __init__(self) -> None:
        super().__init__()
        self._recede = 0
        self._last_h = None
        self._last_t = None

    def reset(self) -> None:
        super().reset()
        self._recede = 0
        self._last_h = None
        self._last_t = None

    def nearest_person_or_animal(self, dets, img_w: int, img_h: int | None = None):
        only = [d for d in dets if d.label in ("pedestrian", "animal")]
        return super().nearest_person_or_animal(only, img_w)

    def _clear_ttc(self) -> None:
        self.ttc_ts.clear()
        self.ttc_hs.clear()
        self.ttc_level = 0
        self._recede = 0

    def ttc_update(self, h: float, t: float) -> float:
        h = f32(h)
        t = f32(t)
        if self._last_h is not None and self._last_t is not None:
            gap = t - self._last_t
            ratio = h / self._last_h if self._last_h > 0 else 0.0
            if gap > self.SWITCH_GAP_S or ratio > self.SWITCH_RATIO_HI or 0.0 < ratio < self.SWITCH_RATIO_LO:
                self._clear_ttc()
        if h < TTC_MIN_BOX_H:
            self._recede += 1
            self._last_h, self._last_t = h, t
            return float("nan")
        ttc = super().ttc_update(h, t)
        if math.isnan(ttc):
            self._recede += 1
        else:
            self._recede = 0
        self._last_h, self._last_t = h, t
        return ttc

    def ttc_step(self, ttc: float) -> int:
        if math.isnan(ttc):
            if self._recede >= self.RECEDE_CLEAR_FRAMES:
                self._clear_ttc()
            return self.ttc_level
        return super().ttc_step(ttc)

    def _mark_no_target(self) -> None:
        self._recede += 1
        self._last_h = None
        self._last_t = None
        if self._recede >= self.RECEDE_CLEAR_FRAMES:
            self._clear_ttc()

    def update(self, adas_dets, helmet_dets, img_w: int, img_h: int,
               risk_on: bool, range_on: bool, helmet_on: bool, ttc_on: bool,
               ts_ms: int):
        if ttc_on and adas_dets is not None and self.largest_vehicle(adas_dets) is None:
            self._mark_no_target()
            return super().update(adas_dets, helmet_dets, img_w, img_h,
                                  risk_on, range_on, helmet_on, False, ts_ms)
        return super().update(adas_dets, helmet_dets, img_w, img_h,
                              risk_on, range_on, helmet_on, ttc_on, ts_ms)


@dataclass
class _Track:
    hits: int = 0
    misses: int = 0
    peak: int = 0
    event_id: str = ""
    last_ms: int = -1


class AdasMonitorV30(AdasMonitorV20):
    """电脑端与安卓对照用。每路相机使用一个实例，切换任务或镜头时 reset。

    update 沿用逐帧提示接口，events 独立处理车外风险的去重、升级和解除。
    单帧未检出或标签不受支持均不能推断车辆可以通行。
    安全帽的连续帧确认由 carout.helmet 单独处理。
    """

    VERSION = "carout-3.0"
    CONF_MIN = 0.30
    HIT_FRAMES = 2
    MISS_FRAMES = 3
    GAP_MS = 1000

    def __init__(self) -> None:
        super().__init__()
        self._tracks = {label: _Track() for label in ROAD_V3}

    def reset(self) -> None:
        super().reset()
        self._tracks = {label: _Track() for label in ROAD_V3}

    @classmethod
    def _valid_box(cls, det: Detection, img_h: int, img_w: int | None = None) -> bool:
        if det is None or not cls.CONF_MIN <= det.confidence <= 1.0:
            return False
        if not all(math.isfinite(x) and abs(x) <= 3.4028234663852886e38
                   for x in (det.x1, det.y1, det.x2, det.y2)):
            return False
        visible_h = min(img_h, det.y2) - max(0, det.y1)
        if visible_h <= 0 or det.x2 <= max(0, det.x1):
            return False
        if img_w is None:
            return True
        visible_w = min(img_w, det.x2) - max(0, det.x1)
        # 纯色帧出现过几乎覆盖全图的摩托车假框。只排除此类极端框。
        return visible_w > 0 and not (
            det.label == "motorcycle" and visible_w >= 0.98 * img_w and visible_h >= 0.98 * img_h
        )

    def risk_of(self, det: Detection, img_h: int, img_w: int | None = None) -> int:
        if not self._valid_box(det, img_h, img_w) or det.label not in ROAD_V3:
            return 0
        base = ROAD_V3[det.label][1]
        return min(3, base + int(f32(det.y2) > f32(2.0 * img_h / 3.0)))

    @classmethod
    def distinct_hazards(cls, users, hazards, img_w, img_h):
        """同帧行人与交通锥框几乎重合时保留行人，避免红衣行人触发双重提示。"""
        if users is None or hazards is None:
            return hazards
        people = [d for d in users if cls._valid_box(d, img_h, img_w) and d.label == "pedestrian"]
        return [d for d in hazards if cls._valid_box(d, img_h, img_w) and not (
            d.label == "roadblock" and any(iou(p, d) >= 0.80 for p in people))]

    def nearest_person_or_animal(self, dets, img_w: int, img_h: int | None = None):
        # 上下贴边时框高不可靠，保留风险提示、跳过高度估距。
        if img_h is not None:
            dets = [d for d in dets if 0 < d.y1 and d.y2 < img_h]
        return super().nearest_person_or_animal(dets, img_w)

    def update(self, adas_dets, helmet_dets, img_w: int, img_h: int,
               risk_on: bool, range_on: bool, helmet_on: bool, ttc_on: bool,
               ts_ms: int):
        def filtered(dets):
            if dets is None:
                return None
            return [d for d in dets if self._valid_box(d, img_h, img_w)]

        road = filtered(adas_dets)
        return super().update(self.distinct_hazards(road, road, img_w, img_h), filtered(helmet_dets), img_w, img_h,
                              risk_on, range_on, helmet_on, ttc_on, ts_ms)

    def events(self, dets, img_w: int, img_h: int, ts_ms: int) -> list[dict]:
        """每个采样时刻合并道路和路障框调用一次。传 None 表示未推理，[] 表示空帧。

        事件 ID 在本次回放内有效。返回的本地事件用于界面和规则对照，
        对接后台时须另按任务协议补齐来源、车辆、时间等字段。
        """
        boxes = None if dets is None else list(dets)
        boxes = self.distinct_hazards(boxes, boxes, img_w, img_h)
        return self._changes(ROAD_V3, boxes, img_w, img_h, ts_ms)

    def events_by_model(self, users, hazards, img_w: int, img_h: int, ts_ms: int) -> list[dict]:
        """安卓双路接口。各模型独立计时，轮流推理时给跳过的模型传 None。"""
        users = None if users is None else list(users)
        hazards = self.distinct_hazards(users, hazards, img_w, img_h)
        return (self._changes(ROAD_USERS, users, img_w, img_h, ts_ms) +
                self._changes(ROAD_HAZARDS, hazards, img_w, img_h, ts_ms))

    def _changes(self, labels, dets, img_w, img_h, ts_ms):
        if dets is None or img_w <= 0 or img_h <= 0 or type(ts_ms) is not int or ts_ms < 0:
            return []
        levels = {}
        for det in dets:
            if det is not None and det.label in labels:
                levels[det.label] = max(levels.get(det.label, 0), self.risk_of(det, img_h, img_w))

        changes = []
        for label in labels:
            track = self._tracks[label]
            if ts_ms <= track.last_ms:
                continue
            if ts_ms - track.last_ms > self.GAP_MS:
                track.hits = track.misses = 0
            track.last_ms = ts_ms
            level = levels.get(label, 0)
            if level:
                track.misses = 0
                track.hits = min(self.HIT_FRAMES, track.hits + 1)
                if track.peak == 0 and track.hits >= self.HIT_FRAMES:
                    track.event_id = f"{label}-{ts_ms}"
                    state = "active"
                elif track.peak and level > track.peak:
                    state = "escalated"
                else:
                    continue
            else:
                track.hits = 0
                if not track.peak:
                    continue
                track.misses += 1
                if track.misses < self.MISS_FRAMES:
                    continue
                state = "cleared"
            track.peak = level
            changes.append({"label": label, "state": state, "level": level, "eventId": track.event_id})
        return changes
