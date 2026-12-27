"""Train a YOLO detector and preserve reproducible run metadata.

This script does not alter the dataset. It delegates training to Ultralytics and
writes the command, environment versions and resulting run directory metadata.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path


def package_version(name: str) -> str | None:
    try:
        from importlib.metadata import version
        return version(name)
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("datasets/smok_phone_andsono/data.yaml"))
    parser.add_argument("--model", default="yolo11n.pt", help="Ultralytics model name or .pt path")
    parser.add_argument("--project", type=Path, default=Path("runs"))
    parser.add_argument("--name", default="smok_yolo11_baseline")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=320)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="0", help="0 for first GPU, cpu for CPU")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--patience", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cache", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="validate arguments and print the planned run")
    args = parser.parse_args()
    data = args.data.resolve()
    project = args.project.resolve()
    if not data.is_file():
        raise FileNotFoundError(f"data YAML not found: {data}")
    metadata = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "packages": {name: package_version(name) for name in ("torch", "torchvision", "torchaudio", "ultralytics")},
        "data": str(data),
        "model": args.model,
        "project": str(project),
        "name": args.name,
        "parameters": {
            "epochs": args.epochs,
            "imgsz": args.imgsz,
            "batch": args.batch,
            "device": args.device,
            "workers": args.workers,
            "patience": args.patience,
            "seed": args.seed,
            "cache": args.cache,
        },
    }
    try:
        import torch
        metadata["cuda"] = {
            "available": bool(torch.cuda.is_available()),
            "version": torch.version.cuda,
            "device_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        }
    except Exception as exc:
        metadata["cuda_error"] = repr(exc)
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    if args.dry_run:
        print("DRY_RUN_ONLY")
        return 0
    if str(args.device).lower() != "cpu" and not metadata.get("cuda", {}).get("available", False):
        raise RuntimeError("CUDA is unavailable. Fix the training environment or pass --device cpu explicitly.")
    from ultralytics import YOLO
    model = YOLO(args.model)
    results = model.train(
        data=str(data),
        project=str(project),
        name=args.name,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        patience=args.patience,
        seed=args.seed,
        cache=args.cache,
        pretrained=True,
        plots=True,
    )
    trainer_save_dir = getattr(getattr(model, "trainer", None), "save_dir", None)
    result_save_dir = getattr(results, "save_dir", None)
    save_dir = Path(trainer_save_dir or result_save_dir or (project / args.name)).resolve()
    save_dir.mkdir(parents=True, exist_ok=True)
    metadata["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    metadata["save_dir"] = str(save_dir)
    metadata["results_object"] = repr(results)
    (save_dir / "run_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"RUN_DIR={save_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
