import pandas as pd
import pytest
from satellite_pm25.merge import build_dataset


def test_build_dataset_merges_station_day_sources(tmp_path):
    p = tmp_path / "data" / "processed"
    (p / "daily").mkdir(parents=True)
    (p / "pd").mkdir()
    pd.DataFrame({"Station_Id":["S1"],"date":["2025-01-01"],"PM2.5":[42.]}).to_parquet(p/"cpcb_data.parquet")
    pd.DataFrame({"Station_Id":["S1"],"date":["2025-01-01"],"t2m":[280.]}).to_parquet(p/"daily"/"era5_data.parquet")
    pd.DataFrame({"Station_Id":["S1"],"date":["2025-01-01"],"AOD":[.4]}).to_parquet(p/"daily"/"aod_data.parquet")
    pd.DataFrame({"Station_Id":["S1"],"Population_Density":[100.]}).to_parquet(p/"pd"/"pd.parquet")
    out = build_dataset(tmp_path)
    result = pd.read_parquet(out)
    assert len(result) == 1
    assert result.loc[0, "pm25"] == 42
    assert result.loc[0, "t2m"] == 280
    assert result.loc[0, "AOD"] == .4


def test_duplicate_station_day_is_rejected(tmp_path):
    p = tmp_path / "data" / "processed"
    p.mkdir(parents=True)
    pd.DataFrame({"station_id":["S1","S1"],"date":["2025-01-01"]*2,"pm25":[20.,21.]}).to_parquet(p/"cpcb_data.parquet")
    with pytest.raises(ValueError, match="duplicate keys"):
        build_dataset(tmp_path)
