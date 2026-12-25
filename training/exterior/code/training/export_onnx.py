"""导出 ONNX 并记录哈希/输入输出形状（与 APK 端侧参数一致：imgsz=320, opset=12, simplify, 静态 batch=1, 不内置 NMS）。

用法：
  python training/export_onnx.py --weights runs/helmet_yolo11/weights/best.pt --out exports/helmet11.onnx \
      --imgsz 320 --opset 12

输出：<out>、<out 同目录>/export_record.json、<out 同目录>/<stem>_onnx_meta.json
注意：原生 best.pt 必须保留；不要改名成 .pth 冒充；导出后建议用 eval_yolo11.py 对导出模型复测 mAP 下降（<1% 可接受）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--imgsz", type=int, default=320)
    ap.add_argument("--opset", type=int, default=12)
    ap.add_argument("--no-simplify", dest="simplify", action="store_false", default=True)
    args = ap.parse_args()

    from ultralytics import YOLO
    model = YOLO(args.weights)
    exported = model.export(format="onnx", imgsz=args.imgsz, opset=args.opset,
                            simplify=args.simplify, dynamic=False, nms=False)
    exported = str(exported)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    if os.path.abspath(exported) != os.path.abspath(args.out):
        shutil.copy2(exported, args.out)
    rec = {"time": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
           "weights": os.path.abspath(args.weights), "weightsSha256": sha256(args.weights),
           "onnx": os.path.abspath(args.out), "onnxSha256": sha256(args.out),
           "onnxBytes": os.path.getsize(args.out), "imgsz": args.imgsz, "opset": args.opset,
           "simplify": args.simplify, "dynamic": False, "nms": False}
    meta = {}
    try:
        import numpy as np
        import onnxruntime as ort
        s = ort.InferenceSession(args.out, providers=["CPUExecutionProvider"])
        meta = {"onnxruntime": ort.__version__,
                "input": {"name": s.get_inputs()[0].name, "shape": list(s.get_inputs()[0].shape)},
                "output": {"name": s.get_outputs()[0].name, "shape": list(s.get_outputs()[0].shape)},
                "metadata": dict(s.get_modelmeta().custom_metadata_map)}
        x = np.zeros((1, 3, args.imgsz, args.imgsz), dtype=np.float32)
        y = s.run(None, {s.get_inputs()[0].name: x})[0]
        meta["smokeOutputShape"] = list(y.shape)
        meta["smokeOutputFinite"] = bool(np.isfinite(y).all())
    except Exception as e:
        meta = {"verifyError": "%s: %s" % (type(e).__name__, e)}
    rec["onnxCheck"] = meta
    with open(os.path.join(os.path.dirname(os.path.abspath(args.out)), "export_record.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    stem = os.path.splitext(os.path.basename(args.out))[0]
    with open(os.path.join(os.path.dirname(os.path.abspath(args.out)), stem + "_export_record.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    print(json.dumps(rec, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()