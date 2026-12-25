"""LabelMe JSON → YOLO txt 转换（针对三个易错点做了显式处理与计数）。

用法：
  python training/convert_labelme.py --src <LabelMe根目录> --out <输出目录> --schema mine_road [--copy-images]

三个易错点：
  1) 缺 json 的图片不硬配标签：只遍历 *.json，找不到图片的跳过；同时统计“有图片无 json”清单；
  2) 类别只取 json 内 shapes[].label，绝不用文件夹名当类别；
  3) 同义标签按 label_map.json 合并（如 speed_beaker → speed_breaker），合并次数写入报告；
     未登记标签写入 unmapped 并跳过。
其他：rectangle 取 2 点；polygon 取外接矩形；其余 shape_type 跳过并计数；越界坐标裁剪到图内。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 直接按路径运行脚本时也能 import common
import shutil
from collections import Counter

from common import DEFAULT_LABEL_MAP, find_image, list_images, load_schema, write_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--schema", required=True)
    ap.add_argument("--label-map", default=None)
    ap.add_argument("--copy-images", action="store_true")
    args = ap.parse_args()

    names, lookup = load_schema(args.schema, args.label_map or DEFAULT_LABEL_MAP)
    out_img = os.path.join(args.out, "images", "all")
    out_lbl = os.path.join(args.out, "labels", "all")
    os.makedirs(out_img, exist_ok=True)
    os.makedirs(out_lbl, exist_ok=True)

    all_images = list_images(args.src)
    image_keys = {os.path.splitext(os.path.abspath(p))[0] for p in all_images}
    jsons = []
    for dp, _, fns in os.walk(args.src):
        for fn in fns:
            if fn.lower().endswith(".json"):
                jsons.append(os.path.join(dp, fn))
    jsons.sort()

    rep = {"src": os.path.abspath(args.src), "schema": args.schema, "classNames": names,
           "imagesInTree": len(all_images), "jsonTotal": len(jsons), "converted": 0,
           "nonLabelmeJson": 0, "missingImage": [], "missingJsonImages": [],
           "labelsFromJsonOnly": True, "synonymMerged": Counter(), "unmapped": Counter(),
           "skippedShapes": Counter(), "zeroArea": 0, "boxesPerClass": Counter()}
    used_images = set()
    used_stems = set()
    for jp in jsons:
        try:
            with open(jp, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            rep["nonLabelmeJson"] += 1
            continue
        if not isinstance(data, dict) or "shapes" not in data:
            rep["nonLabelmeJson"] += 1      # 例如 classes.txt 旁边混入的配置文件
            continue
        jd = os.path.dirname(jp)
        img = None
        ip = data.get("imagePath")
        if ip:
            cand = ip if os.path.isabs(ip) else os.path.join(jd, ip)
            if os.path.isfile(cand):
                img = cand
        stem = os.path.splitext(os.path.basename(jp))[0]
        if img is None:
            img = find_image(stem, [jd, os.path.dirname(jd)])
        if img is None:
            rep["missingImage"].append(jp)
            continue
        used_images.add(os.path.splitext(os.path.abspath(img))[0])
        w = data.get("imageWidth"); h = data.get("imageHeight")
        if not w or not h:
            from PIL import Image
            with Image.open(img) as im:
                w, h = im.size
        lines = []
        for sh in data.get("shapes", []):
            st = sh.get("shape_type", "polygon")
            pts = sh.get("points") or []
            if st == "rectangle" and len(pts) == 2:
                xs = [pts[0][0], pts[1][0]]; ys = [pts[0][1], pts[1][1]]
            elif st == "polygon" and len(pts) >= 3:
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            else:
                rep["skippedShapes"][st] += 1
                continue
            raw = (sh.get("label") or "").strip()
            cls = lookup.get(raw.lower())
            if cls is None:
                rep["unmapped"][raw] += 1
                continue
            if raw.lower() != names[cls].lower():
                rep["synonymMerged"]["%s→%s" % (raw, names[cls])] += 1
            x1 = min(max(min(xs), 0.0), float(w)); x2 = min(max(max(xs), 0.0), float(w))
            y1 = min(max(min(ys), 0.0), float(h)); y2 = min(max(max(ys), 0.0), float(h))
            bw, bh = x2 - x1, y2 - y1
            if bw < 1.0 or bh < 1.0:
                rep["zeroArea"] += 1
                continue
            lines.append("%d %.6f %.6f %.6f %.6f" % (cls, (x1 + x2) / 2 / w, (y1 + y2) / 2 / h, bw / w, bh / h))
            rep["boxesPerClass"][names[cls]] += 1
        new_stem = stem
        k = 1
        while new_stem in used_stems:
            k += 1
            new_stem = "%s__%d" % (stem, k)
        used_stems.add(new_stem)
        with open(os.path.join(out_lbl, new_stem + ".txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        if args.copy_images:
            shutil.copy2(img, os.path.join(out_img, new_stem + os.path.splitext(img)[1]))
        else:
            rep.setdefault("imageSource", {})[new_stem] = img
        rep["converted"] += 1

    missing_json = [p for p in all_images if os.path.splitext(os.path.abspath(p))[0] not in used_images]
    rep["missingJsonImages"] = missing_json[:200]
    rep["missingJsonCount"] = len(missing_json)
    rep["unmapped"] = dict(rep["unmapped"])
    rep["synonymMerged"] = dict(rep["synonymMerged"])
    rep["skippedShapes"] = dict(rep["skippedShapes"])
    rep["boxesPerClass"] = dict(rep["boxesPerClass"])
    write_json(os.path.join(args.out, "labelme_report.json"), rep)
    print("LabelMe json=%d converted=%d missingImage=%d missingJsonImages=%d unrecognizedJson=%d merged=%s unmapped=%s" % (
        rep["jsonTotal"], rep["converted"], len(rep["missingImage"]), rep["missingJsonCount"],
        rep["nonLabelmeJson"], rep["synonymMerged"], rep["unmapped"]))


if __name__ == "__main__":
    main()