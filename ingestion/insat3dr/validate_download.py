"""Validate downloaded INSAT-3DR HDF granules and write a JSONL manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
HDF_SUFFIXES = {".h5", ".hdf", ".hdf5"}
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def load_settings() -> tuple[dict[str, Any], dict[str, Any]]:
    documents = []
    for name in ("sources.yaml", "insat3dr.yaml"):
        path = PROJECT_ROOT / "config" / name
        if not path.is_file():
            raise FileNotFoundError(f"Required configuration file not found: {path}")
        with path.open(encoding="utf-8") as stream:
            documents.append(yaml.safe_load(stream) or {})
    settings = next(
        (item for item in documents if "acquisition" in item or "dataset_id" in item), None
    )
    registry = next((item for item in documents if "sources" in item), {})
    if settings is None:
        raise ValueError("Neither YAML config contains INSAT-3DR acquisition settings.")
    return settings, registry


def resolve_project_path(value: str | Path) -> Path:
    text = str(value)
    path = Path(text)
    if path.is_absolute() and path.exists():
        return path
    if text.startswith("/data/"):
        return PROJECT_ROOT / "data" / text.removeprefix("/data/")
    if text.startswith("/app/"):
        return PROJECT_ROOT / text.removeprefix("/app/")
    return path if path.is_absolute() else PROJECT_ROOT / path


def get_dataset_id(settings: dict[str, Any], registry: dict[str, Any]) -> str:
    value = settings.get("dataset_id") or (
        registry.get("sources", {})
        .get("insat3dr", {})
        .get("dataset", {})
        .get("dataset_id")
    )
    if not value:
        raise ValueError("Missing INSAT-3DR dataset_id in YAML configuration.")
    return str(value)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def acquisition_date(filename: str) -> str | None:
    iso_date = re.search(r"(?<!\d)(20\d{2})[-_]?([01]\d)[-_]?([0-3]\d)(?!\d)", filename)
    if iso_date:
        try:
            return datetime.strptime("".join(iso_date.groups()), "%Y%m%d").date().isoformat()
        except ValueError:
            return None
    mosdac_date = re.search(r"(?<!\d)([0-3]\d)(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)(20\d{2})(?!\d)", filename.upper())
    if mosdac_date:
        try:
            return datetime.strptime("".join(mosdac_date.groups()), "%d%b%Y").date().isoformat()
        except ValueError:
            return None
    return None


def check_hdf(path: Path, required_datasets: list[str]) -> list[str]:
    try:
        import h5py
    except ImportError as exc:
        raise RuntimeError("HDF validation requires h5py; install ingestion/insat3dr/requirements.txt") from exc

    errors: list[str] = []
    try:
        if not h5py.is_hdf5(path):
            return ["file is not a readable HDF5 file"]
        with h5py.File(path, "r") as hdf:
            for dataset in required_datasets:
                if dataset not in hdf:
                    errors.append(f"required HDF dataset missing: {dataset}")
    except (OSError, ValueError) as exc:
        errors.append(f"HDF read failed: {exc}")
    return errors


def validate_file(path: Path, settings: dict[str, Any], dataset_id: str) -> dict[str, Any]:
    validation = settings.get("validation", {})
    checks: list[str] = []
    size_bytes = path.stat().st_size if path.exists() else None

    if validation.get("check_file_exists", True) and not path.is_file():
        checks.append("file does not exist")
    if validation.get("reject_empty_files", True) and size_bytes == 0:
        checks.append("file is empty")
    if validation.get("check_file_size", True) and size_bytes is not None and size_bytes <= 0:
        checks.append("file size is not positive")
    if validation.get("check_hdf_readable", True) and path.is_file() and size_bytes:
        checks.extend(check_hdf(path, validation.get("expected_hdf_datasets", [])))

    checksum = sha256_file(path) if validation.get("calculate_sha256", True) and path.is_file() else None
    try:
        file_location = path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        file_location = str(path.resolve())

    return {
        "source_name": "MOSDAC",
        "dataset_id": dataset_id,
        "acquisition_date": acquisition_date(path.name),
        "granule_id": path.stem,
        "original_filename": path.name,
        "file_path": file_location,
        "file_size_bytes": size_bytes,
        "checksum_sha256": checksum,
        "download_timestamp_utc": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        "processing_version": "1",
        "validation_passed": not checks,
        "validation_errors": checks,
    }


def write_manifest(records: list[dict[str, Any]], manifest_dir: Path) -> Path:
    manifest_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    manifest = manifest_dir / f"insat3dr_aod_{timestamp}.jsonl"
    temporary = manifest.with_suffix(manifest.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
    temporary.replace(manifest)
    return manifest


def run() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-dir", help="Override the configured bronze directory")
    parser.add_argument("--manifest-dir", help="Override the configured manifest directory")
    parser.add_argument("--skip-db", action="store_true", help="Write the local manifest without PostgreSQL")
    args = parser.parse_args()

    settings, registry = load_settings()
    dataset_id = get_dataset_id(settings, registry)
    storage = settings.get("storage", {})
    download_dir = resolve_project_path(
        args.download_dir or storage.get("bronze", {}).get("path", "data/bronze/insat3dr/aod")
    )
    manifest_dir = resolve_project_path(
        args.manifest_dir or storage.get("manifests", {}).get("path", "manifests/insat3dr")
    )
    if not download_dir.is_dir():
        raise FileNotFoundError(f"Download directory does not exist: {download_dir}")

    files = sorted(
        path for path in download_dir.rglob("*") if path.is_file() and path.suffix.lower() in HDF_SUFFIXES
    )
    records = [validate_file(path, settings, dataset_id) for path in files]
    manifest = write_manifest(records, manifest_dir)
    failures = [record for record in records if not record["validation_passed"]]
    database_ok = True
    if not args.skip_db:
        try:
            from ingestion.insat3dr.metadata import record_granule_metadata

            stored = record_granule_metadata(records)
            print(f"Stored metadata for {stored} granule(s) in PostgreSQL.")
        except Exception as exc:
            database_ok = False
            print(
                f"PostgreSQL metadata write failed ({type(exc).__name__}); "
                f"the local manifest is available at {manifest}.",
                file=sys.stderr,
            )

    print(f"Validated {len(records)} HDF file(s); {len(failures)} failed.")
    print(f"Manifest: {manifest}")
    if failures and settings.get("validation", {}).get("retain_failed_download_logs", True):
        logs_dir = resolve_project_path(settings.get("storage", {}).get("logs", {}).get("path", "logs/insat3dr"))
        logs_dir.mkdir(parents=True, exist_ok=True)
        failed_log = logs_dir / f"validation_failures_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
        failed_log.write_text(json.dumps(failures, indent=2), encoding="utf-8")
        print(f"Failure details: {failed_log}")
    return 1 if failures or not database_ok else 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except (FileNotFoundError, ValueError, RuntimeError, yaml.YAMLError) as exc:
        print(f"Validation setup failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
