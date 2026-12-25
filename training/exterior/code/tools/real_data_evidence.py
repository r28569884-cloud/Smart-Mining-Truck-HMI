"""真实测试集证据生成（PC 端离线推理 + 规则复算）。

依赖已训练导出的三个 ONNX（imgsz=320）与真实 split 目录。所有结果写入 --out：
  helmet_three_state_details.csv   全部 750 张头盔测试图：GT 三态、helmet11/helmet3 预测三态与原因
  helmet_confusion.json            预测 vs GT 混淆矩阵、单人单目标子集准确率
  helmet_examples/                 真实测试图三态样例（模型框+三态结论）
  helmet_three_frame_demo.csv      3 张独立真实测试图的三帧聚合（WORN / SUSPECTED_NO_HELMET）
  pure_vehicle_fp.json             708 张纯车辆反例：road_user11 与 adas9 误报统计
  pure_vehicle_example_*.jpg/.json 其中 1 张图 V11 vs V20 规则复算
  road_user_test_eval.json         road_user11 在 1804 张测试图上的逐类召回/误报/两轮车互混统计
  road_hazard_test_eval.json       road_hazard11 在 481 张测试图上的逐类召回/误报统计
  examples/                        各类真实测试图上的模型预测示意（OUT-02/03/04/07/05）

用法：
  python tools/real_data_evidence.py --work <work> \
    --helmet-onnx <helmet11.onnx> --helmet3-onnx <helmet3.onnx> \
    --road-user-onnx <road_user11.onnx> --hazard-onnx <road_hazard11.onnx> \
    --adas9-onnx <adas9.onnx> --out <evidence>
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
sys.path.insert(0, CODE)
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from carout.helmet import HelmetCycle, HelmetConfig, decide_helmet, _covers_head  # noqa: E402
from carout.monitor import ADAS_NAMES, AdasMonitorV11, AdasMonitorV20  # noqa: E402
from carout.types import Detection  # noqa: E402
from onnx_common import Detector  # noqa: E402

HELMET_NAMES = ["helmet", "head", "person"]
USER_NAMES = ["pedestrian", "bicycle", "motorcycle", "vehicle", "animal"]
HAZ_NAMES = ["roadblock", "pothole"]
COLORS = {
    "helmet": (255, 160, 0), "head": (230, 30, 30), "person": (30, 120, 230),
    "pedestrian": (230, 30, 30), "bicycle": (30, 160, 60), "motorcycle": (150, 40, 200),
    "vehicle": (30, 100, 240), "animal": (200, 120, 0), "roadblock": (230, 120, 0), "pothole": (120, 70, 20),
}
CN = {"pedestrian": "行人", "bicycle": "自行车", "motorcycle": "摩托车", "vehicle": "车辆", "animal": "动物",
      "roadblock": "路障(交通锥)", "pothole": "坑洞", "helmet": "安全帽", "head": "裸头", "person": "人员"}


def font(size=16):
    for fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def load_img(path):
    im = Image.open(path).convert("RGB")
    return im, im.size[0], im.size[1]


def read_labels(path, W, H):
    out = []
    if os.path.isfile(path):
        for ln in open(path, encoding="utf-8"):
            p = ln.split()
            if len(p) >= 5:
                c = int(float(p[0])); cx, cy, bw, bh = map(float, p[1:5])
                out.append((c, (cx - bw / 2) * W, (cy - bh / 2) * H, (cx + bw / 2) * W, (cy + bh / 2) * H))
    return out


def to_det(d, cls_map=None):
    lab = d["label"]
    if cls_map and lab in cls_map:
        lab = cls_map[lab]
    b = d["box"]
    return Detection(lab, b[0], b[1], b[2], b[3], d["confidence"], d["classId"])


def draw(im, dets, title=None, gt=None):
    im = im.copy()
    dr = ImageDraw.Draw(im)
    f = font(15)
    if gt:
        for c, x1, y1, x2, y2 in gt:
            dr.rectangle([x1, y1, x2, y2], outline=(0, 200, 255), width=2)
    for d in dets:
        b = d["box"]; col = COLORS.get(d["label"], (255, 0, 0))
        dr.rectangle(b, outline=col, width=3)
        txt = "%s %.2f" % (d["label"], d["confidence"])
        ty = max(0, b[1] - 18)
        dr.rectangle([b[0], ty, b[0] + 9 * len(txt), ty + 18], fill=col)
        dr.text((b[0] + 2, ty), txt, fill=(255, 255, 255), font=f)
    if title:
        dr.rectangle([0, 0, min(im.width, 22 * len(title)), 24], fill=(0, 0, 0))
        dr.text((4, 3), title, fill=(255, 255, 255), font=f)
    return im


def iou_xyxy(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


# ------------------------------------------------------------------ helmet
def helmet_gt_state(gt, W, H):
    """由数据标注推导三态真值（只作对照，不等同人工现场判定）。"""
    heads = [g for g in gt if g[0] == 1]
    helmets = [g for g in gt if g[0] == 0]
    persons = [g for g in gt if g[0] == 2]
    # 贴边截断
    for c, x1, y1, x2, y2 in gt:
        if x1 <= 2 or y1 <= 2 or x2 >= W - 2 or y2 >= H - 2:
            return "UNKNOWN", "标注框贴边(截断)"
    if len(persons) >= 2:
        return "UNKNOWN", "多人"
    if len(heads) + len(helmets) >= 2:
        return "UNKNOWN", "多个头部/头盔框"
    if len(helmets) == 1 and len(heads) == 0:
        return "WORN", "1 个 helmet 标注"
    if len(heads) == 1 and len(helmets) == 0:
        return "SUSPECTED_NO_HELMET", "1 个 head 裸头标注"
    if len(heads) == 1 and len(helmets) == 1:
        hd = Detection("head", *heads[0][1:]); hm = Detection("helmet", *helmets[0][1:])
        if _covers_head(hm, hd, HelmetConfig()):
            return "WORN", "helmet 覆盖 head"
        return "SUSPECTED_NO_HELMET", "head 未被 helmet 覆盖"
    return "UNKNOWN", "无头部/头盔标注"


def run_helmet(args, out):
    os.makedirs(os.path.join(out, "helmet_examples"), exist_ok=True)
    det11 = Detector(args.helmet_onnx, HELMET_NAMES)
    det3 = Detector(args.helmet3_onnx, HELMET_NAMES)
    idir = os.path.join(args.work, "helmet_split", "images", "test")
    ldir = os.path.join(args.work, "helmet_split", "labels", "test")
    files = sorted(f for f in os.listdir(idir) if f.lower().endswith((".jpg", ".png")))
    rows = []
    cm11 = Counter(); cm3 = Counter()
    clean_n = 0; ok11 = 0; ok3 = 0
    per_state_examples = defaultdict(list)
    for fn in files:
        ip = os.path.join(idir, fn); stem = os.path.splitext(fn)[0]
        im, W, H = load_img(ip)
        gt = read_labels(os.path.join(ldir, stem + ".txt"), W, H)
        gt_state, gt_reason = helmet_gt_state(gt, W, H)
        d11 = det11.detect(im); d3 = det3.detect(im)
        dec11 = decide_helmet([to_det(d) for d in d11], img_size=(W, H))
        dec3 = decide_helmet([to_det(d) for d in d3], img_size=(W, H))
        rows.append([fn, gt_state, gt_reason, dec11.state, dec11.reason, d11[0]["confidence"] if d11 else "",
                     dec3.state, dec3.reason, ",".join("%s:%.2f" % (d["label"], d["confidence"]) for d in d11)])
        cm11[(gt_state, dec11.state)] += 1; cm3[(gt_state, dec3.state)] += 1
        clean = (len([g for g in gt if g[0] == 2]) <= 1 and
                 len([g for g in gt if g[0] in (0, 1)]) == 1 and
                 all(not (g[1] <= 2 or g[2] <= 2 or g[3] >= W - 2 or g[4] >= H - 2) for g in gt))
        if clean:
            clean_n += 1
            if dec11.state == gt_state: ok11 += 1
            if dec3.state == gt_state: ok3 += 1
        # 收集样例候选：按 (gt_state, pred_state, reason) 记录置信度/框
        conf = max([d["confidence"] for d in d11], default=0)
        per_state_examples[(gt_state, dec11.state, dec11.reason)].append((conf, fn, d11, gt, W, H))
    with open(os.path.join(out, "helmet_three_state_details.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["image", "gtState", "gtReason", "helmet11State", "helmet11Reason", "topConf",
                    "helmet3State", "helmet3Reason", "helmet11Detections"])
        w.writerows(rows)

    def pick(key_pred, key_gt, require_reason_sub=None, sort_key=None):
        best = None
        for (g, p, r), arr in per_state_examples.items():
            if g != key_gt or p != key_pred: continue
            if require_reason_sub and require_reason_sub not in r: continue
            for item in arr:
                if sort_key is None or (best is None or sort_key(item) > sort_key(best)): best = item
        return best

    summary = {"testImages": len(files), "models": {"helmet11": os.path.basename(args.helmet_onnx), "helmet3": os.path.basename(args.helmet3_onnx)},
               "gtStateCounts": dict(Counter(r[1] for r in rows)),
               "predStateCounts_helmet11": dict(Counter(r[3] for r in rows)),
               "predStateCounts_helmet3": dict(Counter(r[6] for r in rows)),
               "cleanSingleTargetSubset": {"n": clean_n, "helmet11_accuracy": round(ok11 / clean_n, 4) if clean_n else None,
                                           "helmet3_accuracy": round(ok3 / clean_n, 4) if clean_n else None,
                                           "note": "单人(≤1 person)+单个头部/头盔框+不贴边；GT 由标注推导"},
               "confusion_helmet11": {"%s->%s" % k: v for k, v in cm11.items()},
               "confusion_helmet3": {"%s->%s" % k: v for k, v in cm3.items()}}
    # 选 3 个真实样例：WORN / SUSPECTED_NO_HELMET / UNKNOWN
    ex_meta = []
    picks = [("WORN", "WORN", None), ("SUSPECTED_NO_HELMET", "SUSPECTED_NO_HELMET", None),
             ("UNKNOWN", "UNKNOWN", None)]
    for i, (gs, ps, rs) in enumerate(picks, 1):
        # 对 UNKNOWN 优先“多人”或“贴边”
        cand = None
        for sub in (["多人", "贴边", "多个"], [None]):
            for s in sub:
                cand = pick(ps, gs, s, sort_key=lambda x: x[0])
                if cand: break
            if cand: break
        if not cand:
            continue
        conf, fn, d11, gt, W, H = cand
        ip = os.path.join(idir, fn); im, _, _ = load_img(ip)
        dec = decide_helmet([to_det(d) for d in d11], img_size=(W, H))
        vis = draw(im, d11, "%s → %s" % (fn, dec.state))
        op = os.path.join(out, "helmet_examples", "OUT-05_%s_%s.jpg" % (dec.state, os.path.splitext(fn)[0]))
        vis.save(op, quality=92)
        ex_meta.append({"file": os.path.basename(op), "image": fn, "gtState": gs, "predState": dec.state,
                        "reason": dec.reason, "dets": d11, "size": [W, H]})
    # 3 帧独立真实图聚合演示（同一状态取 3 张不同真实测试图）
    demo_rows = []
    for state in ("WORN", "SUSPECTED_NO_HELMET"):
        cyc = HelmetCycle("demo_" + state, required_frames=3)
        arr = []
        for (g, p, r), items in per_state_examples.items():
            if g == state and p == state:
                arr.extend(items)
        arr.sort(key=lambda x: -x[0])
        # 去重选 3 张不同图
        chosen = arr[:3]
        for seq, (conf, fn, d11, gt, W, H) in enumerate(chosen, 1):
            dec = decide_helmet([to_det(d) for d in d11], img_size=(W, H))
            cyc.add(seq, dec)
            demo_rows.append(["demo_" + state, seq, fn, state, dec.state, dec.reason, round(conf, 3)])
        st, msg = cyc.stable_result()
        demo_rows.append(["demo_" + state, "stable", "", state, st, msg, ""])
    with open(os.path.join(out, "helmet_three_frame_demo.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["cycle", "sampleSeq", "image", "expected", "state", "reason", "topConf"]); w.writerows(demo_rows)
    summary["examples"] = ex_meta
    with open(os.path.join(out, "helmet_confusion.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("[helmet]", json.dumps({k: v for k, v in summary.items() if k != "examples"}, ensure_ascii=False), flush=True)
    return summary


# ------------------------------------------------------------------ pure vehicle
def run_counterexample(args, out):
    ce_dir = os.path.join(args.work, "vehicle_counterexample")
    idir = os.path.join(ce_dir, "images")
    files = sorted(os.listdir(idir))
    det_user = Detector(args.road_user_onnx, USER_NAMES)
    det_adas = Detector(args.adas9_onnx, ADAS_NAMES)
    user_fp = Counter(); user_img_any = 0; user_img_ped = 0
    adas_fp = Counter(); adas_img_any = 0; adas_img_ped = 0
    ex = None
    for fn in files:
        ip = os.path.join(idir, fn)
        im, W, H = load_img(ip)
        du = det_user.detect(im)
        nonveh = [d for d in du if d["label"] != "vehicle"]
        for d in nonveh: user_fp[d["label"]] += 1
        if nonveh: user_img_any += 1
        if any(d["label"] == "pedestrian" for d in nonveh): user_img_ped += 1
        da = det_adas.detect(im)
        adas_nonveh = [d for d in da if d["label"] not in ("vehicle",)]
        for d in adas_nonveh: adas_fp[d["label"]] += 1
        if adas_nonveh: adas_img_any += 1
        if any(d["label"] == "pedestrian" for d in adas_nonveh): adas_img_ped += 1
        # 找一个 adas9 只检出 vehicle 且框足够大（V11 会误报行人测距）的图
        if ex is None and da and all(d["label"] == "vehicle" for d in da):
            v = max(da, key=lambda d: d["box"][3] - d["box"][1])
            x1, y1, x2, y2 = v["box"]
            if (y2 - y1) >= 0.04 * W:
                ex = (fn, im, W, H, da, du)
    summary = {"images": len(files), "source": "汽车数据集 valid 纯车辆（无 motorbike），与训练集哈希/近重聚类隔离",
               "road_user11": {"imagesWithAnyNonVehicle": user_img_any, "imagesWithPedestrian": user_img_ped,
                               "nonVehicleDetectionsByClass": dict(user_fp)},
               "adas9": {"imagesWithAnyNonVehicle": adas_img_any, "imagesWithPedestrian": adas_img_ped,
                         "nonVehicleDetectionsByClass": dict(adas_fp)}}
    if ex:
        fn, im, W, H, da, du = ex
        fname = os.path.splitext(fn)[0]
        v11 = AdasMonitorV11(); v20 = AdasMonitorV20()
        dets = [to_det(d) for d in da]
        a11 = v11.update(dets, None, W, H, False, True, False, False, 0)
        a20 = v20.update(dets, None, W, H, False, True, False, False, 0)
        summary["v11_v20_example"] = {"image": fn, "adas9Detections": da,
                                      "V11_alarms": [a.to_dict() for a in a11],
                                      "V20_alarms": [a.to_dict() for a in a20]}
        op = os.path.join(out, "OUT-03_纯车辆真实反例_V11误报与V20修复.jpg")
        draw(im, du or da, "纯车辆反例：%s" % fn).save(op, quality=92)
    with open(os.path.join(out, "pure_vehicle_fp.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("[counterexample]", json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


# ------------------------------------------------------------------ road user
def run_road_eval(args, out, split="road_user", names=None, onnx_path=None, out_json="road_user_test_eval.json",
                  examples_prefix="OUT-02", n_examples=2):
    names = names or USER_NAMES
    onnx_path = onnx_path or args.road_user_onnx
    os.makedirs(os.path.join(out, "examples"), exist_ok=True)
    det = Detector(onnx_path, names)
    idir = os.path.join(args.work, split + "_split", "images", "test")
    ldir = os.path.join(args.work, split + "_split", "labels", "test")
    files = sorted(f for f in os.listdir(idir) if f.lower().endswith((".jpg", ".jpeg", ".png")))
    stats = {n: {"gtBoxes": 0, "matched": 0, "fp": 0} for n in names}
    cross = Counter()
    example_candidates = defaultdict(list)
    for fn in files:
        ip = os.path.join(idir, fn); stem = os.path.splitext(fn)[0]
        im, W, H = load_img(ip)
        gt = read_labels(os.path.join(ldir, stem + ".txt"), W, H)
        preds = det.detect(im)
        # 贪心匹配：同类别 IoU>=0.5
        used_gt = [False] * len(gt)
        for d in preds:
            b = d["box"]; bi = names.index(d["label"]) if d["label"] in names else -1
            best_j, best_iou = -1, 0.0
            for j, g in enumerate(gt):
                if used_gt[j] or g[0] != bi: continue
                v = iou_xyxy(b, g[1:5])
                if v > best_iou: best_iou, best_j = v, j
            if best_j >= 0 and best_iou >= 0.5:
                used_gt[best_j] = True
                stats[d["label"]]["matched"] += 1
            else:
                # 误报（或跨类错判）：记录与不同类 GT 的重叠
                best_c_gt = None; best_c_iou = 0.0
                for j, g in enumerate(gt):
                    if g[0] == bi: continue
                    v = iou_xyxy(b, g[1:5])
                    if v > best_c_iou: best_c_iou, best_c_gt = v, g[0]
                if best_c_gt is not None and best_c_iou >= 0.5:
                    cross["%s→%s" % (names[best_c_gt], d["label"])] += 1
                stats[d["label"]]["fp"] += 1
        for j, g in enumerate(gt):
            if not used_gt[j]:
                stats[names[g[0]]]["gtBoxes"] += 1
            else:
                stats[names[g[0]]]["gtBoxes"] += 1
        # 收集各类正确检测示例
        for d in preds:
            bi = names.index(d["label"]) if d["label"] in names else -1
            for g in gt:
                if g[0] == bi and iou_xyxy(d["box"], g[1:5]) >= 0.6:
                    example_candidates[d["label"]].append((d["confidence"], fn, d, gt, W, H))
                    break
    res = {"split": split, "onnx": os.path.basename(onnx_path), "images": len(files), "names": names,
           "conf_th": 0.30, "matchIoU": 0.5, "perClass": {}, "crossClassConfusion": dict(cross)}
    for n in names:
        s = stats[n]
        res["perClass"][n] = {"gtBoxes": s["gtBoxes"], "matched": s["matched"], "recallAtConf030": round(s["matched"] / s["gtBoxes"], 4) if s["gtBoxes"] else None,
                              "fp": s["fp"]}
    # 示例图
    saved = []
    for cls in (["motorcycle", "bicycle", "pedestrian", "animal"] if split == "road_user" else ["roadblock", "pothole"]):
        arr = sorted(example_candidates.get(cls, []), key=lambda x: -x[0])[:n_examples]
        for k, (conf, fn, d, gt, W, H) in enumerate(arr, 1):
            ip = os.path.join(idir, fn); im, _, _ = load_img(ip)
            d_all = det.detect(im)
            vis = draw(im, d_all, "%s %s %.2f" % (examples_prefix, cls, conf))
            op = os.path.join(out, "examples", "%s_%s_%d_%s.jpg" % (examples_prefix, cls, k, os.path.splitext(fn)[0]))
            vis.save(op, quality=92)
            saved.append({"file": os.path.relpath(op, out), "class": cls, "sourceImage": fn, "conf": conf})
    res["examples"] = saved
    with open(os.path.join(out, out_json), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print("[%s]" % split, json.dumps(res, ensure_ascii=False), flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=r"<work>")
    ap.add_argument("--out", default=r"<evidence>")
    ap.add_argument("--helmet-onnx", required=True)
    ap.add_argument("--helmet3-onnx", required=True)
    ap.add_argument("--road-user-onnx", required=True)
    ap.add_argument("--hazard-onnx", required=True)
    ap.add_argument("--adas9-onnx", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    run_helmet(args, args.out)
    run_counterexample(args, args.out)
    run_road_eval(args, args.out, split="road_user", names=USER_NAMES, onnx_path=args.road_user_onnx,
                  out_json="road_user_test_eval.json", examples_prefix="OUT-02")
    run_road_eval(args, args.out, split="road_hazard", names=HAZ_NAMES, onnx_path=args.hazard_onnx,
                  out_json="road_hazard_test_eval.json", examples_prefix="OUT-07")
    print("EVIDENCE DONE", flush=True)


if __name__ == "__main__":
    main()