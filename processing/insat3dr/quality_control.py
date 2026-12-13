"""Run structural and data-presence checks on downloaded INSAT-3DR AOD HDF5 files."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import yaml

try:
    from .inspect_hdf import HDF_SUFFIXES, bronze_directory
except ImportError:  # Supports direct execution as ``python quality_control.py``.
    from inspect_hdf import HDF_SUFFIXES, bronze_directory


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def load_settings() -> dict[str, Any]:
    path = PROJECT_ROOT / "config" / "sources.yaml"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream) or {}


def required_dataset_names(settings: dict[str, Any], cli_names: list[str]) -> list[str]:
    configured = settings.get("validation", {}).get("expected_hdf_datasets", [])
    names = [str(name) for name in configured]
    output_variable = settings.get("processing", {}).get("aod_dataset") or settings.get(
        "processing", {}
    ).get("output_variable", "AOD")
    if output_variable:
        names.append(str(output_variable))
    names.extend(cli_names)
    return list(dict.fromkeys(names))


def dataset_index(hdf: h5py.File) -> dict[str, str]:
    found: dict[str, str] = {}

    def collect(path: str, obj: h5py.Group | h5py.Dataset) -> None:
        if isinstance(obj, h5py.Dataset):
            found[path.casefold()] = path
            found[path.rsplit("/", 1)[-1].casefold()] = path

    hdf.visititems(collect)
    return found


def valid_value_summary(dataset: h5py.Dataset) -> dict[str, int | float | None]:
    """Count finite, non-fill values without imposing a scientific range."""
    values = np.asarray(dataset[()])
    total = int(values.size)
    if not total:
        return {"total_values": 0, "valid_values": 0, "valid_min": None, "valid_max": None}

    if np.issubdtype(values.dtype, np.number):
        valid = np.isfinite(values)
        fill_values = [dataset.attrs.get("_FillValue"), dataset.attrs.get("missing_value")]
        for fill_value in fill_values:
            if fill_value is not None:
                for scalar in np.asarray(fill_value).reshape(-1):
                    try:
                        valid &= values != scalar
                    except (TypeError, ValueError):
                        pass
        valid_values = values[valid]
        minimum = float(np.min(valid_values)) if valid_values.size else None
        maximum = float(np.max(valid_values)) if valid_values.size else None
        return {
            "total_values": total,
            "valid_values": int(valid_values.size),
            "valid_min": minimum,
            "valid_max": maximum,
        }

    return {"total_values": total, "valid_values": total, "valid_min": None, "valid_max": None}


def check_file(path: Path, required: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "file": str(path.resolve()),
        "file_size_bytes": path.stat().st_size if path.is_file() else None,
        "passed": False,
        "errors": [],
        "warnings": [],
        "datasets": {},
    }
    errors: list[str] = result["errors"]
    warnings: list[str] = result["warnings"]
    if not path.is_file():
        errors.append("file does not exist")
        return result
    if path.stat().st_size <= 0:
        errors.append("file is empty")
        return result
    if not h5py.is_hdf5(path):
        errors.append("file is not readable HDF5")
        return result

    try:
        with h5py.File(path, "r") as hdf:
            index = dataset_index(hdf)
            resolved: dict[str, str] = {}
            for requested in required:
                dataset_path = index.get(requested.strip("/").casefold())
                if dataset_path is None:
                    errors.append(f"required dataset not found: {requested}")
                    continue
                resolved[requested] = dataset_path
                dataset = hdf[dataset_path]
                if dataset.size == 0:
                    errors.append(f"required dataset is empty: {dataset_path}")
                if not np.issubdtype(dataset.dtype, np.number):
                    errors.append(f"required dataset is not numeric: {dataset_path} ({dataset.dtype})")

            aod_path = resolved.get(
                str(settings_aod_name(required)).casefold(),
                index.get(str(settings_aod_name(required)).casefold()),
            )
            if aod_path:
                aod = hdf[aod_path]
                summary = valid_value_summary(aod)
                result["datasets"][aod_path] = {
                    "shape": list(aod.shape),
                    "dtype": str(aod.dtype),
                    **summary,
                }
                if summary["valid_values"] == 0:
                    errors.append(f"AOD dataset contains no finite, non-fill values: {aod_path}")

                latitude = index.get("latitude")
                longitude = index.get("longitude")
                if latitude and longitude and aod.ndim == 2:
                    lat_size = hdf[latitude].size
                    lon_size = hdf[longitude].size
                    expected_shapes = {(lat_size, lon_size), (lon_size, lat_size)}
                    if tuple(aod.shape) not in expected_shapes:
                        errors.append(
                            f"AOD shape {tuple(aod.shape)} does not match latitude/longitude "
                            f"dimension lengths ({lat_size}, {lon_size})"
                        )
                elif not latitude or not longitude:
                    warnings.append("Latitude/Longitude datasets were not both found; geolocation was not checked")

            quality_datasets = [
                dataset_path for key, dataset_path in index.items()
                if key.rsplit("/", 1)[-1].startswith(("qa", "quality", "flag", "mask"))
            ]
            result["quality_flag_datasets"] = sorted(set(quality_datasets))
            result["note"] = "Quality flag values are reported by name only; no undocumented bit rules were applied."
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(f"HDF read error: {exc}")

    result["passed"] = not errors
    return result


def settings_aod_name(required: list[str]) -> str:
    return next((name for name in required if name.casefold() == "aod"), "AOD")


def resolve_logs_path(settings: dict[str, Any]) -> Path:
    configured = Path(settings.get("storage", {}).get("logs", {}).get("path", "logs/insat3dr"))
    if configured.is_absolute() and configured.exists():
        return configured
    if str(configured).startswith("/app/"):
        return PROJECT_ROOT / str(configured).removeprefix("/app/")
    return configured if configured.is_absolute() else PROJECT_ROOT / configured


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="HDF files; defaults to bronze recursively")
    parser.add_argument("--required-dataset", action="append", default=[], help="Additional dataset path/name")
    parser.add_argument("--report", type=Path, help="Write the JSON report to this file")
    parser.add_argument("--skip-db", action="store_true", help="Write the local report without PostgreSQL")
    args = parser.parse_args()

    settings = load_settings()
    required = required_dataset_names(settings, args.required_dataset)
    files = args.files or sorted(
        path for path in bronze_directory().rglob("*")
        if path.is_file() and path.suffix.lower() in HDF_SUFFIXES
    )
    if not files:
        print("No HDF files found. Pass file paths or download files into the bronze directory.", file=sys.stderr)
        return 1

    results = [check_file(path, required) for path in files]
    report = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "required_datasets": required,
        "passed": all(item["passed"] for item in results),
        "files_checked": len(results),
        "files_failed": sum(not item["passed"] for item in results),
        "results": results,
    }
    report_path = args.report
    if report_path is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        report_path = resolve_logs_path(settings) / f"quality_control_{stamp}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    database_ok = True
    if not args.skip_db:
        try:
            from ingestion.insat3dr.metadata import record_granule_metadata
            from ingestion.insat3dr.validate_download import acquisition_date, sha256_file

            metadata_rows = []
            for item in results:
                source = Path(item["file"])
                try:
                    relative_path = source.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
                except ValueError:
                    relative_path = str(source.resolve())
                metadata_rows.append({
                    "source_name": "MOSDAC",
                    "dataset_id": str(settings.get("dataset_id", "3DIMG_L2G_AOD")),
                    "granule_id": source.stem,
                    "original_filename": source.name,
                    "acquisition_date": acquisition_date(source.name),
                    "file_path": relative_path,
                    "file_size_bytes": item.get("file_size_bytes"),
                    "checksum_sha256": sha256_file(source) if source.is_file() else None,
                    "download_timestamp_utc": datetime.fromtimestamp(
                        source.stat().st_mtime, timezone.utc
                    ).isoformat() if source.is_file() else None,
                    "validation_passed": item["passed"],
                    "validation_errors": item["errors"],
                    "processing_version": "1",
                    "metadata": {"quality_control": item},
                })
            stored = record_granule_metadata(metadata_rows)
            print(f"Stored QC metadata for {stored} granule(s) in PostgreSQL.")
        except Exception as exc:
            database_ok = False
            print(
                f"PostgreSQL metadata write failed ({type(exc).__name__}); "
                f"the local report is available at {report_path}.",
                file=sys.stderr,
            )
    print(f"Quality control: {report['files_checked']} file(s), {report['files_failed']} failed.")
    print(f"Report: {report_path}")
    return 0 if report["passed"] and database_ok else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"Quality control failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
