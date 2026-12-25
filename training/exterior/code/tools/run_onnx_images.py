"""在给定图片上跑 adas9.onnx + helmet3.onnx，并用 v2.0 规则引擎出告警与头盔三态。

用法：
  python tools/run_onnx_images.py --adas <adas9.onnx> --helmet <helmet3.onnx> \
      --images <图片目录> --out <输出目录>

说明：教材试拍参考图可能已烧录教材标注框/文字，结果只用于“界面与接口对照”，
不作为模型精度评估；模型精度需在带真值标签的测试集上计算（见 training/eval_yolo11.py）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
if CODE not in sys.path:
    sys.path.insert(0, CODE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from carout.helmet import decide_helmet  # noqa: E402
from carout.monitor import ADAS_NAMES, HELMET_NAMES, AdasMonitorV11, AdasMonitorV20  # noqa: E402
from onnx_common import Detector, sha256, to_detection  # noqa: E402

FONT_CANDIDATES = [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\arial.ttf",
                   r"C:\Windows\Fonts\simhei.ttf"]


def _font(size: int):
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def annotate(img: Image.Image, adas, helmet, alarms, helmet_decision, title):
    im = img.convert("RGB").copy()
    dr = ImageDraw.Draw(im)
    scale = max(1.0, im.width / 800.0)
    w = max(2, int(2 * scale))
    f_small = _font(int(14 * scale))
    for d in adas:
        x1, y1, x2, y2 = d["box"]
        dr.rectangle([x1, y1, x2, y2], outline=(255, 64, 64), width=w)
        dr.text((x1 + 2, max(0, y1 - int(16 * scale))), "%s %.2f" % (d["label"], d["confidence"]),
                fill=(255, 220, 0), font=f_small)
    for d in helmet:
        x1, y1, x2, y2 = d["box"]
        dr.rectangle([x1, y1, x2, y2], outline=(64, 220, 255), width=w)
        dr.text((x1 + 2, min(im.height - int(16 * scale), y2 + 1)), "%s %.2f" % (d["label"], d["confidence"]),
                fill=(0, 255, 200), font=f_small)
    f_title = _font(int(18 * scale))
    lines = [title, "头盔三态: %s（%s）" % (helmet_decision.state, helmet_decision.reason)]
    lines += ["告警: %s L%d %s" % (a.kinds, a.level, a.text) for a in alarms] or ["告警: 无"]
    y = 4
    for ln in lines:
        bbox = dr.textbbox((0, 0), ln, font=f_title)
        dr.rectangle([0, y, bbox[2] + 10, y + (bbox[3] - bbox[1]) + 8], fill=(0, 0, 0))
        dr.text((5, y + 2), ln, fill=(255, 255, 255), font=f_title)
        y += (bbox[3] - bbox[1]) + 12
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adas", required=True)
    ap.add_argument("--helmet", required=True)
    ap.add_argument("--images", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--conf", type=float, default=0.30)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    adas_detector = Detector(args.adas, ADAS_NAMES)
    helmet_detector = Detector(args.helmet, HELMET_NAMES)
    records = []
    exts = (".jpg", ".jpeg", ".png", ".bmp")
    files = sorted(f for f in os.listdir(args.images) if f.lower().endswith(exts))
    for fn in files:
        path = os.path.join(args.images, fn)
        img = Image.open(path).convert("RGB")
        w, h = img.size
        adas = adas_detector.detect(img, conf_th=args.conf)
        helmet = helmet_detector.detect(img, conf_th=args.conf)
        adas_dets = [to_detection(d) for d in adas]
        helmet_dets = [to_detection(d) for d in helmet]
        m20 = AdasMonitorV20()
        a20 = m20.update(adas_dets, helmet_dets, w, h, True, True, True, False, 0)
        m11 = AdasMonitorV11()
        a11 = m11.update(adas_dets, helmet_dets, w, h, True, True, True, False, 0)
        hd = decide_helmet(helmet_dets, (w, h))
        vis = annotate(img, adas, helmet, a20, hd, "V2.0 模型+规则对照（教材参考图，仅界面对照）")
        out_img = os.path.join(args.out, "vis_" + os.path.splitext(fn)[0] + ".jpg")
        vis.save(out_img, quality=90)
        rec = {
            "image": fn, "size": [w, h],
            "adasDetections": adas, "helmetDetections": helmet,
            "alarmsV20": [a.to_dict() for a in a20],
            "alarmsV11": [a.to_dict() for a in a11],
            "helmetDecision": hd.to_dict(),
            "annotated": out_img,
        }
        records.append(rec)
        print("=" * 70)
        print(fn, (w, h), "adas=%d helmet=%d" % (len(adas), len(helmet)))
        for d in adas:
            print("  [adas]  ", d["label"], d["confidence"], d["box"])
        for d in helmet:
            print("  [helmet]", d["label"], d["confidence"], d["box"])
        print("  V20:", [a.to_dict() for a in a20] or "无告警")
        print("  V11:", [a.to_dict() for a in a11] or "无告警")
        print("  三态:", hd.state, "-", hd.reason)

    summary = {
        "models": {"adas": {"path": os.path.basename(args.adas), "sha256": sha256(args.adas)},
                   "helmet": {"path": os.path.basename(args.helmet), "sha256": sha256(args.helmet)}},
        "params": {"inputSize": 320, "padColor": 114, "confTh": args.conf, "iouTh": 0.45},
        "records": records,
    }
    with open(os.path.join(args.out, "detections_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("\nwritten:", os.path.join(args.out, "detections_summary.json"))


if __name__ == "__main__":
    main()