"""Inventory the groups, datasets, dimensions, and attributes in INSAT HDF5 files."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import h5py
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
HDF_SUFFIXES = {".h5", ".hdf", ".hdf5"}


def json_value(value: Any) -> Any:
    """Convert HDF5 and NumPy attribute values into JSON-compatible values."""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if hasattr(value, "tolist"):
        return json_value(value.tolist())
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def attributes(obj: h5py.Group | h5py.Dataset) -> dict[str, Any]:
    return {str(name): json_value(value) for name, value in obj.attrs.items()}


def inspect_file(path: Path) -> dict[str, Any]:
    """Read HDF structure and metadata without loading complete raster arrays."""
    if not path.is_file():
        raise FileNotFoundError(path)
    if not h5py.is_hdf5(path):
        raise ValueError(f"Not an HDF5 file: {path}")

    datasets: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    with h5py.File(path, "r") as hdf:
        def collect(name: str, obj: h5py.Group | h5py.Dataset) -> None:
            if isinstance(obj, h5py.Group):
                groups.append({"path": name or "/", "attributes": attributes(obj)})
                return

            dimensions = []
            for axis in range(obj.ndim):
                try:
                    attached_scales = [scale.name for _, scale in obj.dims[axis].items()]
                except (AttributeError, KeyError, RuntimeError, TypeError):
                    attached_scales = []
                dimensions.append({
                    "axis": axis,
                    "length": int(obj.shape[axis]),
                    "label": obj.dims[axis].label or None,
                    "scales": attached_scales,
                })

            datasets.append({
                "path": name,
                "shape": list(obj.shape),
                "dtype": str(obj.dtype),
                "size": int(obj.size),
                "chunks": list(obj.chunks) if obj.chunks else None,
                "compression": obj.compression,
                "dimensions": dimensions,
                "attributes": attributes(obj),
            })

        hdf.visititems(collect)
        return {
            "file": str(path.resolve()),
            "file_size_bytes": path.stat().st_size,
            "inspected_at_utc": datetime.now(timezone.utc).isoformat(),
            "root_attributes": attributes(hdf),
            "groups": groups,
            "datasets": datasets,
        }


def bronze_directory() -> Path:
    config_path = PROJECT_ROOT / "config" / "sources.yaml"
    if not config_path.is_file():
        return PROJECT_ROOT / "data" / "bronze" / "insat3dr" / "aod"
    with config_path.open(encoding="utf-8") as stream:
        settings = yaml.safe_load(stream) or {}
    configured = Path(settings.get("storage", {}).get(
        "bronze", {}
    ).get("path", "data/bronze/insat3dr/aod"))
    if configured.is_absolute() and configured.exists():
        return configured
    if str(configured).startswith("/data/"):
        return PROJECT_ROOT / "data" / str(configured).removeprefix("/data/")
    return configured if configured.is_absolute() else PROJECT_ROOT / configured


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="HDF files; defaults to bronze recursively")
    parser.add_argument("--output", type=Path, help="Write the JSON inventory to this file")
    args = parser.parse_args()

    files = args.files or sorted(
        path for path in bronze_directory().rglob("*")
        if path.is_file() and path.suffix.lower() in HDF_SUFFIXES
    )
    if not files:
        print("No HDF files found. Pass file paths or place downloads in the bronze directory.", file=sys.stderr)
        return 1

    result = [inspect_file(path) for path in files]
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
        print(f"Wrote HDF inventory for {len(result)} file(s) to {args.output}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"HDF inspection failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
