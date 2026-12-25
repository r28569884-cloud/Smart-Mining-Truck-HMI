r"""生成交付用图表（matplotlib，需在有 matplotlib 的环境运行，例如 base anaconda）。

用法：
  <base_python>\python.exe -X utf8 code\tools\make_charts.py

输出到 04_成员3交付/05_图表/：
  01_行人测距曲线与误差.png      规则引擎 d=H*0.8*图宽/框高 的分级界线与框高误差传播
  02_TTC分级仿真_V11与V20对比.png 用真实规则引擎跑“接近→静止/远离”，对比旧版卡死在 L3 与修复版解除
  03_真实训练曲线.png             三个真实模型 25/18/20 轮损失与验证集总体指标（取自 results.csv）
  04_真实测试集逐类指标.png       三个真实模型在 test 集的逐类 P/R/mAP50/mAP50-95
  05_真实数据划分与类别分布.png   三套真实数据划分与各类 train/test 实例数
"""
from __future__ import annotations

import csv
import json
import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
ROOT = os.path.dirname(CODE)
OUT = os.path.join(ROOT, "05_图表")
sys.path.insert(0, CODE)

from carout.monitor import AdasMonitorV11, AdasMonitorV20  # noqa: E402
from carout.types import Detection  # noqa: E402

for fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    if os.path.exists(fp):
        font_manager.fontManager.addfont(fp)
plt.rcParams["font.family"] = "Microsoft YaHei"
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 130

F_RATIO = 0.8


def chart_distance():
    W = 1280
    hs = list(range(15, 620))
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8))
    ax = axes[0]
    for label, H, color in (("行人 H=1.65m", 1.65, "#d62728"), ("车辆 H=1.50m", 1.5, "#1f77b4"), ("动物 H=0.60m", 0.6, "#2ca02c")):
        ds = [H * F_RATIO * W / h for h in hs]
        ax.plot(hs, ds, color=color, lw=2.2, label=label)
    for y, txt in ((5, "L3  <5 m"), (10, "L2  <10 m"), (20, "L1  <20 m")):
        ax.axhline(y, color="gray", ls="--", lw=1)
        ax.text(615, y + 0.5, txt, ha="right", va="bottom", fontsize=9, color="#444")
    ax.scatter([400], [1.65 * F_RATIO * 1265 / 400], color="#d62728", zorder=5, s=45)
    ax.annotate("图11-8 实测样例\n框高≈400 px @图宽1265\n→ d≈4.17 m → L3 行人测距",
                xy=(400, 1.65 * F_RATIO * 1265 / 400), xytext=(215, 27.5), fontsize=9,
                arrowprops=dict(arrowstyle="->", color="#d62728"))
    ax.set_ylim(0, 40)
    ax.set_xlim(0, 620)
    ax.set_xlabel("目标框高度 h（像素，图宽 1280）")
    ax.set_ylabel("单目高度估计距离 d（米）")
    ax.set_title("测距公式 d = H × 0.8 × 图宽 / 框高 与分级阈值", fontsize=11)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9, loc="upper right")

    ax = axes[1]
    W2 = 1280
    ds = [2 + 0.05 * i for i in range(560)]  # 2..30 m
    for dh, color in ((2, "#ff7f0e"), (5, "#9467bd")):
        rel = []
        for d in ds:
            h = 1.65 * F_RATIO * W2 / d
            if h <= dh:
                rel.append(float("nan"))
                continue
            d_est = 1.65 * F_RATIO * W2 / (h - dh)
            rel.append((d_est - d) / d * 100.0)
        ax.plot(ds, rel, color=color, lw=2, label="框高误差 −%d px（框偏小 → 距离偏大）" % dh)
    ax.set_yscale("log")
    ax.set_xlim(2, 30)
    ax.set_xlabel("真实距离 d（米，行人，图宽 1280）")
    ax.set_ylabel("距离相对误差（%，对数轴）")
    ax.set_title("框高测量误差对测距的影响（越远越敏感）", fontsize=11)
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=8.5)
    fig.tight_layout()
    p = os.path.join(OUT, "01_行人测距曲线与误差.png")
    fig.savefig(p)
    plt.close(fig)
    return p


def chart_ttc():
    """fps=10，真实 TTC=4 s 匀速接近（1/h 线性），到第 37 帧（TTC≈0.3 s、框高 373 px）后
    第 38 帧突然换成远处的新车辆目标（框高 60 px，属场景/目标突变）。"""
    W, Himg = 1280, 720
    v11, v20 = AdasMonitorV11(), AdasMonitorV20()
    frames, lv11, lv20 = [], [], []
    SWITCH_F = 38
    for f in range(0, 100):
        t = f * 0.1
        if f < SWITCH_F:
            h = 28.0 / (1.0 - t / 4.0)
        else:
            h = 60.0  # 新目标/远离后的车辆，框高保持不变
        w = h * 1.2
        x1 = W / 2 - w / 2
        y2 = 705.0
        det = [Detection("vehicle", x1, y2 - h, x1 + w, y2, 0.9)]
        a = v11.update(det, None, W, Himg, True, True, False, True, int(t * 1000))
        b = v20.update(det, None, W, Himg, True, True, False, True, int(t * 1000))
        frames.append(f)
        lv11.append(max([x.level for x in a if x.kinds == "碰撞预警"], default=0))
        lv20.append(max([x.level for x in b if x.kinds == "碰撞预警"], default=0))

    first3_11 = next((f for f, l in zip(frames, lv11) if l == 3), None)
    first3_20 = next((f for f, l in zip(frames, lv20) if l == 3), None)
    clear20 = next((f for f in frames if f >= SWITCH_F and lv20[f] == 0), None)
    rec = {"fps": 10, "trueTTC_s": 4.0, "approachUntilFrame": SWITCH_F - 1, "switchAtFrame": SWITCH_F,
           "switchBoxHeightRatio": round(60.0 / (28.0 / (1.0 - (SWITCH_F - 1) * 0.1 / 4.0)), 4),
           "v11": {"firstL3Frame": first3_11, "levelAtFrame99": lv11[-1], "stuckAtL3": lv11[-1] == 3,
                   "levelSeqSample": {str(f): lv11[f] for f in (0, 20, 30, 34, 38, 39, 40, 45, 60, 99)}},
           "v20": {"firstL3Frame": first3_20, "clearToL0Frame": clear20, "levelAtFrame99": lv20[-1],
                   "levelSeqSample": {str(f): lv20[f] for f in (0, 20, 30, 34, 38, 39, 40, 45, 60, 99)}}}
    with open(os.path.join(OUT, "ttc_simulation.json"), "w", encoding="utf-8") as fp:
        json.dump(rec, fp, ensure_ascii=False, indent=2)

    fig, ax = plt.subplots(figsize=(11.5, 4.6))
    ax.axvspan(0, SWITCH_F - 0.5, color="#e8f1fb", alpha=0.9)
    ax.axvspan(SWITCH_F - 0.5, 99, color="#fdecea", alpha=0.9)
    ax.step(frames, lv11, where="post", color="#d62728", lw=2.4, label="V1.1 旧版（APK 原样复刻）")
    ax.step(frames, lv20, where="post", color="#1f77b4", lw=2.4, ls="--", label="V2.0 修复版")
    ax.set_yticks([0, 1, 2, 3])
    ax.set_yticklabels(["L0 无告警", "L1 TTC<2.4s", "L2 TTC<1.4s", "L3 TTC<0.7s"])
    ax.set_ylim(-0.2, 3.6)
    ax.set_xlim(0, 99)
    ax.set_xlabel("帧序号（10 fps，每帧 0.1 s）")
    ax.set_ylabel("碰撞预警等级（TTC 斜率法，窗口 9 帧/最少 4 帧）")
    ax.set_title("TTC 分级仿真：接近车辆（真实 TTC=4 s）→ 第 %d 帧起切换为远处静止车辆（框高突变 %.3f 倍）" % (SWITCH_F, rec["switchBoxHeightRatio"]), fontsize=11)
    ax.text(2, 2.45, "接近阶段：框高持续增大，TTC 递减\n两版均依次升到 L3（第 %s 帧）" % first3_11, fontsize=9, color="#1a3d63")
    ax.text(43, 1.7, "切换/远离阶段：TTC 回归输出 NaN\nV1.1：ttcStep(NaN) 保持旧等级 → 一直停在 L3（误报不解除）\nV2.0：框高比例 %.3f < 0.55 判为切换目标 → 第 %s 帧立即清零\n（静止/远离连续 12 帧同样会清除）" % (rec["switchBoxHeightRatio"], clear20),
            fontsize=9, color="#7a1f17")
    ax.axvline(SWITCH_F - 0.5, color="gray", ls=":", lw=1)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(loc="center left", fontsize=9)
    fig.tight_layout()
    p = os.path.join(OUT, "02_TTC分级仿真_V11与V20对比.png")
    fig.savefig(p)
    plt.close(fig)
    return p, rec


MODELS = [
    ("helmet_yolo11", "eval_helmet", "头盔 helmet11（3 类）", ["helmet", "head", "person"]),
    ("road_user_yolo11", "eval_road_user", "道路目标 road_user11（5 类）", ["pedestrian", "bicycle", "motorcycle", "vehicle", "animal"]),
    ("road_hazard_yolo11", "eval_road_hazard", "路障/坑洞 road_hazard11（2 类）", ["roadblock", "pothole"]),
]
TRAIN_DIR = os.path.join(ROOT, "04_训练与试训")


def _read_results_csv(run_name):
    p = os.path.join(TRAIN_DIR, "runs", run_name, "results.csv")
    rows = []
    with open(p, "r", encoding="utf-8") as f:
        rdr = csv.DictReader(f)
        for r in rdr:
            rows.append({k.strip(): float(v) for k, v in r.items() if k and k.strip() and v not in (None, "")})
    return rows


def chart_real_curves():
    fig, axes = plt.subplots(3, 2, figsize=(13.5, 11.5))
    for i, (run, _, title, _) in enumerate(MODELS):
        rows = _read_results_csv(run)
        ep = [int(r["epoch"]) for r in rows]
        ax = axes[i][0]
        ax.plot(ep, [r["train/box_loss"] for r in rows], "-", label="train box_loss", color="#1f77b4")
        ax.plot(ep, [r["val/box_loss"] for r in rows], "--", label="val box_loss", color="#1f77b4", alpha=0.6)
        ax.plot(ep, [r["train/cls_loss"] for r in rows], "-", label="train cls_loss", color="#d62728")
        ax.plot(ep, [r["val/cls_loss"] for r in rows], "--", label="val cls_loss", color="#d62728", alpha=0.6)
        ax.plot(ep, [r["train/dfl_loss"] for r in rows], "-", label="train dfl_loss", color="#2ca02c")
        ax.plot(ep, [r["val/dfl_loss"] for r in rows], "--", label="val dfl_loss", color="#2ca02c", alpha=0.6)
        ax.set_xlabel("epoch"); ax.set_ylabel("loss"); ax.set_title(title + " · 损失曲线", fontsize=10.5)
        ax.grid(alpha=0.3); ax.legend(fontsize=7.5, ncol=2)

        ax = axes[i][1]
        ax.plot(ep, [r["metrics/precision(B)"] for r in rows], "o-", label="P", color="#2ca02c", ms=3)
        ax.plot(ep, [r["metrics/recall(B)"] for r in rows], "s-", label="R", color="#ff7f0e", ms=3)
        ax.plot(ep, [r["metrics/mAP50(B)"] for r in rows], "^-", label="mAP50", color="#1f77b4", ms=3)
        ax.plot(ep, [r["metrics/mAP50-95(B)"] for r in rows], "v-", label="mAP50-95", color="#9467bd", ms=3)
        ax.set_ylim(0, 1.02); ax.set_xlabel("epoch"); ax.set_ylabel("指标值")
        ax.set_title(title + " · 验证集总体指标（真实数据）", fontsize=10.5)
        ax.grid(alpha=0.3); ax.legend(fontsize=8)
    fig.suptitle("真实数据 YOLO11n 训练曲线（RTX 4050 Laptop，输入 320，train_yolo11.py 原始 results.csv）", fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.965))
    p = os.path.join(OUT, "03_真实训练曲线.png")
    fig.savefig(p); plt.close(fig)
    return p


def chart_real_per_class():
    labels, p_vals, r_vals, ap50, ap5095 = [], [], [], [], []
    for _, eval_name, _, classes in MODELS:
        f = os.path.join(TRAIN_DIR, eval_name, "per_class_metrics.csv")
        rows = {r["class"]: r for r in csv.DictReader(open(f, "r", encoding="utf-8-sig"))}
        for c in classes:
            rr = rows[c]
            labels.append(c)
            p_vals.append(float(rr["P"])); r_vals.append(float(rr["R"]))
            ap50.append(float(rr["mAP50"])); ap5095.append(float(rr["mAP50-95"]))
    x = list(range(len(labels)))
    fig, ax = plt.subplots(figsize=(13.5, 4.9))
    w = 0.2
    for i, (vals, name, color) in enumerate([(p_vals, "P", "#2ca02c"), (r_vals, "R", "#ff7f0e"),
                                             (ap50, "mAP50", "#1f77b4"), (ap5095, "mAP50-95", "#9467bd")]):
        bars = ax.bar([xi + (i - 1.5) * w for xi in x], vals, w, label=name, color=color)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.012, "%.2f" % v, ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x); ax.set_xticklabels(labels, rotation=20)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("指标值")
    ax.set_title("三个真实模型在各自 test 集上的逐类指标（Ultralytics val 口径；animal/person 测试框极少，仅作参考）", fontsize=11)
    ax.grid(alpha=0.3, axis="y"); ax.legend(fontsize=8.5, ncol=4, loc="upper right")
    fig.tight_layout()
    p = os.path.join(OUT, "04_真实测试集逐类指标.png")
    fig.savefig(p); plt.close(fig)
    return p


def chart_split():
    names = [("helmet", "helmet_split"), ("road_user", "road_user_split"), ("road_hazard", "road_hazard_split")]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    ax = axes[0]
    split_imgs = {}
    split_cls = {}
    for key, d in names:
        rep = json.load(open(os.path.join(TRAIN_DIR, "数据清点", key + "_source", "split_report.json"), encoding="utf-8"))
        split_imgs[key] = rep["imagesPerSplit"]
        split_cls[key] = rep["instancesPerClass"]
    keys = [k for k, _ in names]
    bottom_t = [0] * len(keys); bottom_v = [0] * len(keys); bottom_te = [0] * len(keys)
    for split, color, bottom in [("train", "#1f77b4", None), ("val", "#ff7f0e", None), ("test", "#2ca02c", None)]:
        vals = [split_imgs[k][split] for k in keys]
        b = ax.bar(keys, vals, bottom=[0]*len(keys) if split == "train" else (bottom_t if split == "val" else bottom_v), color=color, label=split)
        for rect, v, bt in zip(b, vals, [0]*len(keys) if split == "train" else (bottom_t if split == "val" else bottom_v)):
            ax.text(rect.get_x() + rect.get_width() / 2, bt + v / 2, str(v), ha="center", va="center", fontsize=8, color="white")
        if split == "train": bottom_t = vals[:]
        elif split == "val": bottom_v = [a + b for a, b in zip(bottom_t, vals)]
    ax.set_title("三套真实数据集划分（按 MD5+dHash 近重簇分组，组泄漏 0）", fontsize=10.5)
    ax.set_ylabel("图片数"); ax.legend(fontsize=8); ax.grid(alpha=0.3, axis="y")

    ax = axes[1]
    cls = [("helmet", "helmet"), ("helmet", "head"), ("helmet", "person"),
           ("road_user", "pedestrian"), ("road_user", "bicycle"), ("road_user", "motorcycle"), ("road_user", "vehicle"), ("road_user", "animal"),
           ("road_hazard", "roadblock"), ("road_hazard", "pothole")]
    labels = [c for _, c in cls]
    train_v = [split_cls[k]["train"].get(c, 0) for k, c in cls]
    test_v = [split_cls[k]["test"].get(c, 0) for k, c in cls]
    x = list(range(len(labels)))
    ax.bar([i - 0.2 for i in x], train_v, 0.4, label="train 实例数", color="#1f77b4")
    ax.bar([i + 0.2 for i in x], test_v, 0.4, label="test 实例数", color="#2ca02c")
    for i, (a, b) in enumerate(zip(train_v, test_v)):
        ax.text(i - 0.2, a + 60, str(a), ha="center", fontsize=7)
        ax.text(i + 0.2, b + 60, str(b), ha="center", fontsize=7)
    ax.set_xticks(x); ax.set_xticklabels(labels, rotation=25)
    ax.set_ylabel("标注框实例数")
    ax.set_title("各类别 train/test 标注框数（animal/person 明显偏少）", fontsize=10.5)
    ax.grid(alpha=0.3, axis="y"); ax.legend(fontsize=8)
    fig.tight_layout()
    p = os.path.join(OUT, "05_真实数据划分与类别分布.png")
    fig.savefig(p); plt.close(fig)
    return p


def main():
    os.makedirs(OUT, exist_ok=True)
    p1 = chart_distance()
    p2, rec = chart_ttc()
    p3 = chart_real_curves()
    p4 = chart_real_per_class()
    p5 = chart_split()
    for p in (p1, p2, p3, p4, p5):
        print("saved", p, os.path.getsize(p))
    print(json.dumps(rec, ensure_ascii=False))


if __name__ == "__main__":
    main()