"""Leakage-aware station-held-out PM2.5 model training and evaluation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from xgboost import XGBRegressor


def load_data(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    frame = pd.read_parquet(path) if path.suffix.lower() in {".parquet", ".pq"} else pd.read_csv(path)
    rename = {}
    for col in frame.columns:
        key = str(col).strip().lower().replace(".", "").replace("_", "").replace(" ", "")
        if key in {"pm25", "pm2.5"}:
            rename[col] = "pm25"
        elif key in {"stationid", "station"}:
            rename[col] = "station_id"
        elif key in {"time", "datetime", "timestamp"}:
            rename[col] = "date"
    frame = frame.rename(columns=rename)
    if "date" in frame:
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce", utc=True).dt.tz_localize(None)
        frame["sin_month"] = np.sin(2 * np.pi * frame["date"].dt.month / 12)
        frame["cos_month"] = np.cos(2 * np.pi * frame["date"].dt.month / 12)
    if "pm25" not in frame:
        raise ValueError("Training data must contain a PM2.5 target column")
    frame["pm25"] = pd.to_numeric(frame["pm25"], errors="coerce")
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna(subset=["pm25"])
    frame = frame.loc[frame["pm25"] >= 0].copy()
    return frame


def train_model(data_path: str | Path, output_dir: str | Path, seed: int = 42) -> dict:
    frame = load_data(data_path)
    if "station_id" not in frame or frame["station_id"].nunique() < 2:
        raise ValueError("At least two distinct stations are required for leakage-aware station holdout")
    excluded = {"pm25", "station_id", "date", "time", "datetime", "timestamp"}
    features = [c for c in frame.columns if c not in excluded and pd.api.types.is_numeric_dtype(frame[c])]
    if not features:
        raise ValueError("No numeric predictor columns found in the training dataset")
    usable = frame.dropna(subset=["station_id"]).copy()
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=seed)
    train_idx, test_idx = next(splitter.split(usable[features], usable["pm25"], groups=usable["station_id"]))
    train, test = usable.iloc[train_idx], usable.iloc[test_idx]
    if set(train["station_id"]) & set(test["station_id"]):
        raise RuntimeError("Station leakage detected between training and test partitions")
    estimator = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
        ("model", XGBRegressor(n_estimators=500, max_depth=7, learning_rate=0.04,
                               subsample=0.85, colsample_bytree=0.85, objective="reg:squarederror",
                               random_state=seed, n_jobs=-1)),
    ])
    estimator.fit(train[features], train["pm25"])
    predictions = estimator.predict(test[features])
    metrics = {
        "validation_scheme": "station_group_holdout",
        "n_rows": int(len(usable)), "n_train": int(len(train)), "n_test": int(len(test)),
        "n_train_stations": int(train["station_id"].nunique()),
        "n_test_stations": int(test["station_id"].nunique()),
        "features": features,
        "mae_ug_m3": float(mean_absolute_error(test["pm25"], predictions)),
        "rmse_ug_m3": float(np.sqrt(mean_squared_error(test["pm25"], predictions))),
        "r2": float(r2_score(test["pm25"], predictions)) if len(test) >= 2 else None,
        "warning": "Single random station holdout is a baseline, not a substitute for repeated spatial/temporal validation.",
    }
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": estimator, "features": features}, output_dir / "pm25_xgboost.joblib")
    metrics["predictions_file"] = "holdout_predictions.csv"
    pd.DataFrame({"observed_pm25": test["pm25"].to_numpy(), "predicted_pm25": predictions,
                  "station_id": test["station_id"].to_numpy()}).to_csv(output_dir / metrics["predictions_file"], index=False)
    (output_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/processed/final/pm25_training.parquet"))
    parser.add_argument("--output-dir", type=Path, default=Path("results/model"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    print(json.dumps(train_model(args.data, args.output_dir, args.seed), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
