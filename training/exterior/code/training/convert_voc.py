"""VOC XML → YOLO txt 转换。

用法：
  python training/convert_voc.py --src <VOC根目录> --out <输出目录> --schema mine_road [--copy-images]

处理要点：
  * 递归查找 *.xml；图片按同名在 xml 所在目录、../JPEGImages、../../JPEGImages、父目录查找；
  * VOC 坐标 1 基：先裁剪到 [1,W]/[1,H] 再转 0 基归一化，越界框会裁剪并计入 clampCount；
  * 未知标签写入报告 unmapped 并跳过；宽或高 < 1px 的框跳过；
  * 输出 out/images/all 与 out/labels/all 供 split_dataset.py 使用。
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 直接按路径运行脚本时也能 import common
import shutil
import xml.etree.ElementTree as ET
from collections import Counter

from common import find_image, load_schema, write_json


def parse_xml(path):
    tree = ET.parse(path)
    root = tree.getroot()
    size = root.find("size")
    w = int(float(size.findtext("width"))) if size is not None and size.find("width") is not None else None
    h = int(float(size.findtext("height"))) if size is not None and size.find("height") is not None else None
    objs = []
    for obj in root.findall("object"):
        name = (obj.findtext("name") or "").strip()
        bbox = obj.find("bndbox")
        if bbox is None:
            continue
        try:
            xmin = float(bbox.findtext("xmin")); ymin = float(bbox.findtext("ymin"))
            xmax = float(bbox.findtext("xmax")); ymax = float(bbox.findtext("ymax"))
        except (TypeError, ValueError):
            continue
        objs.append((name, xmin, ymin, xmax, ymax))
    return w, h, objs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--schema", required=True)
    ap.add_argument("--label-map", default=None)
    ap.add_argument("--copy-images", action="store_true")
    args = ap.parse_args()

    from common import DEFAULT_LABEL_MAP
    names, lookup = load_schema(args.schema, args.label_map or DEFAULT_LABEL_MAP)
    out_img = os.path.join(args.out, "images", "all")
    out_lbl = os.path.join(args.out, "labels", "all")
    os.makedirs(out_img, exist_ok=True)
    os.makedirs(out_lbl, exist_ok=True)

    xmls = []
    for dp, _, fns in os.walk(args.src):
        for fn in fns:
            if fn.lower().endswith(".xml"):
                xmls.append(os.path.join(dp, fn))
    xmls.sort()

    rep = {"src": os.path.abspath(args.src), "schema": args.schema, "classNames": names,
           "xmlTotal": len(xmls), "converted": 0, "missingImage": [], "emptyLabel": [],
           "unmapped": Counter(), "clamped": 0, "skippedBoxes": 0, "boxesPerClass": Counter(),
           "nameCollisions": []}
    used = set()
    for xp in xmls:
        stem = os.path.splitext(os.path.basename(xp))[0]
        d = os.path.dirname(xp)
        cand_dirs = [d, os.path.join(d, "..", "JPEGImages"), os.path.join(d, "..", "..", "JPEGImages"), os.path.dirname(d), os.path.join(d, "..")]
        img = find_image(stem, cand_dirs)
        try:
            w, h, objs = parse_xml(xp)
        except Exception as e:
            rep.setdefault("parseErrors", []).append([xp, str(e)])
            continue
        if img is None:
            rep["missingImage"].append(xp)
            continue
        if not w or not h:
            try:
                from PIL import Image
                with Image.open(img) as im:
                    w, h = im.size
            except Exception:
                rep.setdefault("noSize", []).append(xp)
                continue
        lines = []
        for name, xmin, ymin, xmax, ymax in objs:
            cls = lookup.get(name.lower())
            if cls is None:
                rep["unmapped"][name] += 1
                continue
            x1 = min(max(xmin, 1.0), float(w))
            y1 = min(max(ymin, 1.0), float(h))
            x2 = min(max(xmax, 1.0), float(w))
            y2 = min(max(ymax, 1.0), float(h))
            if (x1, y1, x2, y2) != (xmin, ymin, xmax, ymax):
                rep["clamped"] += 1
            # VOC 1基闭区间 → 0基：x1-1 .. x2
            x1 -= 1.0
            y1 -= 1.0
            bw, bh = x2 - x1, y2 - y1
            if bw < 1.0 or bh < 1.0:
                rep["skippedBoxes"] += 1
                continue
            cx = (x1 + x2) / 2.0 / w
            cy = (y1 + y2) / 2.0 / h
            lines.append("%d %.6f %.6f %.6f %.6f" % (cls, cx, cy, bw / w, bh / h))
            rep["boxesPerClass"][names[cls]] += 1
        new_stem = stem
        k = 1
        while new_stem in used:
            k += 1
            new_stem = "%s__%d" % (stem, k)
            rep["nameCollisions"].append(stem)
        used.add(new_stem)
        with open(os.path.join(out_lbl, new_stem + ".txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        if args.copy_images:
            ext = os.path.splitext(img)[1]
            shutil.copy2(img, os.path.join(out_img, new_stem + ext))
        else:
            # 不复制时写一个映射清单，split_dataset 需要统一布局时请加 --copy-images
            rep.setdefault("imageSource", {})[new_stem] = img
        rep["converted"] += 1
        if not lines:
            rep["emptyLabel"].append(new_stem)

    rep["unmapped"] = dict(rep["unmapped"])
    rep["boxesPerClass"] = dict(rep["boxesPerClass"])
    write_json(os.path.join(args.out, "voc_report.json"), rep)
    print("VOC xml=%d converted=%d missingImage=%d unmapped=%s boxes=%s" % (
        rep["xmlTotal"], rep["converted"], len(rep["missingImage"]), rep["unmapped"], rep["boxesPerClass"]))


if __name__ == "__main__":
    main()