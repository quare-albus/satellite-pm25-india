from datetime import date, datetime, timezone

from ingestion.insat3dr import metadata


class RecordingCursor:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, sql, params=None):
        self.connection.statements.append((sql, params))

    def executemany(self, sql, rows):
        self.connection.statement_batches.append((sql, list(rows)))


class RecordingConnection:
    def __init__(self):
        self.statements = []
        self.statement_batches = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def cursor(self):
        return RecordingCursor(self)


def test_granule_metadata_is_upserted_with_typed_dates_and_json():
    connection = RecordingConnection()
    record = {
        "source_name": "MOSDAC",
        "dataset_id": "3DIMG_L2G_AOD",
        "granule_id": "3RIMG_01JAN2025_0015_L2G_AOD",
        "original_filename": "3RIMG_01JAN2025_0015_L2G_AOD.h5",
        "acquisition_date": "2025-01-01",
        "file_size_bytes": 1024,
        "checksum_sha256": "a" * 64,
        "download_timestamp_utc": "2025-01-01T00:20:00Z",
        "validation_passed": True,
        "validation_errors": [],
        "processing_version": "1",
        "metadata": {"source": "test"},
    }

    stored = metadata.record_granule_metadata([record], connector=lambda: connection)

    assert stored == 1
    assert "CREATE TABLE IF NOT EXISTS insat3dr_granule_metadata" in connection.statements[0][0]
    sql, rows = connection.statement_batches[0]
    assert "ON CONFLICT (dataset_id, granule_id) DO UPDATE" in sql
    assert rows[0][1:5] == (
        "3DIMG_L2G_AOD",
        "3RIMG_01JAN2025_0015_L2G_AOD",
        "3RIMG_01JAN2025_0015_L2G_AOD.h5",
        date(2025, 1, 1),
    )
    assert rows[0][8] == datetime(2025, 1, 1, 0, 20, tzinfo=timezone.utc)
    assert rows[0][9] is True
    assert '"source": "test"' in rows[0][-1]


def test_artifact_metadata_is_linked_and_upserted():
    connection = RecordingConnection()
    artifact = {
        "dataset_id": "3DIMG_L2G_AOD",
        "granule_id": "granule-1",
        "artifact_type": "aod_netcdf",
        "artifact_path": "data/silver/aod/granule-1.nc",
        "artifact_format": "NetCDF",
        "file_size_bytes": 512,
        "checksum_sha256": "b" * 64,
        "output_variable": "AOD",
        "processing_version": "1",
    }

    metadata.record_processing_artifact(artifact, connector=lambda: connection)

    sql, values = connection.statements[-1]
    assert "insat3dr_processing_artifacts" in sql
    assert "ON CONFLICT" in sql
    assert values[0:5] == (
        "3DIMG_L2G_AOD",
        "granule-1",
        "aod_netcdf",
        "data/silver/aod/granule-1.nc",
        "NetCDF",
    )


def test_metadata_rejects_records_without_granule_identity():
    try:
        metadata.record_granule_metadata([{"dataset_id": "3DIMG_L2G_AOD"}], connector=lambda: None)
    except ValueError as exc:
        assert "granule_id" in str(exc)
    else:
        raise AssertionError("incomplete metadata record should fail before connecting")
