import pandas as pd
import pytest
from satellite_pm25.train import load_data, train_model


def test_load_data_normalizes_target_and_date(tmp_path):
    path = tmp_path / "master.csv"
    pd.DataFrame({"time":["2025-01-01","2025-01-02"],"Station_Id":["S1","S1"],"PM2.5":[20.,25.],"AOD":[.3,.4]}).to_csv(path,index=False)
    frame = load_data(path)
    assert "pm25" in frame
    assert "sin_month" in frame
    assert frame["pm25"].tolist() == [20.,25.]


def test_training_requires_multiple_stations(tmp_path):
    path = tmp_path / "single.csv"
    pd.DataFrame({"station_id":["S1","S1"],"date":["2025-01-01","2025-01-02"],"pm25":[20.,25.],"aod":[.3,.4]}).to_csv(path,index=False)
    with pytest.raises(ValueError, match="two distinct stations"):
        train_model(path, tmp_path/"out")
