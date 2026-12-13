import numpy as np
import h5py
import xarray as xr

from processing.insat3dr.extract_aod import extract_file
from processing.insat3dr.inspect_hdf import inspect_file
from processing.insat3dr.quality_control import check_file


def create_aod_hdf(path):
    with h5py.File(path, "w") as hdf:
        latitude = hdf.create_dataset("Latitude", data=np.array([6.0, 7.0], dtype="f8"))
        longitude = hdf.create_dataset("Longitude", data=np.array([68.0, 69.0, 70.0], dtype="f8"))
        latitude.make_scale("Latitude")
        longitude.make_scale("Longitude")

        aod = hdf.create_dataset(
            "AOD",
            data=np.array([[0.2, 0.3, -999.0], [0.4, 0.5, 0.6]], dtype="f4"),
        )
        aod.attrs["units"] = "1"
        aod.attrs["_FillValue"] = np.float32(-999.0)
        aod.dims[0].attach_scale(latitude)
        aod.dims[1].attach_scale(longitude)
        hdf.attrs["dataset_id"] = "3DIMG_L2G_AOD"


def test_inspector_reports_dataset_dimensions_and_attributes(tmp_path):
    source = tmp_path / "3RIMG_01JAN2025_0015_L2G_AOD.h5"
    create_aod_hdf(source)

    report = inspect_file(source)
    aod = next(dataset for dataset in report["datasets"] if dataset["path"] == "AOD")

    assert aod["shape"] == [2, 3]
    assert aod["attributes"]["units"] == "1"
    assert aod["dimensions"][0]["scales"] == ["/Latitude"]


def test_quality_control_accepts_documented_aod_grid_and_rejects_missing_aod(tmp_path):
    source = tmp_path / "3RIMG_01JAN2025_0015_L2G_AOD.h5"
    create_aod_hdf(source)

    result = check_file(source, ["AOD"])

    assert result["passed"] is True
    assert result["datasets"]["AOD"]["valid_values"] == 5

    missing = tmp_path / "missing_aod.h5"
    with h5py.File(missing, "w") as hdf:
        hdf.create_dataset("Other", data=np.ones((2, 3), dtype="f4"))
    failed = check_file(missing, ["AOD"])
    assert failed["passed"] is False
    assert any("required dataset not found: AOD" in error for error in failed["errors"])


def test_extractor_writes_netcdf_with_coordinates_and_source_provenance(tmp_path):
    source = tmp_path / "3RIMG_01JAN2025_0015_L2G_AOD.h5"
    output = tmp_path / "silver" / "granule.nc"
    create_aod_hdf(source)

    extract_file(
        source,
        output,
        "AOD",
        "Latitude",
        "Longitude",
        [],
        False,
        "3DIMG_L2G_AOD",
    )

    with xr.open_dataset(output, engine="h5netcdf") as result:
        assert result["AOD"].dims == ("latitude", "longitude")
        assert result.sizes == {"latitude": 2, "longitude": 3}
        assert np.isclose(float(result["AOD"].values[0, 0]), 0.2)
        assert np.isnan(result["AOD"].values[0, 2])
        assert result.attrs["source_dataset_id"] == "3DIMG_L2G_AOD"
        assert len(result.attrs["source_sha256"]) == 64
