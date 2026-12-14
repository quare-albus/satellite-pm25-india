"""Build a station-day modelling table from CPCB and predictor tables.

All joins are explicit and duplicate keys are rejected to prevent silent row inflation.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import pandas as pd

KEYS = ["station_id", "date"]
ALIASES = {
    "station_id": ("station_id", "stationid", "station_id_x", "stationid_x"),
    "date": ("date", "time", "datetime", "timestamp"),
    "pm25": ("pm25", "pm2.5", "pm_25", "pm2_5"),
}


def _token(value: object) -> str:
    return re.sub(r"[^a-z0-9.]+", "", str(value).strip().lower())


def normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result.columns = [str(c).strip() for c in result.columns]
    lookup = {_token(c): c for c in result.columns}
    rename: dict[str, str] = {}
    for canonical, aliases in ALIASES.items():
        for alias in aliases:
            if _token(alias) in lookup:
                rename[lookup[_token(alias)]] = canonical
                break
    result = result.rename(columns=rename)
    if "station_id" in result:
        result["station_id"] = result["station_id"].astype("string").str.strip()
    if "date" in result:
        parsed = pd.to_datetime(result["date"], errors="coerce", utc=True)
        result["date"] = parsed.dt.floor("D").dt.tz_localize(None)
    if "pm25" in result:
        result["pm25"] = pd.to_numeric(result["pm25"], errors="coerce")
    return result


def _read(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in {".parquet", ".pq"}:
        return pd.read_parquet(path)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    raise ValueError(f"Unsupported tabular input format: {path}")


def _unique(frame: pd.DataFrame, keys: list[str], label: str) -> pd.DataFrame:
    missing = [key for key in keys if key not in frame.columns]
    if missing:
        raise ValueError(f"{label} is missing join key(s): {missing}")
    duplicates = frame.duplicated(keys, keep=False)
    if duplicates.any():
        sample = frame.loc[duplicates, keys].head(5).to_dict("records")
        raise ValueError(f"{label} has duplicate keys {keys}; examples: {sample}")
    return frame


def _merge_dynamic(base: pd.DataFrame, path: Path, label: str) -> pd.DataFrame:
    if not path.exists():
        return base
    right = normalize_columns(_read(path))
    _unique(right, KEYS, label)
    overlap = (set(base.columns) & set(right.columns)) - set(KEYS)
    if overlap:
        right = right.rename(columns={c: f"{c}_{label}" for c in overlap})
    return base.merge(right, on=KEYS, how="left", validate="one_to_one")


def _merge_static(base: pd.DataFrame, path: Path, label: str, key: str = "station_id") -> pd.DataFrame:
    if not path.exists():
        return base
    right = normalize_columns(_read(path))
    if key not in right:
        raise ValueError(f"{label} is missing key {key!r}")
    if right[key].duplicated().any():
        raise ValueError(f"{label} contains duplicate {key} values")
    overlap = (set(base.columns) & set(right.columns)) - {key}
    if overlap:
        right = right.rename(columns={c: f"{c}_{label}" for c in overlap})
    return base.merge(right, on=key, how="left", validate="many_to_one")


def build_dataset(root: str | Path, output: str | Path | None = None) -> Path:
    root = Path(root)
    processed = root / "data" / "processed"
    cpcb_path = processed / "cpcb_data.parquet"
    if not cpcb_path.exists():
        raise FileNotFoundError(f"CPCB station-day table not found: {cpcb_path}")
    base = normalize_columns(_read(cpcb_path))
    _unique(base, KEYS, "CPCB observations")
    if "pm25" not in base:
        raise ValueError("CPCB observations must contain PM2.5 target column (PM2.5/pm25)")
    base = base.dropna(subset=["station_id", "date", "pm25"])
    base = base.loc[base["pm25"] >= 0].copy()

    daily = processed / "daily"
    for filename, label in (("era5_data.parquet", "era5"), ("era5_surf_data.parquet", "era5_surface"), ("aod_data.parquet", "insat_aod")):
        base = _merge_dynamic(base, daily / filename, label)
    base = _merge_static(base, processed / "pd" / "pd.parquet", "population")
    base = _merge_static(base, processed / "Valid_Stations.csv", "station")
    base = _merge_static(base, processed / "station_elevations.csv", "elevation")

    if base.empty:
        raise ValueError("No valid CPCB station-day observations remain after target validation")
    if output is None:
        output = processed / "final" / "pm25_training.parquet"
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    base.to_parquet(output, index=False)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    print(build_dataset(args.root, args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
