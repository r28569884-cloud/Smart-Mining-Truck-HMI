"""YOLO11 评估脚本：输出逐类 P/R/mAP + 漏检(FN)/误检(FP) 清单。

用法：
  python training/eval_yolo11.py --weights runs/helmet_yolo11/weights/best.pt --data <data.yaml> \
      --split test --imgsz 320 --out <输出目录> [--device 0] [--conf 0.25]

说明：
  * 第一部分用 Ultralytics val 得到官方口径的 P/R/mAP50/mAP50-95（逐类）；
  * 第二部分用 conf=0.25、同类别 IoU>=0.5 做贪心匹配，列出漏检/误检样本坐标，便于补数据；
  * 漏检/误检清单只针对带真值标签的 YOLO 格式测试集，教材参考图不能代替。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter

import yaml


def iou_xyxy(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--split", default="test")
    ap.add_argument("--imgsz", type=int, default=320)
    ap.add_argument("--device", default="0")
    ap.add_argument("--out", required=True)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--iou", type=float, default=0.45)
    ap.add_argument("--match-iou", type=float, default=0.5)
    ap.add_argument("--max-images", type=int, default=0, help="0 表示全部")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    from PIL import Image
    import numpy as np
    from ultralytics import YOLO

    with open(args.data, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    names = data.get("names")
    if isinstance(names, dict):
        names = [names[i] for i in sorted(names, key=lambda k: int(k))]
    names = list(names)
    root = data.get("path") or os.path.dirname(os.path.abspath(args.data))
    split_dir = data.get(args.split)
    images_dir = split_dir if os.path.isabs(split_dir) else os.path.join(root, split_dir)
    label_dir = images_dir.replace("images", "labels")

    model = YOLO(args.weights)
    val = model.val(data=args.data, split=args.split, imgsz=args.imgsz, batch=1, device=args.device,
                    project=args.out, name="val", exist_ok=True, verbose=False, plots=True)
    box = val.box
    per_class = []
    # Ultralytics 8.4 的 box.maps / box.ap50 是 numpy 数组，不能用 `or []` 判空
    raw_maps = getattr(box, "maps", None)
    maps = [float(v) for v in raw_maps] if raw_maps is not None else []
    raw_ap50 = getattr(box, "ap50", None)
    ap50s = [float(v) for v in raw_ap50] if raw_ap50 is not None else []
    for i, n in enumerate(names):
        per_class.append({"class": n, "P": float(box.p[i]), "R": float(box.r[i]),
                          "mAP50": ap50s[i] if i < len(ap50s) else None,
                          "mAP50-95": maps[i] if i < len(maps) else None})
    with open(os.path.join(args.out, "per_class_metrics.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["class", "P", "R", "mAP50", "mAP50-95"])
        w.writeheader(); w.writerows(per_class)

    summary = {
        "weights": os.path.abspath(args.weights), "data": os.path.abspath(args.data), "split": args.split,
        "imgsz": args.imgsz, "conf_match": args.conf, "match_iou": args.match_iou,
        "overall": {"P": float(box.mp), "R": float(box.mr), "mAP50": float(box.map50), "mAP50-95": float(box.map)},
        "perClass": per_class,
    }

    # ---- 漏检 / 误检样本 ----
    rows = []
    fp_counter, fn_counter = Counter(), Counter()
    images = sorted(fn for fn in os.listdir(images_dir) if fn.lower().endswith((".jpg", ".jpeg", ".png", ".bmp")))
    if args.max_images > 0:
        images = images[:args.max_images]
    for fn in images:
        ip = os.path.join(images_dir, fn)
        stem = os.path.splitext(fn)[0]
        lp = os.path.join(label_dir, stem + ".txt")
        with Image.open(ip) as im:
            W, H = im.size
        gts = []
        if os.path.isfile(lp):
            with open(lp, "r", encoding="utf-8") as f:
                for ln in f:
                    p = ln.split()
                    if len(p) >= 5:
                        c = int(p[0]); cx, cy, bw, bh = map(float, p[1:5])
                        gts.append([c, (cx - bw / 2) * W, (cy - bh / 2) * H, (cx + bw / 2) * W, (cy + bh / 2) * H, None])
        r = model.predict(ip, imgsz=args.imgsz, conf=args.conf, iou=args.iou, device=args.device, verbose=False)[0]
        preds = []
        b = r.boxes
        if b is not None and len(b) > 0:
            xyxy = b.xyxy.cpu().numpy(); cls = b.cls.cpu().numpy().astype(int); cf = b.conf.cpu().numpy()
            for k in range(len(xyxy)):
                preds.append([int(cls[k]), float(xyxy[k][0]), float(xyxy[k][1]), float(xyxy[k][2]), float(xyxy[k][3]), float(cf[k])])
        preds.sort(key=lambda x: -x[5])
        matched_gt = [False] * len(gts)
        for pr in preds:
            best_j, best_iou = -1, 0.0
            for j, gt in enumerate(gts):
                if gt[0] != pr[0] or matched_gt[j]:
                    continue
                v = iou_xyxy(pr[1:5], gt[1:5])
                if v > best_iou:
                    best_iou, best_j = v, j
            if best_j >= 0 and best_iou >= args.match_iou:
                matched_gt[best_j] = True
            else:
                cname = names[pr[0]] if 0 <= pr[0] < len(names) else str(pr[0])
                fp_counter[cname] += 1
                rows.append(["FP", fn, cname, round(pr[5], 4)] + [round(v, 1) for v in pr[1:5]])
        for j, gt in enumerate(gts):
            if not matched_gt[j]:
                cname = names[gt[0]] if 0 <= gt[0] < len(names) else str(gt[0])
                fn_counter[cname] += 1
                rows.append(["FN", fn, cname, ""] + [round(v, 1) for v in gt[1:5]])
    with open(os.path.join(args.out, "misdetections.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["type", "image", "class", "conf", "x1", "y1", "x2", "y2"])
        w.writerows(rows)
    summary["misdetections"] = {"conf": args.conf, "matchIoU": args.match_iou,
                                "FP": dict(fp_counter), "FN": dict(fn_counter), "rows": len(rows)}
    with open(os.path.join(args.out, "eval_report.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps({"overall": summary["overall"], "misdetections": summary["misdetections"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()