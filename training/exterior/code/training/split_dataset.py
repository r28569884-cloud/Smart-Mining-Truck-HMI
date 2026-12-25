"""按场景/视频分组划分 train/val/test，杜绝同一段视频的相邻帧跨集合。

用法：
  python training/split_dataset.py --src <convert_* 输出目录> --out <划分输出目录> \
      --schema mine_road --ratios 0.7 0.2 0.1 --seed 42

分组规则：文件名去掉末尾数字与分隔符后作为组名（如 video01_000123 → video01），
也可用 --groups-csv（两列：文件名或去后缀名, 组名）显式指定。
输出：out/images/{train,val,test}、out/labels/{...}、data.yaml、split_manifest.csv、split_report.json
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import re
import shutil
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 直接按路径运行脚本时也能 import common
from common import label_path_for_image, list_images, load_schema, write_json


def group_key(stem: str) -> str:
    g = re.sub(r"[_\-\s]*\d+$", "", stem)
    return g if g else stem


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--schema", required=True)
    ap.add_argument("--label-map", default=None)
    ap.add_argument("--ratios", nargs=3, type=float, default=[0.7, 0.2, 0.1], metavar=("TRAIN", "VAL", "TEST"))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--groups-csv", default=None, help="可选：每行 filename_group,group")
    ap.add_argument("--move", action="store_true", help="移动而非复制（默认复制）")
    args = ap.parse_args()

    from common import DEFAULT_LABEL_MAP
    names, _ = load_schema(args.schema, args.label_map or DEFAULT_LABEL_MAP)
    ratio_sum = sum(args.ratios)
    if abs(ratio_sum - 1.0) > 1e-6:
        args.ratios = [r / ratio_sum for r in args.ratios]

    images_dir = os.path.join(args.src, "images")
    labels_dir = os.path.join(args.src, "labels")
    images = list_images(images_dir)
    if not images:
        raise SystemExit("未找到图片：%s" % images_dir)

    override = {}
    if args.groups_csv and os.path.isfile(args.groups_csv):
        with open(args.groups_csv, "r", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                if len(row) >= 2 and row[0].strip() and not row[0].startswith("#"):
                    override[row[0].strip()] = row[1].strip()

    items = []
    missing_label = []
    for img in images:
        lp = label_path_for_image(img)
        if not os.path.isfile(lp) and os.path.isdir(labels_dir):
            # 兜底：labels/all 或 labels/ 平铺查找
            stem = os.path.splitext(os.path.basename(img))[0]
            for cand in (os.path.join(labels_dir, stem + ".txt"), os.path.join(labels_dir, "all", stem + ".txt")):
                if os.path.isfile(cand):
                    lp = cand
                    break
        if not os.path.isfile(lp):
            missing_label.append(img)
            continue
        stem = os.path.splitext(os.path.basename(img))[0]
        g = override.get(os.path.basename(img)) or override.get(stem) or group_key(stem)
        items.append({"img": img, "label": lp, "group": g, "stem": stem})

    groups = defaultdict(list)
    for it in items:
        groups[it["group"]].append(it)
    gkeys = sorted(groups.keys())
    rng = random.Random(args.seed)
    rng.shuffle(gkeys)

    total = len(items)
    targets = {"train": args.ratios[0] * total, "val": args.ratios[1] * total, "test": args.ratios[2] * total}
    assigned = {"train": 0, "val": 0, "test": 0}
    split_of_group = {}
    for g in gkeys:
        n = len(groups[g])
        # 选“相对缺口最大”的集合（(目标-已分)/目标）；并列按 train→val→test。
        # 用相对缺口而非绝对缺口，小数据集也能轮流落到 val/test，不会因并列总被 train 吃掉。
        best = max(("train", "val", "test"),
                   key=lambda s: ((targets[s] - assigned[s]) / targets[s]) if targets[s] > 0 else -1.0)
        split_of_group[g] = best
        assigned[best] += n

    for s in ("train", "val", "test"):
        os.makedirs(os.path.join(args.out, "images", s), exist_ok=True)
        os.makedirs(os.path.join(args.out, "labels", s), exist_ok=True)

    manifest_rows = []
    class_inst = {s: Counter() for s in ("train", "val", "test")}
    for g in sorted(groups):
        s = split_of_group[g]
        for it in groups[g]:
            dst_img = os.path.join(args.out, "images", s, os.path.basename(it["img"]))
            dst_lbl = os.path.join(args.out, "labels", s, it["stem"] + ".txt")
            if args.move:
                shutil.move(it["img"], dst_img)
            else:
                shutil.copy2(it["img"], dst_img)
            shutil.copy2(it["label"], dst_lbl)
            manifest_rows.append([os.path.basename(it["img"]), g, s, it["stem"] + ".txt"])
            with open(dst_lbl, "r", encoding="utf-8") as f:
                for ln in f:
                    parts = ln.split()
                    if parts and parts[0].isdigit():
                        c = int(parts[0])
                        if 0 <= c < len(names):
                            class_inst[s][names[c]] += 1

    data_yaml = os.path.join(args.out, "data.yaml")
    with open(data_yaml, "w", encoding="utf-8") as f:
        f.write("# 由 split_dataset.py 生成（seed=%d, ratios=%s, schema=%s）\n" % (args.seed, args.ratios, args.schema))
        f.write("path: %s\n" % os.path.abspath(args.out).replace("\\", "/"))
        f.write("train: images/train\nval: images/val\ntest: images/test\n\nnames:\n")
        for i, n in enumerate(names):
            f.write("  %d: %s\n" % (i, n))

    with open(os.path.join(args.out, "split_manifest.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["image", "group", "split", "label"])
        w.writerows(manifest_rows)

    leak = []
    group_splits = defaultdict(set)
    for g in groups:
        group_splits[g].add(split_of_group[g])
    leak = [g for g, s in group_splits.items() if len(s) > 1]
    rep = {
        "schema": args.schema, "classNames": names, "seed": args.seed, "ratios": args.ratios,
        "totalImages": total, "imagesPerSplit": {s: assigned[s] for s in assigned},
        "groupsTotal": len(groups), "groupsPerSplit": {s: sum(1 for g, x in split_of_group.items() if x == s) for s in assigned},
        "instancesPerClass": {s: dict(class_inst[s]) for s in class_inst},
        "missingLabel": missing_label, "groupLeakage": leak,
        "checks": {
            "noGroupAcrossSplits": len(leak) == 0,
            "allSplitsNonEmpty": all(assigned[s] > 0 for s in assigned),
        },
        "note": "分组按文件名尾部数字剥离；若文件名规则特殊，请用 --groups-csv 显式指定后重跑。",
    }
    write_json(os.path.join(args.out, "split_report.json"), rep)
    print("images=%d groups=%d split=%s groups=%s leakage=%d" % (
        total, len(groups), rep["imagesPerSplit"], rep["groupsPerSplit"], len(leak)))
    if not rep["checks"]["allSplitsNonEmpty"]:
        print("警告：有集合为空（数据量太少或比例设置问题），请调整 ratios 或补充数据。")


if __name__ == "__main__":
    main()