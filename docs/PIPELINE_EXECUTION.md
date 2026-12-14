# PM2.5 pipeline execution

## Current implementation boundary

The repository contains an INSAT-3DR acquisition client, HDF inventory, structural QC and raw AOD-to-NetCDF extraction. The new `satellite_pm25` package provides station-day feature assembly, a station-held-out XGBoost baseline, and an auditable orchestrator.

**Important scientific boundary:** INSAT AOD is column-integrated aerosol optical depth, not surface PM2.5. The official product QA field/bit interpretation is not yet verified in this repository. The orchestrator therefore blocks raw AOD extraction by default. The explicit `--allow-unreviewed-aod` switch is for engineering inspection only and does not make the output research-ready.

## Input contracts

Place station-day tables under `data/processed/`:

- `cpcb_data.parquet`: `Station_Id`, date/time column, and `PM2.5` (target).
- `daily/era5_data.parquet`: station and date keys plus ERA5 predictors.
- `daily/era5_surf_data.parquet`: optional station/date surface predictors.
- `daily/aod_data.parquet`: optional station/date AOD predictors.
- `pd/pd.parquet`: optional station-level population covariates.
- `Valid_Stations.csv`: optional station metadata including coordinates.
- `station_elevations.csv`: optional station-level elevation.

Dynamic tables must be unique by station and date; static tables must be unique by station. Duplicate keys stop the merge rather than silently multiplying rows. Missing predictor matches remain null and are not replaced with zero.

## Commands

Install the project and test dependencies:

```bash
python -m pip install -e ".[dev,data]"
python -m pytest
```

Run the pipeline against already-downloaded files and supplied predictor tables:

```bash
python -m satellite_pm25.pipeline --skip-download --skip-extraction
```

The above performs HDF structural QC, builds the station-day table and trains/evaluates the baseline. If raw extraction is explicitly needed for inspection:

```bash
python -m satellite_pm25.pipeline --skip-download --allow-unreviewed-aod
```

For acquisition, configure MOSDAC credentials in local environment variables (never commit them) and run without `--skip-download`.

## Outputs

- `data/processed/final/pm25_training.parquet`
- `results/model/pm25_xgboost.joblib`
- `results/model/metrics.json`
- `results/model/holdout_predictions.csv`
- `results/pipeline/run_*.json`

The model evaluation uses a station-group holdout to avoid having the same station in both train and test partitions. This is a baseline only. Research-grade validation still requires repeated spatial blocking, temporal holdout, station-wise/seasonal metrics, uncertainty estimation, and an independent ground-truth audit.

## Not yet claimed as complete

- Collection-wide HDF5 execution against the user's local 100-file collection.
- Official INSAT-3DR AOD QA interpretation and scientifically justified filtering.
- CPCB/ERA5 acquisition and schema adapters for every raw source format.
- End-to-end execution with real source data and independent validation results.
