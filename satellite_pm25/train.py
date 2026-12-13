import argparse
import json
import logging
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
import xgboost as xgb

LOGGER = logging.getLogger(__name__)


def find_input(root: Path, explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit.resolve()
    candidates = [
        root / "data" / "processed" / "final" / "master_dataset.parquet",
        root / "data" / "processed" / "master_data.csv",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        "No merged dataset found. Run pm25-build-dataset or pass --input."
    )


def load_data(path: Path) -> pd.DataFrame:
    frame = (
        pd.read_parquet(path)
        if path.suffix.lower() == ".parquet"
        else pd.read_csv(path)
    )
    date_column = "date" if "date" in frame.columns else "time"
    target_candidates = ["pm25", "PM2.5", "PM25"]
    target_column = next(
        (column for column in target_candidates if column in frame.columns),
        None,
    )
    if target_column is None:
        raise ValueError("Dataset must contain pm25 or PM2.5 target column")

    frame = frame.rename(columns={date_column: "date", target_column: "pm25"})
    frame["date"] = pd.to_datetime(frame["date"], errors="raise")
    station_column = next(
        (column for column in ["Station_Id", "station_id"] if column in frame.columns),
        None,
    )
    sort_columns = ["date"] + ([station_column] if station_column else [])
    frame = frame.dropna(subset=["pm25", "date"]).sort_values(sort_columns)

    frame["month"] = frame["date"].dt.month
    frame["day"] = frame["date"].dt.day
    frame["dayofweek"] = frame["date"].dt.day_of_week
    frame["sin_month"] = np.sin(2 * np.pi * frame["month"] / 12)
    frame["cos_month"] = np.cos(2 * np.pi * frame["month"] / 12)
    return frame


def train(root: Path, input_path: Path | None, cutoff: str) -> dict:
    path = find_input(root, input_path)
    frame = load_data(path)
    cutoff_date = pd.Timestamp(cutoff)
    train = frame[frame["date"] < cutoff_date].copy()
    test = frame[frame["date"] >= cutoff_date].copy()
    if train.empty or test.empty:
        raise ValueError("Cutoff produced an empty train or test split")

    excluded = {"pm25", "date", "Station_Id", "station_id", "station_id "}
    feature_columns = [
        column
        for column in frame.columns
        if column not in excluded and pd.api.types.is_numeric_dtype(frame[column])
    ]
    if not feature_columns:
        raise ValueError("No numeric feature columns found")

    X_train = train[feature_columns]
    y_train = train["pm25"]
    X_test = test[feature_columns]
    y_test = test["pm25"]

    model = xgb.XGBRegressor(
        objective="reg:squarederror",
        random_state=42,
        n_jobs=-1,
    )
    parameter_grid = {
        "n_estimators": [100, 300],
        "max_depth": [4, 6],
        "learning_rate": [0.03, 0.1],
        "subsample": [0.8, 1.0],
        "colsample_bytree": [0.8, 1.0],
    }
    search = GridSearchCV(
        model,
        parameter_grid,
        cv=TimeSeriesSplit(n_splits=3),
        scoring="neg_mean_absolute_error",
        n_jobs=-1,
        verbose=0,
    )
    search.fit(X_train, y_train)
    predictions = search.predict(X_test)

    metrics = {
        "cutoff": cutoff,
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "features": feature_columns,
        "best_params": search.best_params_,
        "mae": float(mean_absolute_error(y_test, predictions)),
        "rmse": float(np.sqrt(mean_squared_error(y_test, predictions))),
        "r2": float(r2_score(y_test, predictions)),
    }

    results = root / "results"
    results.mkdir(parents=True, exist_ok=True)
    search.best_estimator_.save_model(results / "xgboost_model.json")
    (results / "metrics.json").write_text(
        json.dumps(metrics, indent=2),
        encoding="utf-8",
    )

    figure, axis = plt.subplots(figsize=(8, 6))
    axis.scatter(y_test, predictions, alpha=0.5)
    limits = [min(y_test.min(), predictions.min()), max(y_test.max(), predictions.max())]
    axis.plot(limits, limits, "r--", linewidth=2)
    axis.set_xlabel("Actual PM2.5")
    axis.set_ylabel("Predicted PM2.5")
    axis.set_title("Actual vs Predicted")
    figure.tight_layout()
    figure.savefig(results / "predicted_vs_actual.png", dpi=150)
    plt.close(figure)

    LOGGER.info("Metrics: %s", json.dumps(metrics, sort_keys=True))
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Train XGBoost PM2.5 estimator")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--input", type=Path)
    parser.add_argument("--cutoff", default="2025-10-01")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    train(args.root.resolve(), args.input, args.cutoff)


if __name__ == "__main__":
    main()
