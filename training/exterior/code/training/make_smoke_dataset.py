"""生成“合成小样本”数据集，仅用于验证 YOLO11 训练/验证/导出/推理链路。

⚠ 全部为程序绘制的几何图形（矩形身体 + 圆形头部 + 半圆安全帽），不是真实矿区图像，
   不能作为模型精度、泛化能力或验收证据；真实训练必须使用老师群文件四包数据。

用法：python training/make_smoke_dataset.py --out <输出目录> [--train 32 --val 8 --seed 42]
输出 YOLO 布局：images/{train,val}、labels/{train,val}、data.yaml
类别：0 helmet（戴帽时标帽框，不标头框，模拟互斥标注）、1 head（裸头）、2 person（人体框）
"""
from __future__ import annotations

import argparse
import os
import random

from PIL import Image, ImageDraw

W = H = 320


def draw_sample(rng: random.Random, path_img: str, path_lbl: str):
    bg = (rng.randint(140, 190), rng.randint(150, 200), rng.randint(150, 200))
    img = Image.new("RGB", (W, H), bg)
    dr = ImageDraw.Draw(img)
    # 地面
    dr.rectangle([0, int(H * 0.72), W, H], fill=(110, 105, 95))
    lines = []
    n = rng.randint(1, 2)
    for _ in range(n):
        pw = rng.randint(46, 70); ph = rng.randint(80, 110)
        px = rng.randint(10, W - pw - 10); py = rng.randint(int(H * 0.35), int(H * 0.72))
        # 身体
        body_col = rng.choice([(40, 90, 190), (190, 70, 50), (60, 150, 90), (120, 80, 160)])
        dr.rounded_rectangle([px, py, px + pw, py + ph], radius=6, fill=body_col)
        # 头
        hr = rng.randint(11, 15)
        hcx = px + pw // 2; hcy = py - hr + 2
        skin = rng.choice([(230, 190, 150), (210, 160, 120), (245, 205, 170)])
        dr.ellipse([hcx - hr, hcy - hr, hcx + hr, hcy + hr], fill=skin)
        person_box = [px - 4, hcy - hr - 2, px + pw + 4, py + ph + 2]
        lines.append("2 %.6f %.6f %.6f %.6f" % ((person_box[0] + person_box[2]) / 2 / W, (person_box[1] + person_box[3]) / 2 / H,
                                                (person_box[2] - person_box[0]) / W, (person_box[3] - person_box[1]) / H))
        if rng.random() < 0.5:
            # 安全帽：黄色半圆 + 帽檐
            hw = hr + 4
            dr.pieslice([hcx - hw, hcy - hr - 6, hcx + hw, hcy + hr + 2], 180, 360, fill=(255, 210, 40), outline=(180, 140, 0))
            dr.rectangle([hcx - hw - 3, hcy - 2, hcx + hw + 3, hcy + 2], fill=(255, 190, 30))
            hb = [hcx - hw - 2, hcy - hr - 7, hcx + hw + 2, hcy + 3]
            lines.append("0 %.6f %.6f %.6f %.6f" % ((hb[0] + hb[2]) / 2 / W, (hb[1] + hb[3]) / 2 / H,
                                                  (hb[2] - hb[0]) / W, (hb[3] - hb[1]) / H))
        else:
            hb = [hcx - hr - 2, hcy - hr - 2, hcx + hr + 2, hcy + hr + 2]
            lines.append("1 %.6f %.6f %.6f %.6f" % ((hb[0] + hb[2]) / 2 / W, (hb[1] + hb[3]) / 2 / H,
                                                  (hb[2] - hb[0]) / W, (hb[3] - hb[1]) / H))
    img.save(path_img, quality=92)
    with open(path_lbl, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--train", type=int, default=32)
    ap.add_argument("--val", type=int, default=8)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    for split, cnt in (("train", args.train), ("val", args.val)):
        os.makedirs(os.path.join(args.out, "images", split), exist_ok=True)
        os.makedirs(os.path.join(args.out, "labels", split), exist_ok=True)
        for i in range(cnt):
            stem = "syn_%s_%03d" % (split, i)
            draw_sample(rng, os.path.join(args.out, "images", split, stem + ".jpg"),
                        os.path.join(args.out, "labels", split, stem + ".txt"))
    with open(os.path.join(args.out, "data.yaml"), "w", encoding="utf-8") as f:
        f.write("# ⚠ 合成链路自检数据（几何图形），仅验证训练/验证/导出/推理链路，不可作为精度或验收证据\n")
        f.write("path: %s\n" % os.path.abspath(args.out).replace("\\", "/"))
        f.write("train: images/train\nval: images/val\ntest: images/val\n\nnames:\n  0: helmet\n  1: head\n  2: person\n")
    print("smoke dataset written:", args.out, "train=%d val=%d" % (args.train, args.val))


if __name__ == "__main__":
    main()