"""ONNX 导出与 PyTorch 权重推理一致性抽检（每模型随机 80 张 test 图）。

用法：
  python training/check_onnx_vs_pt.py --pt runs/helmet_yolo11/weights/best.pt --onnx exports/helmet11.onnx \
      --images work/helmet_split/images/test --names helmet,head,person --out reports/onnx_pt_helmet.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from ultralytics import YOLO  # noqa: E402
from onnx_common import Detector  # noqa: E402


def iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pt", required=True)
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--images", required=True)
    ap.add_argument("--names", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=80)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--conf", type=float, default=0.30)
    ap.add_argument("--imgsz", type=int, default=320)
    args = ap.parse_args()

    names = args.names.split(",")
    det_onnx = Detector(args.onnx, names)
    model = YOLO(args.pt)
    files = sorted(f for f in os.listdir(args.images) if f.lower().endswith((".jpg", ".jpeg", ".png")))
    random.Random(args.seed).shuffle(files)
    files = files[:args.n]
    tot_pt = tot_onnx = matched_pt = matched_onnx = 0
    agree_imgs = 0
    for fn in files:
        ip = os.path.join(args.images, fn)
        im = Image.open(ip).convert("RGB")
        r = model.predict(ip, imgsz=args.imgsz, conf=args.conf, iou=0.45, device=0, verbose=False)[0]
        pt = []
        if r.boxes is not None and len(r.boxes):
            xy = r.boxes.xyxy.cpu().numpy(); cl = r.boxes.cls.cpu().numpy().astype(int); cf = r.boxes.conf.cpu().numpy()
            for k in range(len(xy)):
                pt.append((int(cl[k]), [float(v) for v in xy[k]], float(cf[k])))
        ox = [(names.index(d["label"]), d["box"], d["confidence"]) for d in det_onnx.detect(im, conf_th=args.conf)]
        tot_pt += len(pt); tot_onnx += len(ox)
        used = [False] * len(ox)
        for c, b, cf in pt:
            hit = False
            for j, (c2, b2, cf2) in enumerate(ox):
                if c == c2 and not used[j] and iou(b, b2) >= 0.5:
                    used[j] = True; hit = True; break
            if hit: matched_pt += 1
        used2 = [False] * len(pt)
        for c2, b2, cf2 in ox:
            for j, (c, b, cf) in enumerate(pt):
                if c == c2 and not used2[j] and iou(b, b2) >= 0.5:
                    used2[j] = True; matched_onnx += 1; break
        if len(pt) == len(ox) and matched_pt >= 0 and abs(len(pt) - len(ox)) <= 1 and matched_pt == matched_onnx:
            agree_imgs += 1
    res = {"pt": os.path.abspath(args.pt), "onnx": os.path.abspath(args.onnx), "imagesChecked": len(files),
           "conf": args.conf, "matchIoU": 0.5,
           "ptBoxes": tot_pt, "onnxBoxes": tot_onnx,
           "ptBoxesMatchedByOnnx": matched_pt, "onnxBoxesMatchedByPt": matched_onnx,
           "ptMatchRate": round(matched_pt / tot_pt, 4) if tot_pt else None,
           "onnxMatchRate": round(matched_onnx / tot_onnx, 4) if tot_onnx else None}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    json.dump(res, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()