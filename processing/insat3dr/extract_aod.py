"""Extract the documented L2G AOD grid into a georeferenced NetCDF file."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import xarray as xr
import yaml

try:
    from .inspect_hdf import HDF_SUFFIXES, bronze_directory
    from .quality_control import check_file, required_dataset_names
except ImportError:  # Supports direct execution as ``python extract_aod.py``.
    from inspect_hdf import HDF_SUFFIXES, bronze_directory
    from quality_control import check_file, required_dataset_names


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
HDF_INTERNAL_ATTRIBUTES = {"DIMENSION_LIST", "REFERENCE_LIST", "CLASS", "NAME", "DIMENSION_LABELS"}


def load_settings() -> dict[str, Any]:
    path = PROJECT_ROOT / "config" / "sources.yaml"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream) or {}


def resolve_path(value: str | Path, fallback: str) -> Path:
    text = str(value or fallback)
    path = Path(text)
    if path.is_absolute() and path.exists():
        return path
    if text.startswith("/data/"):
        return PROJECT_ROOT / "data" / text.removeprefix("/data/")
    if text.startswith("/app/"):
        return PROJECT_ROOT / text.removeprefix("/app/")
    return path if path.is_absolute() else PROJECT_ROOT / path


def dataset_index(hdf: h5py.File) -> dict[str, str]:
    found: dict[str, str] = {}

    def collect(path: str, obj: h5py.Group | h5py.Dataset) -> None:
        if isinstance(obj, h5py.Dataset):
            found[path.casefold()] = path
            found[path.rsplit("/", 1)[-1].casefold()] = path

    hdf.visititems(collect)
    return found


def find_dataset(index: dict[str, str], requested: str) -> str:
    key = requested.strip("/").casefold()
    if key in index:
        return index[key]
    matches = sorted({path for path in index.values() if path.rsplit("/", 1)[-1].casefold() == key})
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"Dataset name {requested!r} is ambiguous: {matches}")
    raise KeyError(f"Dataset {requested!r} not found. Available: {sorted(set(index.values()))}")


def netcdf_attribute(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (str, int, float, np.number)):
        return value
    return str(value)


def dataset_attributes(dataset: h5py.Dataset) -> dict[str, Any]:
    return {
        str(name): netcdf_attribute(value)
        for name, value in dataset.attrs.items()
        if name not in HDF_INTERNAL_ATTRIBUTES and name != "_FillValue"
    }


def coordinates_for(
    aod_dataset: h5py.Dataset,
    index: dict[str, str],
    latitude_name: str,
    longitude_name: str,
) -> tuple[dict[str, tuple[str, np.ndarray, dict[str, Any]]], tuple[str, ...]]:
    lat_path = find_dataset(index, latitude_name)
    lon_path = find_dataset(index, longitude_name)
    with h5py.File(aod_dataset.file.filename, "r") as hdf:
        lat_ds = hdf[lat_path]
        lon_ds = hdf[lon_path]
        latitude = np.asarray(lat_ds[()])
        longitude = np.asarray(lon_ds[()])
        if latitude.ndim != 1 or longitude.ndim != 1:
            raise ValueError("L2G Latitude and Longitude coordinate datasets must be one-dimensional.")

        latitude_axis: int | None = None
        longitude_axis: int | None = None
        for axis in range(aod_dataset.ndim):
            try:
                scales = list(aod_dataset.dims[axis].items())
            except (AttributeError, KeyError, RuntimeError, TypeError):
                scales = []
            for _, scale in scales:
                leaf = scale.name.rsplit("/", 1)[-1].casefold()
                if leaf == latitude_name.rsplit("/", 1)[-1].casefold():
                    latitude_axis = axis
                if leaf == longitude_name.rsplit("/", 1)[-1].casefold():
                    longitude_axis = axis

        if latitude_axis is None or longitude_axis is None:
            shape = tuple(aod_dataset.shape)
            direct = len(shape) == 2 and shape == (latitude.size, longitude.size)
            reverse = len(shape) == 2 and shape == (longitude.size, latitude.size)
            if direct and reverse:
                raise ValueError(
                    "AOD grid is square and dimension scales are not attached, so latitude/longitude "
                    "axis order is ambiguous. Inspect the HDF dimensions before extracting."
                )
            if direct:
                latitude_axis, longitude_axis = 0, 1
            elif reverse:
                latitude_axis, longitude_axis = 1, 0
            else:
                raise ValueError(
                    f"AOD shape {aod_dataset.shape} does not match coordinate lengths "
                    f"({latitude.size}, {longitude.size})."
                )

        if latitude_axis == longitude_axis:
            raise ValueError("Latitude and Longitude scales refer to the same AOD dimension.")
        if aod_dataset.shape[latitude_axis] != latitude.size or aod_dataset.shape[longitude_axis] != longitude.size:
            raise ValueError("Attached coordinate scale lengths do not match the AOD grid dimensions.")

        dimensions = [f"dim_{axis}" for axis in range(aod_dataset.ndim)]
        dimensions[latitude_axis] = "latitude"
        dimensions[longitude_axis] = "longitude"
        coords = {
            "latitude": ("latitude", latitude, dataset_attributes(lat_ds)),
            "longitude": ("longitude", longitude, dataset_attributes(lon_ds)),
        }
        coords["latitude"][2].setdefault("standard_name", "latitude")
        coords["latitude"][2].setdefault("units", "degrees_north")
        coords["longitude"][2].setdefault("standard_name", "longitude")
        coords["longitude"][2].setdefault("units", "degrees_east")
        return coords, tuple(dimensions)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def extract_file(
    source: Path,
    output: Path,
    dataset_name: str,
    latitude_name: str,
    longitude_name: str,
    include_datasets: list[str],
    without_coordinates: bool,
    dataset_id: str,
) -> None:
    with h5py.File(source, "r") as hdf:
        index = dataset_index(hdf)
        aod_path = find_dataset(index, dataset_name)
        aod = hdf[aod_path]
        if not np.issubdtype(aod.dtype, np.number):
            raise ValueError(f"AOD dataset is not numeric: {aod_path} ({aod.dtype})")
        aod_values = np.asarray(aod[()])
        if aod_values.ndim == 0:
            raise ValueError(f"AOD dataset has no grid dimensions: {aod_path}")

        if without_coordinates:
            dims = tuple(f"dim_{axis}" for axis in range(aod_values.ndim))
            coords = {}
        else:
            coords, dims = coordinates_for(aod, index, latitude_name, longitude_name)

        variables: dict[str, Any] = {
            "AOD": (dims, aod_values, dataset_attributes(aod))
        }
        fill_value = aod.attrs.get("_FillValue", aod.attrs.get("missing_value"))
        variable_encoding: dict[str, dict[str, Any]] = {}
        if fill_value is not None:
            scalar_fill = np.asarray(fill_value).reshape(-1)[0]
            variable_encoding["AOD"] = {"_FillValue": scalar_fill.item() if hasattr(scalar_fill, "item") else scalar_fill}

        for requested in include_datasets:
            dataset_path = find_dataset(index, requested)
            if dataset_path == aod_path:
                continue
            ancillary = hdf[dataset_path]
            safe_name = re.sub(r"[^A-Za-z0-9_]", "_", ancillary.name.rsplit("/", 1)[-1])
            if not safe_name or safe_name[0].isdigit():
                safe_name = f"ancillary_{safe_name}"
            if safe_name in variables:
                raise ValueError(f"Ancillary dataset name collision after sanitization: {safe_name}")
            if ancillary.shape != aod.shape:
                raise ValueError(
                    f"Ancillary dataset {dataset_path} shape {ancillary.shape} differs from AOD {aod.shape}."
                )
            variables[safe_name] = (dims, np.asarray(ancillary[()]), dataset_attributes(ancillary))

        attrs = {str(key): netcdf_attribute(value) for key, value in hdf.attrs.items()}
        attrs.update({
            "source_dataset_id": dataset_id,
            "source_file": source.name,
            "source_sha256": sha256(source),
            "extracted_at_utc": datetime.now(timezone.utc).isoformat(),
            "processing_note": "Raw HDF values preserved; scale/offset and QA bit rules were not applied.",
        })

    output_ds = xr.Dataset(data_vars=variables, coords=coords, attrs=attrs)
    output.parent.mkdir(parents=True, exist_ok=True)
    output_ds.to_netcdf(output, engine="h5netcdf", encoding=variable_encoding)
    output_ds.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="HDF files; defaults to bronze recursively")
    parser.add_argument("--output-dir", type=Path, help="Override configured silver output directory")
    parser.add_argument("--output-variable", help="Dataset name in HDF; defaults to configured AOD name")
    parser.add_argument("--latitude-dataset", default="Latitude", help="Latitude dimension-scale path/name")
    parser.add_argument("--longitude-dataset", default="Longitude", help="Longitude dimension-scale path/name")
    parser.add_argument("--include-dataset", action="append", default=[], help="Preserve an ancillary HDF dataset")
    parser.add_argument("--without-coordinates", action="store_true", help="Export array dimensions without geolocation")
    parser.add_argument("--force", action="store_true", help="Run even when processing.enabled is false")
    parser.add_argument("--skip-db", action="store_true", help="Write NetCDF outputs without PostgreSQL metadata")
    args = parser.parse_args()

    settings = load_settings()
    processing = settings.get("processing", {})
    if not processing.get("enabled", False) and not args.force:
        print("Processing is disabled in config/sources.yaml; enable it or pass --force.", file=sys.stderr)
        return 2

    dataset_name = args.output_variable or processing.get("aod_dataset") or processing.get("output_variable", "AOD")
    dataset_id = str(settings.get("dataset_id", "3DIMG_L2G_AOD"))
    output_dir = args.output_dir or resolve_path(
        settings.get("storage", {}).get("silver", {}).get("path"),
        "data/silver/insat3dr/aod",
    )
    files = args.files or sorted(
        path for path in bronze_directory().rglob("*")
        if path.is_file() and path.suffix.lower() in HDF_SUFFIXES
    )
    if not files:
        print("No HDF files found. Pass file paths or download files into the bronze directory.", file=sys.stderr)
        return 1

    required = required_dataset_names(settings, [])
    failures = 0
    for source in files:
        qc = check_file(source, required)
        if not qc["passed"]:
            failures += 1
            print(f"Skipping {source}: quality control failed: {'; '.join(qc['errors'])}", file=sys.stderr)
            continue
        output = output_dir / f"{source.stem}.nc"
        try:
            extract_file(
                source,
                output,
                str(dataset_name),
                args.latitude_dataset,
                args.longitude_dataset,
                args.include_dataset,
                args.without_coordinates,
                dataset_id,
            )
            if not args.skip_db:
                from ingestion.insat3dr.metadata import record_granule_metadata, record_processing_artifact
                from ingestion.insat3dr.validate_download import acquisition_date, sha256_file

                try:
                    source_relative = source.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
                except ValueError:
                    source_relative = str(source.resolve())
                try:
                    output_relative = output.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
                except ValueError:
                    output_relative = str(output.resolve())
                source_checksum = sha256_file(source)
                record_granule_metadata([{
                    "source_name": "MOSDAC",
                    "dataset_id": dataset_id,
                    "granule_id": source.stem,
                    "original_filename": source.name,
                    "acquisition_date": acquisition_date(source.name),
                    "file_path": source_relative,
                    "file_size_bytes": source.stat().st_size,
                    "checksum_sha256": source_checksum,
                    "download_timestamp_utc": datetime.fromtimestamp(
                        source.stat().st_mtime, timezone.utc
                    ).isoformat(),
                    "validation_passed": True,
                    "validation_errors": [],
                    "processing_version": "1",
                    "metadata": {"extraction_quality_control": qc},
                }])
                record_processing_artifact({
                    "dataset_id": dataset_id,
                    "granule_id": source.stem,
                    "artifact_type": "aod_netcdf",
                    "artifact_path": output_relative,
                    "artifact_format": "NetCDF",
                    "file_size_bytes": output.stat().st_size,
                    "checksum_sha256": sha256(output),
                    "output_variable": "AOD",
                    "processing_version": "1",
                    "metadata": {
                        "source_file": source_relative,
                        "source_checksum_sha256": source_checksum,
                    },
                })
            print(f"Extracted {source.name} -> {output}")
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            failures += 1
            print(f"Extraction failed for {source}: {exc}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"AOD extraction setup failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
