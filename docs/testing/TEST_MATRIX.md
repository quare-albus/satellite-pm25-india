# INSAT-3DR Test Matrix

This matrix defines what each test is intended to prove. The register in [TEST_REGISTER.md](TEST_REGISTER.md) tracks execution status.

| Test ID | Test area | What is checked | Acceptance criteria | Evidence to retain |
|---|---|---|---|---|
| INSAT-ACQ-001 | Catalogue | Search parameters, product ID, dates, bounding box, pagination and discovered granules | Search response is interpretable; requested period and spatial bounds are recorded; pagination is not silently truncated | Query/config snapshot, response summary, granule list |
| INSAT-ACQ-002 | Download | Downloaded files, file sizes, readable HDF containers and correspondence to catalogue | Every expected granule is either downloaded and readable or explicitly recorded as unavailable/failed; no silent omissions | Download log, expected-vs-downloaded inventory, file sizes |
| INSAT-HDF-001 | HDF structure | Required datasets, AOD dimensions, coordinate dimensions, dtypes and required attributes | All files conform to the documented product schema, or every exception is listed and dispositioned | Per-file structural report and failure list |
| INSAT-HDF-002 | Numerical/geospatial integrity | Fill values, NaN/Inf, valid-pixel counts, coordinate finiteness/ranges/spacing, timestamp decoding and filename agreement | No unexplained corruption or invalid coordinate/time metadata; unusual values are flagged for review rather than rejected using invented thresholds | Per-file numerical report, anomaly list, timestamp comparison |
| INSAT-HDF-003 | Scientific QA | Full HDF hierarchy and official product documentation; meaning and encoding of QA fields | QA field(s), bit/flag meanings, valid classes and filtering rule are documented from authoritative product documentation before filtering | ATBD/manual reference, QA mapping, test cases |
| INSAT-PROC-001 | AOD extraction | Geolocation mapping, fill masking, QA filtering, time assignment and output coordinates | Output pixels/observations trace back to source granules; fill and QA-invalid pixels are excluded according to documented rules; no unsupported resampling | Extraction report, sample rows/pixels, source-to-output trace |
| INSAT-PROC-002 | Output integrity | Output schema, types, null handling, row/pixel counts and read-back | Output can be reopened; schema and counts match extraction report; metadata identifies source and processing version | Output schema report, row counts, round-trip test |
| INSAT-META-001 | Provenance | Source filename, product, acquisition time, checksum, processing version, status and output reference | Every processed artefact has complete provenance; checksums can be recomputed and match | Manifest, checksum verification report |
| INSAT-IDEM-001 | Idempotency | Re-run same date/granules and recover from interrupted runs | No duplicate logical granules or corrupted outputs; rerun behavior is deterministic and documented | Before/after inventory, database uniqueness check, rerun log |
| INSAT-E2E-001 | End-to-end | Configuration through catalogue, download, validation, extraction and output | Clean, repeatable run produces expected outputs and a complete audit trail; failures are surfaced and recoverable | Run manifest, logs, test suite output |

## Test design principles

- Separate structural validity from scientific validity. A file can be structurally readable while containing scientifically unusable observations.
- Treat fill values, QA flags and missing observations explicitly. Do not convert missing AOD to zero.
- Do not reject AOD values merely because they exceed 1. Establish valid ranges from the official product specification and investigate outliers.
- Preserve original downloaded HDF files unchanged.
- Keep temporal and spatial metadata attached to every extracted observation.
- Record both successful and failed granules; never silently drop a file.
- Keep a distinction between manual exploratory profiling and repeatable automated tests.
