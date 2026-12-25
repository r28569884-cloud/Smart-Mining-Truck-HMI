"""YOLO11 训练脚本（头盔 / 矿道路侧目标通用）。

用法示例（在 D:\\adaconda\\envs\\torch_env_soft 环境中）：
  python training/train_yolo11.py --data <split目录>/data.yaml --model yolo11n.pt \
      --epochs 100 --imgsz 320 --batch 16 --device 0 --project runs --name helmet_yolo11

说明：
  * 任务书提到“任务图要求 .pth”，Ultralytics 原生权重为 .pt；不要直接改后缀冒充 .pth，
    交付时保留 best.pt 并向老师/组长确认 .pth 的具体要求（见 06_文档/待验证项与协作清单.md）。
  * 训练结束自动用 best.pt 跑一次 val，并把版本、耗时、指标写入 <save_dir>/train_record.json。
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import time
from datetime import datetime


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="data.yaml 路径（由 split_dataset.py 生成或自行准备）")
    ap.add_argument("--model", default="yolo11n.pt", help="yolo11n.pt / yolo11s.pt / 已训练权重路径")
    ap.add_argument("--epochs", type=int, default=100)
    ap.add_argument("--imgsz", type=int, default=320)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--device", default="0", help="GPU 编号，如 0；CPU 用 cpu")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--patience", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--close-mosaic", type=int, default=10)
    ap.add_argument("--cos-lr", action="store_true", default=True)
    ap.add_argument("--no-cos-lr", dest="cos_lr", action="store_false")
    ap.add_argument("--project", default="runs")
    ap.add_argument("--name", default="yolo11")
    ap.add_argument("--exist-ok", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.data):
        raise SystemExit("data.yaml 不存在：%s" % args.data)
    import torch
    import ultralytics
    from ultralytics import YOLO

    print("[env] python=%s torch=%s ultralytics=%s cuda=%s gpu=%s" % (
        platform.python_version(), torch.__version__, ultralytics.__version__,
        torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"))

    model = YOLO(args.model)
    t0 = time.time()
    model.train(data=args.data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
                device=args.device, workers=args.workers, patience=args.patience, seed=args.seed,
                deterministic=True, close_mosaic=args.close_mosaic, cos_lr=args.cos_lr,
                project=args.project, name=args.name, exist_ok=args.exist_ok, plots=True, verbose=True)
    train_seconds = round(time.time() - t0, 1)

    trainer = model.trainer
    save_dir = str(trainer.save_dir)
    best = str(getattr(trainer, "best", os.path.join(save_dir, "weights", "best.pt")))
    last = str(getattr(trainer, "last", os.path.join(save_dir, "weights", "last.pt")))
    metrics = {}
    try:
        if os.path.isfile(best):
            val = YOLO(best).val(data=args.data, imgsz=args.imgsz, batch=args.batch, device=args.device,
                                project=args.project, name=args.name + "_val", exist_ok=True, verbose=False, plots=True)
            metrics = dict(getattr(val, "results_dict", {}) or {})
            val_save = str(val.save_dir) if hasattr(val, "save_dir") else None
        else:
            val_save = None
    except Exception as e:  # 不让评估异常覆盖训练产物
        metrics = {"valError": "%s: %s" % (type(e).__name__, e)}
        val_save = None

    record = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "args": vars(args),
        "python": platform.python_version(), "torch": torch.__version__, "ultralytics": ultralytics.__version__,
        "cuda": bool(torch.cuda.is_available()),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "trainSeconds": train_seconds,
        "saveDir": save_dir, "best": best, "last": last, "valDir": val_save,
        "valMetrics": {k: (float(v) if isinstance(v, (int, float)) else str(v)) for k, v in metrics.items()},
        "dataset": os.path.abspath(args.data),
    }
    with open(os.path.join(save_dir, "train_record.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    print("[done] saveDir=%s best=%s trainSeconds=%s" % (save_dir, best, train_seconds))
    print("[val] ", json.dumps(record["valMetrics"], ensure_ascii=False))


if __name__ == "__main__":
    main()