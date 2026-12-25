"""规则回归场景：把 车外预警规则复测.txt 中的车外条目做成可重复执行的合成用例。

说明：原复测只记录了结论文字，没有给出当时的合成框坐标/图像尺寸。本文件按
APK 反编译得到的常量重新构造等价输入（图像 640x480 或 500x480，参数写在注释里），
用于验证“规则移植是否一致”，不代表原样例逐像素复现。
"""
from __future__ import annotations

import math

from carout.monitor import AdasMonitorV11, AdasMonitorV20
from carout.types import Detection

W, H = 640, 480


def box(label, x1, y1, w, h, conf=0.9):
    return Detection(label, x1, y1, x1 + w, y1 + h, conf)


def fmt(alarms) -> str:
    if not alarms:
        return "无告警"
    return " | ".join("%s L%d %s" % (a.kinds, a.level, a.text) for a in alarms)


def _run(fn):
    return fn


# ---- 单个场景函数：签名 (cls) -> list[Alarm] ----
def s_no_target(cls):
    m = cls()
    return m.update([], None, W, H, True, True, False, False, 0)


def s_ped_330(cls):
    m = cls()
    # d = 1.65 * (640*0.8) / 330 = 2.56 m < 5 → L3
    return m.update([box("pedestrian", 100, 50, 100, 330)], None, W, H, False, True, False, False, 0)


def s_ped_exact_10m(cls):
    m = cls()
    # W=500: f=400, d = 1.65*400/66 = 10.0 恰为 10 → 严格小于判定落 L1
    return m.update([box("pedestrian", 100, 100, 100, 66)], None, 500, H, False, True, False, False, 0)


def s_animal(cls):
    m = cls()
    # d = 0.6 * 512 / 200 = 1.536 → L3
    return m.update([box("animal", 100, 100, 150, 200)], None, W, H, False, True, False, False, 0)


def s_tiny_ped(cls):
    m = cls()
    # 框高 20 < 0.04*640=25.6 → 跳过
    return m.update([box("pedestrian", 100, 100, 20, 20)], None, W, H, False, True, False, False, 0)


def s_far_ped(cls):
    m = cls()
    # 框高 30：d=844.8/30=28.16 m > 20 → 无告警
    return m.update([box("pedestrian", 100, 100, 20, 30)], None, W, H, False, True, False, False, 0)


def s_head_only(cls):
    m = cls()
    return m.update(None, [box("head", 100, 100, 100, 100)], W, H, False, False, True, False, 0)


def s_head_helmet_overlap(cls):
    m = cls()
    head = box("head", 100, 100, 100, 100)
    helmet = box("helmet", 105, 105, 90, 100)   # IoU≈0.82 > 0.4
    return m.update(None, [head, helmet], W, H, False, False, True, False, 0)


def s_person_only(cls):
    m = cls()
    return m.update(None, [box("person", 100, 100, 200, 300)], W, H, False, False, True, False, 0)


def s_helmet_only(cls):
    m = cls()
    return m.update(None, [box("helmet", 100, 100, 100, 80)], W, H, False, False, True, False, 0)


def s_pothole_far(cls):
    m = cls()
    # 坑洞 risk=2，y2=200 < 320 → L2
    return m.update([box("pothole", 200, 100, 100, 100)], None, W, H, True, True, False, False, 0)


def s_pothole_near(cls):
    m = cls()
    # y2=400 > 320 → 升一级 → L3
    return m.update([box("pothole", 200, 300, 100, 100)], None, W, H, True, True, False, False, 0)


def s_bridge_far(cls):
    m = cls()
    return m.update([box("bridge_ahead", 100, 100, 100, 50)], None, W, H, True, False, False, False, 0)


def s_vehicle_only(cls):
    m = cls()
    # 车辆框高 200：d = 1.5*512/200 = 3.84 → 旧版误报“行人 约 4m”
    return m.update([box("vehicle", 200, 100, 200, 200)], None, W, H, True, True, False, False, 0)


def s_vehicle_only_range(cls):
    m = cls()
    return m.update([box("vehicle", 200, 100, 200, 200)], None, W, H, False, True, False, False, 0)


def s_ttc_equal_boxes(cls):
    m = cls()
    for i in range(6):
        alarms = m.update([box("vehicle", 200, 100, 200, 100)], None, W, H, False, False, False, True, i * 100)
    return alarms


def _approach_hs(end_ttc=0.5, fH=768.0, v=10.0, n=9, dt=0.1):
    """恒速接近序列：d(t)=v*(end_ttc + (t_end - t))，返回框高（像素）。"""
    t_end = (n - 1) * dt
    return [round(fH / (v * (end_ttc + (t_end - i * dt))), 2) for i in range(n)]


def _feed_ttc(m, hs, t0_ms=0, dt_ms=100, risk_on=False, range_on=False):
    alarms = []
    for i, h in enumerate(hs):
        alarms = m.update([box("vehicle", 200, 100, 200, h)], None, W, H,
                          risk_on, range_on, False, True, t0_ms + i * dt_ms)
    return alarms


def s_ttc_approach_05(cls):
    m = cls()
    return _feed_ttc(m, _approach_hs(0.5))


def s_ttc_approach_03(cls):
    m = cls()
    return _feed_ttc(m, _approach_hs(0.3))


def s_ttc_recede_12_from_zero(cls):
    m = cls()
    hs = [90 - 3 * i for i in range(12)]   # 框高越来越小 → 远离，从 0 级开始
    return _feed_ttc(m, hs)


def s_ttc_reset_then_static(cls):
    m = cls()
    _feed_ttc(m, _approach_hs(0.5))
    m.reset()
    return _feed_ttc(m, [100] * 6, t0_ms=5000)


def s_ttc_switch_far_recede(cls):
    """先接近到 L3，再切换到较远车辆并持续远离 12 帧（框高 40 → 29，逐帧递减）。"""
    m = cls()
    _feed_ttc(m, _approach_hs(0.5))
    hs = [40 - 1.0 * i for i in range(12)]
    return _feed_ttc(m, hs, t0_ms=5000)


def s_ttc_slow_recede_after_l3(cls):
    """补充：不突变、缓慢远离 → 旧窗口滑出后连续 12 帧非接近，V20 解除。"""
    m = cls()
    _feed_ttc(m, _approach_hs(0.5))
    hs = [153.6 - 4.0 * i for i in range(1, 25)]   # 149.6 → 57.6，逐帧比值≈0.97，不触发切换阈值
    return _feed_ttc(m, hs, t0_ms=5000)


# ---- 回归清单（仅车外条目，19 项） ----
CASES = [
    dict(id="F1-01", file="旧版规则检查(12项)", name="无目标时无车外预警", fn=s_no_target,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F1-02", file="旧版规则检查(12项)", name="行人框高 330 px，触发三级测距提醒", fn=s_ped_330,
         expected="行人测距 L3", expect_v11="行人测距 L3 行人 约 3m，请立即减速", expect_v20="行人测距 L3 行人 约 3m，请立即减速"),
    dict(id="F1-03", file="旧版规则检查(12项)", name="模拟行人恰为 10 m，一级测距提醒", fn=s_ped_exact_10m,
         expected="行人测距 L1", expect_v11="行人测距 L1 行人 约 10m，请减速避让", expect_v20="行人测距 L1 行人 约 10m，请减速避让"),
    dict(id="F1-04", file="旧版规则检查(12项)", name="通用动物框触发三级测距提醒", fn=s_animal,
         expected="动物测距 L3", expect_v11="动物测距 L3 动物 约 2m，请立即减速", expect_v20="动物测距 L3 动物 约 2m，请立即减速"),
    dict(id="F1-05", file="旧版规则检查(12项)", name="只有人头框时提示未戴头盔", fn=s_head_only,
         expected="头盔检测 L2", expect_v11="头盔检测 L2 检测到 1 人未佩戴头盔，请注意", expect_v20="头盔检测 L2 检测到 1 人未佩戴头盔，请注意"),
    dict(id="F1-06", file="旧版规则检查(12项)", name="重合头盔框抑制未佩戴提醒", fn=s_head_helmet_overlap,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-09", file="新增规则检查(21项)", name="坑洞 → L2", fn=s_pothole_far,
         expected="车外风险 L2 坑洞 · 注意，请减速", expect_v11="车外风险 L2 坑洞 · 注意，请减速", expect_v20="车外风险 L2 坑洞 · 注意，请减速"),
    dict(id="F2-10", file="新增规则检查(21项)", name="近处坑洞 → L3", fn=s_pothole_near,
         expected="车外风险 L3 坑洞 · 危险，请减速避让", expect_v11="车外风险 L3 坑洞 · 危险，请减速避让", expect_v20="车外风险 L3 坑洞 · 危险，请减速避让"),
    dict(id="F2-11", file="新增规则检查(21项)", name="微小行人框 → 无告警", fn=s_tiny_ped,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-12", file="新增规则检查(21项)", name="远处行人 → 无告警", fn=s_far_ped,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-13", file="新增规则检查(21项)", name="人框不等于裸头 → 无告警", fn=s_person_only,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-14", file="新增规则检查(21项)", name="头盔无裸头 → 无告警", fn=s_helmet_only,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-15", file="新增规则检查(21项)", name="只有车辆时不应报行人", fn=s_vehicle_only,
         expected="无告警（期望）", expect_v11="车外风险 L2 车辆 · 注意，请减速 | 行人测距 L3 行人 约 4m，请立即减速",
         expect_v20="车外风险 L2 车辆 · 注意，请减速", bug=True,
         bug_note="V11 误报行人测距（nearestPersonOrAnimal 未过滤标签，vehicle 先验高度 1.5 m 参与了测距）"),
    dict(id="F2-16", file="新增规则检查(21项)", name="等大车辆框 → 无告警", fn=s_ttc_equal_boxes,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-17", file="新增规则检查(21项)", name="车辆框持续增大 → L3 紧急制动（TTC 0.5s）", fn=s_ttc_approach_05,
         expected="碰撞预警 L3 紧急制动！（TTC 0.5s）", expect_v11="碰撞预警 L3 紧急制动！（TTC 0.5s）", expect_v20="碰撞预警 L3 紧急制动！（TTC 0.5s）"),
    dict(id="F2-18", file="新增规则检查(21项)", name="连续 12 个远离车辆框后应解除", fn=s_ttc_recede_12_from_zero,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-19", file="新增规则检查(21项)", name="重置后车辆静止 → 无告警", fn=s_ttc_reset_then_static,
         expected="无告警", expect_v11="无告警", expect_v20="无告警"),
    dict(id="F2-20", file="新增规则检查(21项)", name="快速接近后立即切换场景前 → L3（TTC 0.3s）", fn=s_ttc_approach_03,
         expected="碰撞预警 L3 紧急制动！（TTC 0.3s）", expect_v11="碰撞预警 L3 紧急制动！（TTC 0.3s）", expect_v20="碰撞预警 L3 紧急制动！（TTC 0.3s）"),
    dict(id="F2-21", file="新增规则检查(21项)", name="场景切换到较远车辆且持续远离 12 帧", fn=s_ttc_switch_far_recede,
         expected="无告警（期望）", expect_v11="碰撞预警 L3 紧急制动！", expect_v20="无告警", bug=True,
         bug_note="V11 对 NaN（未接近）直接保持原等级，切换场景后旧 L3 一直残留；V20 切换目标即复位并在连续 12 帧未接近后解除"),
]

# 非本岗位（车内 DMS / FatigueGate / 遗留物）条目，仅列出不计入车外统计
DMS_OUT_OF_SCOPE = [
    "F1-07 有人在座且有背包，未触发遗留", "F1-08 持续有背包且无人达到 10 秒，触发遗留提醒",
    "F1-09 人员回来后解除背包提醒", "F1-10 水瓶采用独立即时提醒，即使车里有人",
    "F1-11 正常睁眼特征不报疲劳", "F1-12 合成连续闭眼 1.7 秒，触发三级提醒",
    "F2-01 正常脸 → 无告警", "F2-02 闭眼 2 秒 → 疲劳 L3", "F2-03 张口 2 秒 → 疲劳 L1",
    "F2-04 头姿偏移 2 秒 → 疲劳 L1", "F2-05 手机 4 次 → 无告警", "F2-06 手机 5 次 → 使用手机 L2",
    "F2-07 香烟 5 次 → 吸烟 L2", "F2-08 5 次检出眼睛却未检出安全带 → 未系安全带 L1",
]