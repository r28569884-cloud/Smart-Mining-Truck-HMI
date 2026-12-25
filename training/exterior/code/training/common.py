"""数据转换/划分公共工具（仅标准库）。"""
from __future__ import annotations

import json
import os

IMG_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
CODE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LABEL_MAP = os.path.join(CODE_DIR, "configs", "label_map.json")


def load_schema(schema: str, label_map_path: str = DEFAULT_LABEL_MAP):
    with open(label_map_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if schema not in data:
        raise SystemExit("schema %r 不存在，可选：%s" % (schema, [k for k in data if not k.startswith("_")]))
    s = data[schema]
    names = list(s["names"])
    lookup = {}
    for canon, aliases in s["aliases"].items():
        if canon not in names:
            continue
        for a in aliases + [canon]:
            lookup[a.strip().lower()] = names.index(canon)
    return names, lookup


def find_image(stem: str, search_dirs, exts=IMG_EXTS):
    for d in search_dirs:
        for e in exts:
            p = os.path.join(d, stem + e)
            if os.path.isfile(p):
                return p
    return None


def list_images(root: str):
    out = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if fn.lower().endswith(IMG_EXTS):
                out.append(os.path.join(dp, fn))
    return sorted(out)


def label_path_for_image(img_path: str, images_dir_hint: str = None):
    """YOLO 布局：把 /images/ 段替换成 /labels/，后缀换 .txt。"""
    p = img_path.replace("\\", "/")
    if "/images/" in p:
        q = p.replace("/images/", "/labels/")
    elif images_dir_hint and p.startswith(images_dir_hint.replace("\\", "/")):
        q = p.replace("/images", "/labels", 1)
    else:
        q = os.path.splitext(p)[0] + ".txt"
    return os.path.splitext(q)[0] + ".txt"


def write_json(path: str, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)