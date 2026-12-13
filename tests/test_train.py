import pandas as pd

from satellite_pm25.train import load_data


def test_load_data_normalizes_target_and_date(tmp_path):
    path = tmp_path / "master.csv"
    pd.DataFrame(
        {
            "time": ["2025-01-01", "2025-01-02"],
            "Station_Id": ["S1", "S1"],
            "PM2.5": [20.0, 25.0],
            "AOD": [0.3, 0.4],
        }
    ).to_csv(path, index=False)

    frame = load_data(path)

    assert "pm25" in frame.columns
    assert "sin_month" in frame.columns
    assert frame["pm25"].tolist() == [20.0, 25.0]
