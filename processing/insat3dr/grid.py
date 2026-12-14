"""Dimension-scale-aware coordinate mapping for INSAT L2G AOD grids."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import h5py
import numpy as np


def _index(hdf: h5py.File) -> dict[str, str]:
    found: dict[str, str] = {}
    def visit(name: str, obj: h5py.Group | h5py.Dataset) -> None:
        if isinstance(obj, h5py.Dataset):
            found[name.casefold()] = name
            found[name.rsplit("/", 1)[-1].casefold()] = name
    hdf.visititems(visit)
    return found


def _attrs(dataset: h5py.Dataset) -> dict[str, Any]:
    output = {}
    for key, value in dataset.attrs.items():
        if key in {"DIMENSION_LIST", "REFERENCE_LIST", "CLASS", "NAME", "DIMENSION_LABELS", "_FillValue"}:
            continue
        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="replace")
        elif isinstance(value, np.ndarray):
            value = value.tolist()
        elif isinstance(value, np.generic):
            value = value.item()
        output[str(key)] = value
    return output


def coordinates_for_grid(
    source: Path,
    aod_dataset: h5py.Dataset,
    index: dict[str, str],
    latitude_name: str = "Latitude",
    longitude_name: str = "Longitude",
    time_name: str = "time",
) -> tuple[dict[str, tuple[str, np.ndarray, dict[str, Any]]], tuple[str, ...]]:
    """Return coordinates/dimension names without guessing ambiguous axis order."""
    with h5py.File(source, "r") as hdf:
        def locate(requested: str) -> str:
            key = requested.strip("/").casefold()
            if key in index:
                return index[key]
            raise KeyError(f"Coordinate dataset {requested!r} not found in {source.name}")

        lat_path, lon_path = locate(latitude_name), locate(longitude_name)
        lat_ds, lon_ds = hdf[lat_path], hdf[lon_path]
        lat, lon = np.asarray(lat_ds[()]), np.asarray(lon_ds[()])
        if lat.ndim != 1 or lon.ndim != 1:
            raise ValueError("INSAT L2G latitude and longitude coordinates must be one-dimensional")

        axis_for: dict[str, int] = {}
        for axis in range(aod_dataset.ndim):
            try:
                scales = list(aod_dataset.dims[axis].items())
            except (AttributeError, KeyError, RuntimeError, TypeError):
                scales = []
            for _, scale in scales:
                leaf = scale.name.rsplit("/", 1)[-1].casefold()
                if leaf in {latitude_name.rsplit("/", 1)[-1].casefold(), "latitude", "lat"}:
                    axis_for["latitude"] = axis
                elif leaf in {longitude_name.rsplit("/", 1)[-1].casefold(), "longitude", "lon"}:
                    axis_for["longitude"] = axis
                elif leaf in {time_name.casefold(), "time"}:
                    axis_for["time"] = axis

        shape = tuple(aod_dataset.shape)
        if "latitude" not in axis_for or "longitude" not in axis_for:
            if len(shape) == 2:
                direct, reverse = shape == (lat.size, lon.size), shape == (lon.size, lat.size)
                if direct == reverse:
                    raise ValueError("Cannot unambiguously map AOD axes to latitude/longitude")
                axis_for.update({"latitude": 0 if direct else 1, "longitude": 1 if direct else 0})
            else:
                raise ValueError("3D+ AOD grid requires attached latitude/longitude dimension scales")

        if "time" not in axis_for:
            time_path = index.get(time_name.casefold()) or index.get("time")
            if time_path:
                time_ds = hdf[time_path]
                candidates = [i for i, n in enumerate(shape) if n == time_ds.size and i not in axis_for.values()]
                if len(candidates) == 1 and time_ds.ndim == 1:
                    axis_for["time"] = candidates[0]

        if len(set(axis_for.values())) != len(axis_for):
            raise ValueError(f"Multiple coordinates map to the same AOD axis: {axis_for}")
        for name, axis in axis_for.items():
            expected = {"latitude": lat.size, "longitude": lon.size}
            if name in expected and shape[axis] != expected[name]:
                raise ValueError(f"{name} coordinate length does not match AOD axis {axis}")

        dimensions = [f"dim_{i}" for i in range(aod_dataset.ndim)]
        coordinates: dict[str, tuple[str, np.ndarray, dict[str, Any]]] = {}
        dimensions[axis_for["latitude"]] = "latitude"
        dimensions[axis_for["longitude"]] = "longitude"
        coordinates["latitude"] = ("latitude", lat, _attrs(lat_ds))
        coordinates["longitude"] = ("longitude", lon, _attrs(lon_ds))
        coordinates["latitude"][2].setdefault("standard_name", "latitude")
        coordinates["latitude"][2].setdefault("units", "degrees_north")
        coordinates["longitude"][2].setdefault("standard_name", "longitude")
        coordinates["longitude"][2].setdefault("units", "degrees_east")

        if "time" in axis_for:
            time_path = index.get(time_name.casefold()) or index.get("time")
            if time_path:
                time_ds = hdf[time_path]
                if time_ds.ndim != 1 or time_ds.size != shape[axis_for["time"]]:
                    raise ValueError("Time coordinate must be 1D and match its AOD dimension")
                dimensions[axis_for["time"]] = "time"
                coordinates["time"] = ("time", np.asarray(time_ds[()]), _attrs(time_ds))
        return coordinates, tuple(dimensions)
