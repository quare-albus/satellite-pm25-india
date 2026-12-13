import duckdb
import pandas as pd

from satellite_pm25.merge import build_dataset


def test_build_dataset_merges_sources(tmp_path):
    processed = tmp_path / "data" / "processed"
    (processed / "daily").mkdir(parents=True)
    (processed / "pd").mkdir()
    (processed / "final").mkdir()

    pd.DataFrame(
        {"Station_Id": ["S1"], "date": ["2025-01-01"], "t2m": [280.0]}
    ).to_parquet(processed / "daily" / "era5_data.parquet")
    pd.DataFrame(
        {"Station_Id": ["S1"], "date": ["2025-01-01"], "ssrd": [100.0]}
    ).to_parquet(processed / "daily" / "era5_surf_data.parquet")
    pd.DataFrame(
        {"Station_Id": ["S1"], "date": ["2025-01-01"], "AOD": [0.4]}
    ).to_parquet(processed / "daily" / "aod_data.parquet")
    pd.DataFrame(
        {"Station_Id": ["S1"], "date": ["2025-01-01"], "PM2.5": [42.0]}
    ).to_parquet(processed / "cpcb_data.parquet")
    pd.DataFrame(
        {"Station_Id": ["S1"], "Population_Density": [100.0]}
    ).to_parquet(processed / "pd" / "pd.parquet")
    pd.DataFrame(
        {"Station_id": ["S1"], "latitude": [28.6], "longitude": [77.2]}
    ).to_csv(processed / "Valid_Stations.csv", index=False)
    pd.DataFrame(
        {"Station_id": ["S1"], "Elevation": [200.0]}
    ).to_csv(processed / "station_elevations.csv", index=False)

    output = build_dataset(tmp_path)

    result = duckdb.sql(
        f"SELECT * FROM read_parquet('{output.as_posix()}')"
    ).df()
    assert len(result) == 1
    assert result.loc[0, "pm25"] == 42.0
