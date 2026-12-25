"""Reproduce the synthetic smoke test. Python 3.10+, OpenCV 4.13, NumPy, Pillow."""
import argparse
import csv
import hashlib
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ANDROID = Path(__file__).resolve().parent.parent
SAMPLES = ANDROID / "samples"
sys.path.insert(0, str(ANDROID.parents[2] / "training/exterior/code"))
from carout import AdasMonitorV30
from carout.helmet import HelmetCycle, decide_helmet
from carout.types import Detection


def read_models():
    labels = {}
    with (ANDROID / "classes.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            labels.setdefault(row["模型"], []).append(row["标签名"])
    nets = {}
    for line in (ANDROID / "SHA256SUMS").read_text().splitlines():
        sha, file = line.split()
        buf = (ANDROID.parent / file).read_bytes()
        if hashlib.sha256(buf).hexdigest() != sha:
            raise ValueError("Unexpected model bytes: " + file)
        nets[Path(file).stem] = cv2.dnn.readNetFromONNX(np.frombuffer(buf, np.uint8))
    return nets, labels


def detect(net, labels, image):
    # The distributed test frames are square. No padding is needed.
    width, height = image.size
    if width != height:
        raise ValueError("Expected the original square test frames")
    scaled = image.resize((320, 320), Image.Resampling.BILINEAR)
    pixels = np.asarray(scaled, dtype=np.float32) / 255
    net.setInput(np.ascontiguousarray(pixels.transpose(2, 0, 1)[None]), "images")
    pred = net.forward("output0")[0].T
    if pred.shape != (2100, 4 + len(labels)) or not np.isfinite(pred).all():
        raise ValueError("Unexpected ONNX output")
    scores = pred[:, 4:].max(axis=1)
    ids = pred[:, 4:].argmax(axis=1)
    xywh = pred[:, :4].copy()
    xywh[:, :2] -= xywh[:, 2:] * 0.5
    xywh *= width / 320
    keep = cv2.dnn.NMSBoxesBatched(xywh.tolist(), scores.tolist(), ids.tolist(),
                                   float(np.nextafter(np.float32(.30), np.float32(0))), .45)
    boxes = []
    for i in keep:
        x, y, w, h = xywh[i]
        boxes.append(Detection(labels[ids[i]], float(x), float(y), float(x+w),
                               float(y+h), float(scores[i]), int(ids[i])))
    return boxes


def pack(boxes):
    return "|".join(":".join([b.label, *(format(v, ".9g") for v in
                     (b.confidence, b.x1, b.y1, b.x2, b.y2))]) for b in boxes)


def stills(out, infer):
    with (out / "images.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["image", "road_user11", "road_hazard11", "helmet11"])
        for path in sorted(SAMPLES.glob("*.png")):
            with Image.open(path) as im:
                ds = infer(im.convert("RGB"))
            writer.writerow([path.name, *[" | ".join(f"{d.label} {d.confidence:.3f}"
                                                     for d in group) for group in ds]])


def video(out, infer):
    road = AdasMonitorV30()
    gate = HelmetCycle("generated-replay")
    cap = cv2.VideoCapture(str(SAMPLES / "replay.mp4"))
    if not cap.isOpened() or abs(cap.get(cv2.CAP_PROP_FPS)-10) > 0.01:
        raise RuntimeError("Expected the 10 fps test video")
    count = 0
    with (out / "replay.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["ms", "size", "users", "hazards", "hats", "events", "fixedHelmet"])
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            ms = 100 * count
            count += 1
            if ms % 500:
                continue
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            users, hazards, hats = infer(image)
            events = road.events_by_model(users, hazards, *image.size, ms)
            gate.add(count, decide_helmet(hats, image.size))
            state = gate.stable_result()[0] or "UNKNOWN"
            changes = "|".join(f"{e['eventId']}:{e['state']}:{e['level']}" for e in events)
            writer.writerow([ms, image.width, pack(users), pack(hazards), pack(hats), changes, state])
    cap.release()
    if count != 480:
        raise RuntimeError(f"Expected 480 video frames, read {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Output directory for two CSVs")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    cv2.setNumThreads(2)
    nets, labels = read_models()

    def infer(image):
        return [detect(nets[name], labels[name], image)
                for name in ("road_user11", "road_hazard11", "helmet11")]

    stills(args.out, infer)
    video(args.out, infer)
    print(f"OpenCV {cv2.__version__}: wrote images.csv and replay.csv to {args.out}")
