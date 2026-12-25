"""真实四包数据集 → YOLO 格式（三套任务数据集）准备脚本。

用法（在 <conda_env> 环境）：
  python training/prepare_real_datasets.py --raw <raw> --out <work>

输入（--raw 下）：
  helmet/   工人头盔数据集.zip 解压（annotations/*.xml + images/*.png，VOC）
  vehicle/  汽车数据集.zip 解压（vehicle dataset/{train,valid}/{images,labels}，YOLO + classes.txt）
  road/     马路经典目标.zip 解压（Senior-Design-VIAD-4/{train,valid,test}/_annotations.coco.json，COCO）
  adas/     智能驾驶ADAS.zip 解压（LabelMe JSON，含 imageData）

输出（--out 下）：
  helmet_all/        images/all + labels/all + groups.csv + convert_report.json
  road_user_all/     同上（pedestrian, bicycle, motorcycle, vehicle, animal）
  road_hazard_all/   同上（roadblock, pothole；roadblock 样本全部来自 traffic_cone）
  vehicle_counterexample/  held-out 纯车辆图片（来自汽车数据集 valid，按哈希/近重聚类与训练隔离）
  prepare_summary.json

处理要点（均可复查，报告里逐项计数）：
  * VOC 坐标 1 基闭区间 → 0 基归一化，越界裁剪；
  * COCO bbox [x,y,w,h] → 归一化 xywh；未知类别只计数不猜；
  * LabelMe 同一张照片在多个类别文件夹重复出现且标注不同 → 按图片 MD5 合并各副本 shapes；
  * 同一数据集内 MD5 完全相同的图片只保留一份（标注合并）；跨 split 重复不会被分到不同集合；
  * 近重复（dHash 64bit 汉明距离 ≤4，pigeonhole 分桶 + 并查集）作为同一分组写入 groups.csv，
    供 split_dataset.py --groups-csv 使用，防止同一视频/连拍相邻帧跨 train/val/test；
  * vehicle/adas 原图长边 >640 时等比缩到长边 640（仅缩小不放大），标签为归一化坐标不受影响。
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import IMG_EXTS, list_images, write_json  # noqa: E402

from PIL import Image  # noqa: E402

Image.MAX_IMAGE_PIXELS = None


# ---------------------------------------------------------------- helpers
def md5_file(path, chunk=1 << 20):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def dhash(path, size=8):
    try:
        with Image.open(path) as im:
            if im.width > 1024 or im.height > 1024:
                im.draft("L", (256, 256))
            g = im.convert("L").resize((size + 1, size), Image.BILINEAR)
            px = list(g.getdata())
    except Exception:
        return None
    v = 0
    for y in range(size):
        row = px[y * (size + 1):(y + 1) * (size + 1)]
        for x in range(size):
            v = (v << 1) | (1 if row[x] > row[x + 1] else 0)
    return v


def cluster_images(items, thresh=4):
    """items: list of (key, image_path). 返回 key -> group_id。"""
    hs = []
    for k, p in items:
        h = dhash(p)
        if h is not None:
            hs.append((k, h))
    parent = list(range(len(hs)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    shifts = [51, 38, 25, 12, 0]  # 5 段覆盖 64bit，汉明距离<=4 时至少一段完全相同
    for sh in shifts:
        buckets = collections.defaultdict(list)
        for i, (k, h) in enumerate(hs):
            buckets[(h >> sh) & 0x1FFF].append(i)
        for b in buckets.values():
            if 1 < len(b) <= 600:
                for i in range(len(b)):
                    hi = hs[b[i]][1]
                    for j in range(i + 1, len(b)):
                        if bin(hi ^ hs[b[j]][1]).count("1") <= thresh:
                            union(b[i], b[j])
    comp = collections.defaultdict(list)
    for i, (k, h) in enumerate(hs):
        comp[find(i)].append(k)
    groups = {}
    stats = {"imagesHashed": len(hs), "clusters": len(comp),
             "multiClusters": sum(1 for v in comp.values() if len(v) > 1),
             "filesInMultiClusters": sum(len(v) for v in comp.values() if len(v) > 1),
             "largestCluster": max((len(v) for v in comp.values()), default=0)}
    for gi, root in enumerate(sorted(comp, key=lambda r: (-len(comp[r]), str(comp[r][0]))), 1):
        for k in comp[root]:
            groups[k] = "g%05d" % gi
    return groups, stats


def save_image(src, dst_base, max_side):
    """返回实际输出文件名（带扩展名）。长边 > max_side 或非 JPG/PNG 时转存 JPEG。"""
    with Image.open(src) as im:
        im.load()
        w, h = im.size
        need_resize = max(w, h) > max_side
        ext = os.path.splitext(src)[1].lower()
        if need_resize:
            scale = max_side / float(max(w, h))
            nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
            im2 = im.convert("RGB").resize((nw, nh), Image.LANCZOS)
            dst = dst_base + ".jpg"
            im2.save(dst, quality=92)
            return dst
        dst = dst_base + ext
        shutil.copy2(src, dst)
        return dst


def write_yolo_label(path, boxes, names):
    """boxes: list of (cls, x1, y1, x2, y2) in pixel coords already clipped; need W,H via caller normalize."""
    with open(path, "w", encoding="utf-8") as f:
        for cls, cx, cy, bw, bh in boxes:
            f.write("%d %.6f %.6f %.6f %.6f\n" % (cls, cx, cy, bw, bh))


def norm_box(cls, x1, y1, x2, y2, W, H):
    x1 = min(max(x1, 0.0), float(W)); x2 = min(max(x2, 0.0), float(W))
    y1 = min(max(y1, 0.0), float(H)); y2 = min(max(y2, 0.0), float(H))
    bw, bh = x2 - x1, y2 - y1
    if bw < 1.0 or bh < 1.0:
        return None
    return (cls, (x1 + x2) / 2.0 / W, (y1 + y2) / 2.0 / H, bw / W, bh / H)


# ---------------------------------------------------------------- helmet
def prepare_helmet(raw, out):
    src_root = os.path.join(raw, "helmet")
    xmls = []
    images = {}
    for dp, _, fns in os.walk(src_root):
        for fn in fns:
            e = os.path.splitext(fn)[1].lower()
            if e == ".xml":
                xmls.append(os.path.join(dp, fn))
            elif e in IMG_EXTS:
                images.setdefault(os.path.splitext(fn)[0], []).append(os.path.join(dp, fn))
    xmls.sort()
    names = ["helmet", "head", "person"]
    lookup = {"helmet": 0, "head": 1, "person": 2}
    out_img = os.path.join(out, "images", "all"); out_lbl = os.path.join(out, "labels", "all")
    os.makedirs(out_img, exist_ok=True); os.makedirs(out_lbl, exist_ok=True)
    rep = {"source": "工人头盔数据集.zip", "annotationFormat": "Pascal VOC XML", "classNames": names,
           "xmlTotal": len(xmls), "converted": 0, "missingImage": 0, "unmapped": collections.Counter(),
           "clampedBoxes": 0, "skippedBoxes": 0, "boxesPerClass": collections.Counter(), "emptyLabel": 0}
    manifest = []
    for xp in xmls:
        stem = os.path.splitext(os.path.basename(xp))[0]
        cand = images.get(stem)
        if not cand:
            rep["missingImage"] += 1; continue
        ip = cand[0]
        s = open(xp, "r", encoding="utf-8", errors="ignore").read()
        m = re.search(r"<width>(\d+)</width>\s*<height>(\d+)</height>", s)
        W, H = (int(m.group(1)), int(m.group(2))) if m else Image.open(ip).size
        boxes = []
        for obj in re.finditer(r"<object>(.*?)</object>", s, flags=re.S):
            o = obj.group(1)
            nm = re.search(r"<name>\s*([^<]+?)\s*</name>", o)
            bb = re.search(r"<xmin>(\d+)</xmin>\s*<ymin>(\d+)</ymin>\s*<xmax>(\d+)</xmax>\s*<ymax>(\d+)</ymax>", o)
            if not nm or not bb:
                continue
            lab = nm.group(1).strip()
            if lab.lower() not in lookup:
                rep["unmapped"][lab] += 1; continue
            x1, y1, x2, y2 = [float(v) for v in bb.groups()]
            if x1 < 1 or y1 < 1 or x2 > W or y2 > H:
                rep["clampedBoxes"] += 1
            nb = norm_box(lookup[lab.lower()], x1 - 1.0, y1 - 1.0, x2, y2, W, H)  # VOC 1 基闭区间->0基
            if nb is None:
                rep["skippedBoxes"] += 1; continue
            boxes.append(nb); rep["boxesPerClass"][lab] += 1
        if not boxes:
            rep["emptyLabel"] += 1
        dst = save_image(ip, os.path.join(out_img, stem), max_side=1024)
        write_yolo_label(os.path.join(out_lbl, stem + ".txt"), boxes, names)
        manifest.append([stem, os.path.relpath(ip, src_root), "helmet", os.path.basename(dst)])
        rep["converted"] += 1
    groups, gstats = cluster_images([(m[0], os.path.join(out_img, m[3])) for m in manifest], thresh=4)
    with open(os.path.join(out, "groups.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["stem", "group"])
        for m in manifest:
            w.writerow([m[0], groups.get(m[0], "g_single_%s" % m[0])])
    with open(os.path.join(out, "source_manifest.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["name", "sourceRelPath", "dataset", "outputFile"]); w.writerows(manifest)
    rep["unmapped"] = dict(rep["unmapped"]); rep["boxesPerClass"] = dict(rep["boxesPerClass"])
    rep["nearDuplicateClusters"] = gstats
    write_json(os.path.join(out, "convert_report.json"), rep)
    print("[helmet]", rep["converted"], "imgs", rep["boxesPerClass"], "clusters", gstats, flush=True)
    return rep


# ---------------------------------------------------------------- road COCO
def load_coco_split(root, split, mapping):
    """返回 {image_file: {"boxes":[...], "hash":..., "path":...}}, 统计."""
    d = json.load(open(os.path.join(root, split, "_annotations.coco.json"), encoding="utf-8"))
    cats = {c["id"]: c["name"] for c in d["categories"]}
    imgs = {im["id"]: im for im in d["images"]}
    per_img = collections.defaultdict(list)
    stats = {"images": len(d["images"]), "annotations": len(d["annotations"]),
             "unmapped": collections.Counter(), "boxesPerClass": collections.Counter(),
             "skippedBoxes": 0}
    for a in d["annotations"]:
        cname = cats.get(a["category_id"], str(a["category_id"]))
        if cname not in mapping:
            stats["unmapped"][cname] += 1; continue
        im = imgs[a["image_id"]]
        W, H = im.get("width") or 0, im.get("height") or 0
        if not W or not H:
            W, H = 300, 300
        x, y, w, h = a["bbox"]
        nb = norm_box(mapping[cname], x, y, x + w, y + h, W, H)
        if nb is None:
            stats["skippedBoxes"] += 1; continue
        per_img[a["image_id"]].append(nb)
        stats["boxesPerClass"][cname] += 1
    res = {}
    for iid, boxes in per_img.items():
        im = imgs[iid]
        p = os.path.join(root, split, im["file_name"])
        if not os.path.isfile(p):
            continue
        res[im["file_name"]] = {"path": p, "boxes": boxes, "W": im.get("width"), "H": im.get("height"), "split": split}
    stats["unmapped"] = dict(stats["unmapped"]); stats["boxesPerClass"] = dict(stats["boxesPerClass"])
    stats["keptImages"] = len(res)
    return res, stats


# ---------------------------------------------------------------- vehicle YOLO
def load_vehicle(raw, mapping):
    ds = os.path.join(raw, "vehicle", "vehicle dataset")
    classes = [l.strip() for l in open(os.path.join(ds, "classes.txt"), encoding="utf-8") if l.strip()]
    res = {}
    stats = {"classes": classes, "unmapped": collections.Counter(), "boxesPerClass": collections.Counter(),
             "imagesPerSplit": {}, "emptyLabel": 0, "skippedBoxes": 0}
    for split in ["train", "valid"]:
        idir = os.path.join(ds, split, "images"); ldir = os.path.join(ds, split, "labels")
        cnt = 0
        for fn in sorted(os.listdir(idir)):
            if not fn.lower().endswith(IMG_EXTS):
                continue
            stem = os.path.splitext(fn)[0]
            lp = os.path.join(ldir, stem + ".txt")
            ip = os.path.join(idir, fn)
            boxes = []
            if os.path.isfile(lp):
                for ln in open(lp, encoding="utf-8", errors="ignore"):
                    p = ln.split()
                    if len(p) < 5:
                        continue
                    try:
                        c = int(float(p[0])); cx, cy, bw, bh = map(float, p[1:5])
                    except ValueError:
                        continue
                    cname = classes[c] if 0 <= c < len(classes) else str(c)
                    if cname not in mapping:
                        stats["unmapped"][cname] += 1; continue
                    if bw <= 0 or bh <= 0:
                        stats["skippedBoxes"] += 1; continue
                    boxes.append((mapping[cname], cx, cy, bw, bh))
                    stats["boxesPerClass"][cname] += 1
            if not boxes:
                stats["emptyLabel"] += 1
                continue
            res[split + "/" + fn] = {"path": ip, "boxes": boxes, "split": split, "origName": fn}
            cnt += 1
        stats["imagesPerSplit"][split] = cnt
    stats["unmapped"] = dict(stats["unmapped"]); stats["boxesPerClass"] = dict(stats["boxesPerClass"])
    return res, stats


# ---------------------------------------------------------------- ADAS LabelMe
def load_adas(raw, mapping):
    a_root = os.path.join(raw, "adas")
    img_by_hash = collections.defaultdict(list)
    json_by_stem_path = {}
    for dp, _, fns in os.walk(a_root):
        for fn in fns:
            e = os.path.splitext(fn)[1].lower()
            p = os.path.join(dp, fn)
            if e in (".jpg", ".jpeg", ".png"):
                img_by_hash[md5_file(p)].append(p)
            elif e == ".json":
                json_by_stem_path[os.path.splitext(p)[0]] = p
    stats = {"imagesTotal": sum(len(v) for v in img_by_hash.values()), "uniqueImageHashes": len(img_by_hash),
             "mergedDuplicateImages": 0, "imagesWithoutJson": 0, "jsonWithoutImage": 0,
             "unmapped": collections.Counter(), "boxesPerClass": collections.Counter(),
             "skippedShapes": collections.Counter(), "skippedBoxes": 0, "conflictMergedGroups": 0}
    res = {}
    used_json = set()
    for h, paths in sorted(img_by_hash.items()):
        boxes = []; labels_seen = set(); jsons_found = 0
        for p in paths:
            jp = os.path.splitext(p)[0] + ".json"
            if not os.path.isfile(jp):
                continue
            jsons_found += 1; used_json.add(os.path.splitext(jp)[0])
            s = open(jp, "r", encoding="utf-8", errors="ignore").read()
            s = re.sub(r'"imageData"\s*:\s*"[^"]*"', '"imageData":""', s)
            try:
                d = json.loads(s)
            except Exception:
                continue
            W = d.get("imageWidth") or 0; H = d.get("imageHeight") or 0
            if not W or not H:
                with Image.open(p) as im:
                    W, H = im.size
            for sh in d.get("shapes", []):
                st = sh.get("shape_type", "rectangle")
                pts = sh.get("points") or []
                if st != "rectangle" or len(pts) != 2:
                    stats["skippedShapes"][st] += 1; continue
                raw_lab = (sh.get("label") or "").strip()
                if raw_lab not in mapping:
                    stats["unmapped"][raw_lab] += 1; continue
                (x1, y1), (x2, y2) = pts
                nb = norm_box(mapping[raw_lab], min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2), W, H)
                if nb is None:
                    stats["skippedBoxes"] += 1; continue
                # 去重合并：同图片多副本同一框只计一次
                key = (nb[0], round(nb[1], 4), round(nb[2], 4), round(nb[3], 4), round(nb[4], 4))
                if key in labels_seen:
                    continue
                labels_seen.add(key); boxes.append(nb); stats["boxesPerClass"][raw_lab] += 1
        if jsons_found == 0:
            stats["imagesWithoutJson"] += 1; continue
        if len(paths) > 1:
            stats["mergedDuplicateImages"] += len(paths) - 1
            stats["conflictMergedGroups"] += 1
        if not boxes:
            continue
        # 取路径最短/字典序最小的副本作代表
        p0 = sorted(paths, key=lambda x: (len(x), x))[0]
        rel = os.path.relpath(p0, a_root).replace("\\", "/")
        res[rel] = {"path": p0, "boxes": boxes, "W": None, "H": None, "split": "adas", "allPaths": paths}
    for k, jp in json_by_stem_path.items():
        if k not in used_json:
            stats["jsonWithoutImage"] += 1
    stats["unmapped"] = dict(stats["unmapped"]); stats["boxesPerClass"] = dict(stats["boxesPerClass"])
    stats["skippedShapes"] = dict(stats["skippedShapes"])
    stats["keptImages"] = len(res)
    return res, stats


# ---------------------------------------------------------------- assembly
def assemble(name, out, entries, names, max_side, source_stats, extra_rep=None):
    """entries: list of dict{key, path, boxes, source, origRel}"""
    out_img = os.path.join(out, "images", "all"); out_lbl = os.path.join(out, "labels", "all")
    os.makedirs(out_img, exist_ok=True); os.makedirs(out_lbl, exist_ok=True)
    manifest = []
    for i, e in enumerate(entries, 1):
        stem = "%s_%06d" % (name, i)
        dst = save_image(e["path"], os.path.join(out_img, stem), max_side)
        write_yolo_label(os.path.join(out_lbl, stem + ".txt"), e["boxes"], names)
        e["outStem"] = stem
        manifest.append([stem, e["source"], e["origRel"], os.path.basename(dst), len(e["boxes"])])
    # 按实际输出文件计算 dHash 近重聚类
    items = []
    for m in manifest:
        items.append((m[0], os.path.join(out_img, m[3])))
    groups, gstats = cluster_images(items, thresh=4)
    with open(os.path.join(out, "groups.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["stem", "group"])
        for m in manifest:
            w.writerow([m[0], groups.get(m[0], "g_single_%s" % m[0])])
    with open(os.path.join(out, "source_manifest.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["name", "dataset", "sourceRelPath", "outputFile", "boxes"]); w.writerows(manifest)
    rep = {"dataset": name, "classNames": names, "imagesConverted": len(entries),
           "sourceStats": source_stats, "nearDuplicateClusters": gstats,
           "note": "近重聚类=dHash64 汉明距离<=4（pigeonhole 分桶+并查集），同一组只进一个 split"}
    if extra_rep:
        rep.update(extra_rep)
    write_json(os.path.join(out, "convert_report.json"), rep)
    print("[%s] images=%d clusters=%s" % (name, len(entries), gstats), flush=True)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    raw = os.path.abspath(args.raw); out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    summary = {}

    # ================= 1) helmet =================
    summary["helmet"] = prepare_helmet(raw, os.path.join(out, "helmet_all"))

    # ================= 2) road_user =================
    user_names = ["pedestrian", "bicycle", "motorcycle", "vehicle", "animal"]
    road_user_map = {"Person": 0, "person": 0, "bicycle": 1, "motorcycle": 2, "scooter": 2,
                     "car": 3, "Bus": 3, "bus": 3, "Truck": 3, "truck": 3, "sheep": 4}
    road_root = os.path.join(raw, "road", "Senior-Design-VIAD-4")
    road_entries = []
    road_hash = {}
    road_stats_all = {"splits": {}}
    for split in ["train", "valid", "test"]:
        res, st = load_coco_split(road_root, split, road_user_map)
        road_stats_all["splits"][split] = st
        for fn, e in res.items():
            h = md5_file(e["path"])
            if h in road_hash:
                # 完全重复图：合并标注到已有条目，不重复建样本
                exist = road_hash[h]
                seen = {(b[0], round(b[1], 4), round(b[2], 4), round(b[3], 4), round(b[4], 4)) for b in exist["boxes"]}
                for b in e["boxes"]:
                    k = (b[0], round(b[1], 4), round(b[2], 4), round(b[3], 4), round(b[4], 4))
                    if k not in seen:
                        exist["boxes"].append(b); seen.add(k)
                road_stats_all.setdefault("mergedDuplicateFiles", 0)
                road_stats_all["mergedDuplicateFiles"] += 1
                continue
            ent = {"key": fn, "path": e["path"], "boxes": e["boxes"], "source": "road/" + split,
                   "origRel": split + "/" + fn}
            road_hash[h] = ent
            road_entries.append(ent)
    road_stats_all["uniqueImages"] = len(road_entries)
    road_stats_all["boxesPerClassMapped"] = dict(collections.Counter(
        {user_names[b[0]]: 0 for e in road_entries for b in []}))
    # 统计映射后框数
    bpc = collections.Counter()
    for e in road_entries:
        for b in e["boxes"]:
            bpc[user_names[b[0]]] += 1
    road_stats_all["boxesPerClassMapped"] = dict(bpc)
    road_stats_all["unmappedBoxes"] = dict(sum((collections.Counter(x["unmapped"]) for x in road_stats_all["splits"].values()), collections.Counter()))
    print("[road_user] road unique kept:", len(road_entries), dict(bpc), flush=True)

    # vehicle: cluster all train+valid to isolate held-out pure-vehicle valid images
    veh_user_map = {"car": 3, "bus": 3, "truck": 3, "van": 3, "threewheel": 3, "motorbike": 2}
    veh_res, veh_stats = load_vehicle(raw, veh_user_map)
    # md5 unique across all vehicle
    veh_items = []
    vhash = {}
    for key, e in veh_res.items():
        h = md5_file(e["path"])
        e["hash"] = h; e["key"] = key
        e["source"] = "vehicle/" + e["split"]
        e["origRel"] = e["split"] + "/" + e["origName"]
        if h in vhash:
            # 相同图片：保留 train 优先（train 用于训练，valid 用于反例），并把 valid key 记录
            continue
        vhash[h] = e
        veh_items.append(e)
    # near-dup clusters across all vehicle images
    vgroups, vgstats = cluster_images([(e["key"], e["path"]) for e in veh_items], thresh=4)
    # valid 图片（全部含 motorbike 的除外）以及它们的近重组
    valid_keys = [e["key"] for e in veh_items if e["split"] == "valid"]
    valid_clusters = {vgroups.get(k) for k in valid_keys}
    ce_entries = []
    train_entries = []
    heldout_skipped = 0
    for e in veh_items:
        cls_set = {b[0] for b in e["boxes"]}
        if e["split"] == "valid":
            if cls_set <= {3}:  # 纯车辆（不含 motorbike）
                ce_entries.append(e)
            continue
        # train 图片：若与任何 valid 图片同近重组，则不用于训练（防止反例泄漏）
        if vgroups.get(e["key"]) in valid_clusters:
            heldout_skipped += 1
            continue
        train_entries.append(e)
    veh_stats["nearDuplicateClustersAll"] = vgstats
    veh_stats["dedupUniqueImages"] = len(veh_items)
    veh_stats["trainUsedForRoadUser"] = len(train_entries)
    veh_stats["trainExcludedLeakToValid"] = heldout_skipped
    veh_stats["pureVehicleCounterexample"] = len(ce_entries)
    print("[road_user] vehicle train used:", len(train_entries), "counterexample:", len(ce_entries), "excluded leak:", heldout_skipped, flush=True)

    # ADAS for road_user
    adas_user_map = {"pedestrian": 0, "animal": 4, "vehicle": 3}
    adas_u_res, adas_u_stats = load_adas(raw, adas_user_map)
    adas_entries = []
    for rel, e in adas_u_res.items():
        adas_entries.append({"key": "u:" + rel, "path": e["path"], "boxes": e["boxes"], "source": "adas",
                             "origRel": rel})
    print("[road_user] adas kept:", len(adas_entries), adas_u_stats["boxesPerClass"], flush=True)

    entries = road_entries + train_entries + adas_entries
    summary["road_user"] = assemble("roaduser", os.path.join(out, "road_user_all"), entries, user_names, 640, {
        "road": road_stats_all, "vehicle": veh_stats, "adas": adas_u_stats,
    }, extra_rep={
        "sourceMapping": {
            "road": {"Person/person": "pedestrian", "bicycle": "bicycle", "motorcycle/scooter": "motorcycle",
                     "car/Bus/bus/Truck/truck": "vehicle", "sheep": "animal"},
            "vehicle": {"car/bus/truck/van/threewheel": "vehicle", "motorbike": "motorcycle"},
            "adas": {"pedestrian": "pedestrian", "animal": "animal", "vehicle": "vehicle"},
        },
        "sourceImageCounts": {"road": len(road_entries), "vehicleTrain": len(train_entries), "adas": len(adas_entries)},
        "knownGaps": ["动物类仅 road sheep(3图)+adas animal(15图，合并重复后)；无矿道野兽实拍",
                      "road 图像经脱敏处理（黑块遮挡+椒盐噪声）",
                      "矿卡/运石车：汽车数据集无矿卡专用样本，按 truck/van 等通用车辆训练"],
    })

    # ================= 3) road_hazard =================
    hazard_names = ["roadblock", "pothole"]
    road_haz_map = {"traffic_cone": 0, "pothole": 1}
    road_haz_entries = []
    rh_hash = {}
    rh_stats_all = {"splits": {}}
    for split in ["train", "valid", "test"]:
        res, st = load_coco_split(road_root, split, road_haz_map)
        rh_stats_all["splits"][split] = st
        for fn, e in res.items():
            h = md5_file(e["path"])
            if h in rh_hash:
                exist = rh_hash[h]
                seen = {(b[0], round(b[1], 4), round(b[2], 4), round(b[3], 4), round(b[4], 4)) for b in exist["boxes"]}
                for b in e["boxes"]:
                    k = (b[0], round(b[1], 4), round(b[2], 4), round(b[3], 4), round(b[4], 4))
                    if k not in seen:
                        exist["boxes"].append(b); seen.add(k)
                rh_stats_all["mergedDuplicateFiles"] = rh_stats_all.get("mergedDuplicateFiles", 0) + 1
                continue
            ent = {"key": fn, "path": e["path"], "boxes": e["boxes"], "source": "road/" + split,
                   "origRel": split + "/" + fn}
            rh_hash[h] = ent; road_haz_entries.append(ent)
    hbpc = collections.Counter()
    for e in road_haz_entries:
        for b in e["boxes"]:
            hbpc[hazard_names[b[0]]] += 1
    rh_stats_all["uniqueImages"] = len(road_haz_entries)
    rh_stats_all["boxesPerClassMapped"] = dict(hbpc)
    rh_stats_all["unmappedBoxes"] = dict(sum((collections.Counter(x["unmapped"]) for x in rh_stats_all["splits"].values()), collections.Counter()))

    adas_haz_map = {"pothole": 1}
    adas_h_res, adas_h_stats = load_adas(raw, adas_haz_map)
    adas_h_entries = [{"key": "h:" + rel, "path": e["path"], "boxes": e["boxes"], "source": "adas",
                       "origRel": rel} for rel, e in adas_h_res.items()]
    haz_entries = road_haz_entries + adas_h_entries
    summary["road_hazard"] = assemble("hazard", os.path.join(out, "road_hazard_all"), haz_entries, hazard_names, 640, {
        "road": rh_stats_all, "adas": adas_h_stats,
    }, extra_rep={
        "sourceImageCounts": {"road": len(road_haz_entries), "adas": len(adas_h_entries)},
        "sourceMapping": {"road": {"traffic_cone": "roadblock", "pothole": "pothole"},
                          "adas": {"pothole": "pothole"}},
        "knownGaps": ["落石(rockfall)/岩石类：四包数据 0 个标注框，本数据集 roadblock 类全部来自交通锥 traffic_cone（临时路障），不能当作落石模型",
                      "矿道危险区/占道边界：无标注，需第三组虚拟前视或现场补样"],
    })

    # ================= 4) pure-vehicle counterexample set =================
    ce_out = os.path.join(out, "vehicle_counterexample")
    os.makedirs(os.path.join(ce_out, "images"), exist_ok=True)
    os.makedirs(os.path.join(ce_out, "labels"), exist_ok=True)
    ce_rows = []
    for i, e in enumerate(ce_entries, 1):
        stem = "pureveh_%04d" % i
        with Image.open(e["path"]) as im:
            w, h = im.size
        dst = save_image(e["path"], os.path.join(ce_out, "images", stem), 640)
        # 写 GT 标签（仅 vehicle=3 的映射在此用 0 表示 vehicle，方便只检查“是否有行人/两轮车误报”）
        lines = ["0 %.6f %.6f %.6f %.6f" % (b[1], b[2], b[3], b[4]) for b in e["boxes"]]
        open(os.path.join(ce_out, "labels", stem + ".txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
        ce_rows.append([stem, os.path.basename(dst), e["key"], len(e["boxes"])])
    with open(os.path.join(ce_out, "manifest.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["stem", "outputFile", "sourceKey", "vehicleBoxes"]); w.writerows(ce_rows)
    summary["vehicle_counterexample"] = {"images": len(ce_entries), "source": "汽车数据集 valid 中纯车辆（无 motorbike）且与训练集无哈希/近重聚类重叠",
                                         "note": "labels 仅 0=vehicle 占位，用于统计是否误报行人/两轮车/动物等非车辆类别"}
    print("[counterexample] images:", len(ce_entries), flush=True)

    summary["_meta"] = {"generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "raw": raw, "out": out,
                        "elapsedSec": round(time.time() - t0, 1)}
    write_json(os.path.join(out, "prepare_summary.json"), summary)
    print("DONE", round(time.time() - t0, 1), "s", flush=True)


if __name__ == "__main__":
    main()