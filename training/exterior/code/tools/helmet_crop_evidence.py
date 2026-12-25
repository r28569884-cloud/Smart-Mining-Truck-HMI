"""真实头盔测试图像的裁剪（crop）样例：为三态 OUT-05 提供真实像素样例。

背景：工人头盔数据集测试集 750 张几乎全是多人合影（无"单人裸头"整图），
      整图三态规则会把多人/多框判为 UNKNOWN，无法覆盖 SUSPECTED_NO_HELMET。
      本脚本只做**裁剪**（不生成、不改像素内容），从真实测试图的标注框裁出：
        WORN                 ：整图仅 1 个 helmet 框、无 head 框 的真实图（单人头盔照）
        SUSPECTED_NO_HELMET  ：从真实多人图中按 head 标注框裁剪出的单人裸头区域
        UNKNOWN              ：从真实多人图中裁出相邻 2 个 head 框的区域（多人 -> UNKNOWN）
      运行 helmet11.onnx（imgsz=320, conf=0.30）+ carout.helmet.decide_helmet 记录实际输出。
      注意：这是真实图像裁剪样例，不是真机实拍连续三帧，不能替代现场三帧复核。

用法：
  python tools/helmet_crop_evidence.py --work <work> --onnx <helmet11.onnx> --out <evidence>
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
sys.path.insert(0, CODE); sys.path.insert(0, HERE)
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from carout.helmet import HelmetCycle, decide_helmet  # noqa: E402
from carout.types import Detection  # noqa: E402
from onnx_common import Detector  # noqa: E402

NAMES = ["helmet", "head", "person"]
COL = {"helmet": (255, 160, 0), "head": (230, 30, 30), "person": (30, 120, 230)}


def font(sz=15):
    for fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, sz)
            except Exception:
                pass
    return ImageFont.load_default()


def labels_px(lp, W, H):
    out = []
    if os.path.isfile(lp):
        for ln in open(lp, encoding="utf-8"):
            p = ln.split()
            if len(p) >= 5:
                c = int(float(p[0])); cx, cy, bw, bh = map(float, p[1:5])
                out.append((c, (cx - bw / 2) * W, (cy - bh / 2) * H, (cx + bw / 2) * W, (cy + bh / 2) * H))
    return out


def dets_to_vis(draw, dets, title, width=1280):
    f = font(15)
    for d in dets:
        b = d["box"]; c = COL.get(d["label"], (255, 0, 0))
        draw.rectangle(b, outline=c, width=3)
        t = "%s %.2f" % (d["label"], d["confidence"])
        ty = max(0, b[1] - 18)
        draw.rectangle([b[0], ty, b[0] + 9 * len(t), ty + 18], fill=c)
        draw.text((b[0] + 2, ty), t, fill=(255, 255, 255), font=f)
    draw.rectangle([0, 0, min(width, 22 * len(title)), 24], fill=(0, 0, 0))
    draw.text((4, 3), title, fill=(255, 255, 255), font=f)


def run(det, im):
    d = det.detect(im)
    dec = decide_helmet([Detection(x["label"], *x["box"], x["confidence"], x["classId"]) for x in d], img_size=im.size)
    return d, dec


def crop_square(im, cx, cy, side):
    W, H = im.size
    side = int(round(side))
    x1 = int(round(cx - side / 2)); y1 = int(round(cy - side / 2))
    x1 = max(0, min(x1, W - side)); y1 = max(0, min(y1, H - side))
    x2 = min(W, x1 + side); y2 = min(H, y1 + side)
    return im.crop((x1, y1, x2, y2)), (x1, y1, x2, y2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=r"<work>")
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--out", default=r"<evidence>")
    args = ap.parse_args()
    det = Detector(args.onnx, NAMES)
    idir = os.path.join(args.work, "helmet_split", "images", "test")
    ldir = os.path.join(args.work, "helmet_split", "labels", "test")
    outdir = os.path.join(args.out, "helmet_examples"); os.makedirs(outdir, exist_ok=True)
    files = sorted(f for f in os.listdir(idir) if f.lower().endswith(".png"))

    worn_c, susp_c, unk_c = [], [], []
    for fn in files:
        im = Image.open(os.path.join(idir, fn)).convert("RGB"); W, H = im.size
        gt = labels_px(os.path.join(ldir, os.path.splitext(fn)[0] + ".txt"), W, H)
        heads = [g for g in gt if g[0] == 1]; helmets = [g for g in gt if g[0] == 0]
        # WORN: 整图只有 1 个 helmet，无 head
        if len(helmets) == 1 and len(heads) == 0:
            d, dec = run(det, im)
            if dec.state == "WORN":
                worn_c.append((max([x["confidence"] for x in d], default=0), fn, im.copy(), None, d, dec))
        # SUSPECTED: 从含 head 的多人图裁单人头部（取框3.2倍边长）
        for hb in heads[:4]:
            x1, y1, x2, y2 = hb[1:5]
            side = 3.0 * max(x2 - x1, y2 - y1)
            crop, cbox = crop_square(im, (x1 + x2) / 2, (y1 + y2) / 2, side)
            d, dec = run(det, crop)
            if dec.state == "SUSPECTED_NO_HELMET" and [x["label"] for x in d] == ["head"]:
                susp_c.append((max([x["confidence"] for x in d], default=0), fn, crop, cbox, d, dec))
        # UNKNOWN: 裁出相邻 2 个 head
        if len(heads) >= 2:
            h0 = heads[0]
            # 取与 h0 中心最近的其他 head
            h1 = min(heads[1:], key=lambda g: ((g[1] + g[3]) / 2 - (h0[1] + h0[3]) / 2) ** 2 + ((g[2] + g[4]) / 2 - (h0[2] + h0[4]) / 2) ** 2)
            xs = [h0[1], h0[3], h1[1], h1[3]]; ys = [h0[2], h0[4], h1[2], h1[4]]
            cx = (min(xs) + max(xs)) / 2; cy = (min(ys) + max(ys)) / 2
            side = 1.8 * max(max(xs) - min(xs), max(ys) - min(ys)) + 40
            crop, cbox = crop_square(im, cx, cy, side)
            d, dec = run(det, crop)
            if dec.state == "UNKNOWN" and ("多个" in dec.reason or "多人" in dec.reason):
                unk_c.append((max([x["confidence"] for x in d], default=0), fn, crop, cbox, d, dec))

    rows = []
    demo = {}
    for state, arr in [("WORN", worn_c), ("SUSPECTED_NO_HELMET", susp_c), ("UNKNOWN", unk_c)]:
        arr.sort(key=lambda x: -x[0])
        seen_src = set(); chosen = []
        for it in arr:
            if it[1] in seen_src: continue
            seen_src.add(it[1]); chosen.append(it)
            if len(chosen) >= 3: break
        cyc = HelmetCycle("real_crop_" + state, required_frames=3)
        for seq, (conf, fn, crop, cbox, d, dec) in enumerate(chosen, 1):
            vis = crop.copy(); dr = ImageDraw.Draw(vis)
            dets_to_vis(dr, d, "%s #%d -> %s" % (fn, seq, dec.state), crop.width)
            op = os.path.join(outdir, "OUT-05_realcrop_%s_%d_%s.jpg" % (state, seq, os.path.splitext(fn)[0]))
            vis.save(op, quality=92)
            cyc.add(seq, dec)
            rows.append([state, seq, fn, json.dumps(cbox) if cbox else "整图", dec.state, dec.reason,
                         ";".join("%s:%.2f" % (x["label"], x["confidence"]) for x in d),
                         os.path.basename(op)])
        stable = cyc.stable_result()
        demo[state] = {"candidateCount": len(arr), "usedFrames": len(chosen), "stable": stable[0], "message": stable[1]}
    with open(os.path.join(args.out, "helmet_realcrop_three_state.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["expectedState", "sampleSeq", "sourceTestImage", "cropBox", "predState", "reason", "detections", "evidenceFile"]); w.writerows(rows)
    with open(os.path.join(args.out, "helmet_realcrop_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"note": "真实测试图裁剪样例（非合成、非真机连续帧）；整图多人合影为主，SUSPECTED 由单 head 裁剪得到", "demo": demo}, f, ensure_ascii=False, indent=2)
    print(json.dumps({"candidates": {"WORN": len(worn_c), "SUSPECTED_NO_HELMET": len(susp_c), "UNKNOWN": len(unk_c)}, "demo": demo}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()