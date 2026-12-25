"""ONNX 推理公共代码：按 APK 反编译的 YoloDetector 参数复刻预处理/后处理。

APK 实参（classes2.dex，Lcom/chongqing/carinfo/dms/YoloDetector;）：
  INPUT_SIZE=320, PAD_COLOR=RGB(114,114,114), CONF_TH=0.3, IOU_TH=0.45
  preprocess: scale=min(320/W,320/H); new_w=max(1,round(W*scale)); new_h=max(1,round(H*scale))
              padX=(320-new_w)/2; padY=(320-new_h)/2（居中补边）
              RGB 转 float 乘 1/255，CHW 排列
  postprocess: 输出 [1, 4+nc, N]，每个 anchor 取类别分最高者；分数 >= CONF_TH 保留；
              x1=(cx-0.5w-padX)/scale……；逐类别 NMS，IoU > IOU_TH 抑制
已知差异：Android Canvas 在浮点 RectF 处的边缘抗锯齿与 PIL 整像素粘贴存在亚像素差异，
对照结果以标注框和置信度为主，误差说明见 模型对照实测报告.md。
"""
from __future__ import annotations

import hashlib
import os

import numpy as np
import onnxruntime as ort
from PIL import Image

SIZE = 320
PAD = 114
CONF_TH = 0.30
IOU_TH = 0.45


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def letterbox(img: Image.Image):
    w, h = img.size
    scale = min(SIZE / w, SIZE / h)
    new_w = max(1, int(np.floor(w * scale + 0.5)))
    new_h = max(1, int(np.floor(h * scale + 0.5)))
    pad_x = (SIZE - new_w) / 2.0
    pad_y = (SIZE - new_h) / 2.0
    canvas = Image.new("RGB", (SIZE, SIZE), (PAD, PAD, PAD))
    resized = img.resize((new_w, new_h), Image.Resampling.BILINEAR)
    canvas.paste(resized, (int(round(pad_x)), int(round(pad_y))))
    arr = np.asarray(canvas, dtype=np.float32) / 255.0
    arr = np.transpose(arr, (2, 0, 1))[None, ...]
    return np.ascontiguousarray(arr), scale, pad_x, pad_y


def iou(a, b) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


class Detector:
    def __init__(self, model_path: str, labels: list):
        self.labels = list(labels)
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.sess = ort.InferenceSession(model_path, sess_options=so, providers=["CPUExecutionProvider"])
        self.input_name = self.sess.get_inputs()[0].name
        self.output_name = self.sess.get_outputs()[0].name

    def detect(self, img: Image.Image, conf_th: float = CONF_TH, iou_th: float = IOU_TH):
        x, scale, pad_x, pad_y = letterbox(img)
        out = self.sess.run([self.output_name], {self.input_name: x})[0]
        pred = out[0]  # [C, N]
        c, n = pred.shape
        nc = c - 4
        dets = []
        for i in range(n):
            scores = pred[4:, i]
            cls = int(np.argmax(scores))
            conf = float(scores[cls])
            if conf < conf_th:
                continue
            cx, cy, bw, bh = [float(v) for v in pred[:4, i]]
            x1 = (cx - 0.5 * bw - pad_x) / scale
            y1 = (cy - 0.5 * bh - pad_y) / scale
            x2 = (cx + 0.5 * bw - pad_x) / scale
            y2 = (cy + 0.5 * bh - pad_y) / scale
            label = self.labels[cls] if cls < len(self.labels) else "cls%d" % cls
            dets.append({"classId": cls, "label": label, "confidence": round(conf, 4),
                         "box": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)]})
        # 逐类别 NMS：按置信度降序贪心，同类别且 IoU > iou_th 抑制（等价于 APK 排序后贪心）
        dets.sort(key=lambda d: -d["confidence"])
        final = []
        for d in dets:
            ok = True
            for k in final:
                if k["classId"] == d["classId"] and iou(k["box"], d["box"]) > iou_th:
                    ok = False
                    break
            if ok:
                final.append(d)
        return final


def to_detection(d):
    from carout.types import Detection
    b = d["box"]
    return Detection(d["label"], b[0], b[1], b[2], b[3], d["confidence"], d["classId"])