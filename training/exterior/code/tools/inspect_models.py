"""输出模型与 APK 核对信息（JSON 到 stdout）。

用法：python tools/inspect_models.py <adas.onnx> <helmet.onnx> <apk> [输出json路径]
需要：onnxruntime、numpy（推理环境）；解析 APK 元信息可选 androguard（见 --dxlib）。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import zipfile


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def onnx_meta(path):
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = 1
    s = ort.InferenceSession(path, sess_options=so, providers=["CPUExecutionProvider"])
    m = s.get_modelmeta()
    return {
        "file": os.path.basename(path), "sizeBytes": os.path.getsize(path), "sha256": sha256(path),
        "producer": m.producer_name, "graph": m.graph_name,
        "description": m.description,
        "customMetadata": dict(m.custom_metadata_map) if m.custom_metadata_map else {},
        "inputs": [{"name": i.name, "shape": list(i.shape), "type": i.type} for i in s.get_inputs()],
        "outputs": [{"name": o.name, "shape": list(o.shape), "type": o.type} for o in s.get_outputs()],
        "onnxruntime": ort.__version__,
    }


def apk_meta(path, dxlib=None):
    if dxlib and os.path.isdir(dxlib):
        sys.path.insert(0, dxlib)
    info = {"file": os.path.basename(path), "sizeBytes": os.path.getsize(path), "sha256": sha256(path)}
    try:
        import logging
        logging.disable(logging.CRITICAL)
        from androguard.core.apk import APK
        a = APK(path)
        info.update({
            "package": a.get_package(), "versionName": a.get_androidversion_name(),
            "versionCode": a.get_androidversion_code(),
            "minSdk": a.get_min_sdk_version(), "targetSdk": a.get_target_sdk_version(),
            "permissions": sorted(a.get_permissions()),
            "activities": len(a.get_activities()), "services": len(a.get_services()),
        })
    except Exception as e:
        info["androguardError"] = "%s: %s" % (type(e).__name__, e)
    assets = {}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.lower().endswith(".onnx"):
                data = z.read(n)
                assets[n] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        info["nativeLibs"] = sorted(n for n in z.namelist() if n.startswith("lib/") and n.endswith(".so") and "onnx" in n.lower())
        dexes = [n for n in z.namelist() if n.startswith("classes") and n.endswith(".dex")]
        info["dexCount"] = len(dexes)
    info["onnxAssets"] = assets
    return info


if __name__ == "__main__":
    argv = sys.argv[1:]
    dxlib = None
    if "--dxlib" in argv:
        i = argv.index("--dxlib")
        dxlib = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    adas, helmet, apk = argv[0], argv[1], argv[2]
    out = {
        "adas": onnx_meta(adas), "helmet": onnx_meta(helmet),
        "apk": apk_meta(apk, dxlib),
    }
    txt = json.dumps(out, ensure_ascii=False, indent=2)
    if len(argv) > 3:
        with open(argv[3], "w", encoding="utf-8") as f:
            f.write(txt)
        print("written", argv[3])
    else:
        print(txt)