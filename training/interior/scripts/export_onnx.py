"""Export a trained Ultralytics model to ONNX and record provenance."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_onnx(path: Path) -> dict:
    try:
        import onnx
        model = onnx.load(str(path))
        dims = lambda value: [d.dim_value if d.dim_value else d.dim_param for d in value.type.tensor_type.shape.dim]
        return {
            "ir_version": model.ir_version,
            "opset_import": [op.version for op in model.opset_import],
            "inputs": [{"name": value.name, "shape": dims(value)} for value in model.graph.input],
            "outputs": [{"name": value.name, "shape": dims(value)} for value in model.graph.output],
        }
    except Exception as exc:
        return {"inspection_error": repr(exc)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True, help="trained .pt weights")
    parser.add_argument("--output", type=Path, default=Path("runs/onnx"))
    parser.add_argument("--imgsz", type=int, default=320)
    parser.add_argument("--opset", type=int, default=17)
    parser.add_argument("--simplify", action="store_true")
    parser.add_argument("--dynamic", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    weights = args.weights.resolve()
    output_dir = args.output.resolve()
    record = {
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "weights": str(weights),
        "output_dir": str(output_dir),
        "format": "onnx",
        "imgsz": args.imgsz,
        "opset": args.opset,
        "simplify": args.simplify,
        "dynamic": args.dynamic,
    }
    print(json.dumps(record, ensure_ascii=False, indent=2))
    if args.dry_run:
        print("DRY_RUN_ONLY")
        return 0
    if not weights.is_file():
        raise FileNotFoundError(weights)
    from ultralytics import YOLO
    model = YOLO(str(weights))
    exported = model.export(
        format="onnx",
        imgsz=args.imgsz,
        opset=args.opset,
        simplify=args.simplify,
        dynamic=args.dynamic,
    )
    exported_path = Path(str(exported)).resolve()
    if not exported_path.is_file():
        raise FileNotFoundError(f"Ultralytics returned no ONNX file: {exported_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / exported_path.name
    if exported_path != target:
        shutil.copy2(exported_path, target)
    record["source_export_path"] = str(exported_path)
    record["onnx_path"] = str(target)
    record["sha256"] = sha256(target)
    record["onnx"] = inspect_onnx(target)
    metadata_path = output_dir / f"{target.stem}.export.json"
    metadata_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"ONNX={target}")
    print(f"METADATA={metadata_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
