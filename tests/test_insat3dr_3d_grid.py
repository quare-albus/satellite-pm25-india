import h5py
import numpy as np
import xarray as xr
from processing.insat3dr.extract_aod import extract_file


def test_extractor_preserves_attached_time_dimension_for_realistic_3d_grid(tmp_path):
    source = tmp_path / "3RIMG_01JAN2025_0545_L2G_AOD_V02R00.h5"
    output = tmp_path / "silver" / "granule.nc"
    with h5py.File(source, "w") as hdf:
        time = hdf.create_dataset("time", data=np.array([219168.0], dtype="f8"))
        time.attrs["units"] = "minutes since 2000-01-01 00:00:00"
        lat = hdf.create_dataset("latitude", data=np.array([7.0, 6.9], dtype="f8"))
        lon = hdf.create_dataset("longitude", data=np.array([68.0, 68.1, 68.2], dtype="f8"))
        for ds, label in ((time, "time"), (lat, "latitude"), (lon, "longitude")):
            ds.make_scale(label)
        aod = hdf.create_dataset("AOD", data=np.arange(6, dtype="f4").reshape(1, 2, 3))
        aod.attrs["_FillValue"] = np.float32(-999.0)
        aod.dims[0].attach_scale(time)
        aod.dims[1].attach_scale(lat)
        aod.dims[2].attach_scale(lon)

    extract_file(source, output, "AOD", "latitude", "longitude", [], False, "3DIMG_L2G_AOD")

    with xr.open_dataset(output, engine="h5netcdf", decode_times=False) as ds:
        assert ds["AOD"].dims == ("time", "latitude", "longitude")
        assert ds.sizes == {"time": 1, "latitude": 2, "longitude": 3}
        assert ds["time"].attrs["units"].startswith("minutes since 2000-01-01")
        assert float(ds["AOD"].values[0, 1, 2]) == 5.0
