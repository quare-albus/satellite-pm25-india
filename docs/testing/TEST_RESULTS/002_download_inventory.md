# 002 — INSAT-3DR download inventory

- **Test ID:** INSAT-ACQ-002
- **Date recorded:** 2026-12-13
- **Status:** REPORTED (not independently verified from a retained inventory artefact)
- **Product:** `3DIMG_L2G_AOD`

## Reported result

HDF files were downloaded successfully. A later inventory displayed at least 100 files spanning 1–15 January 2025. The expanded date range was intentional.

Example inspected path:

`data/bronze/insat3dr/aod/3RIMG_L2G_AOD/2025/01JAN/3RIMG_01JAN2025_0545_L2G_AOD_V02R00.h5`

## Evidence limitation

The conversation confirms that files existed and were inspected, but this record does not contain a complete expected-versus-downloaded granule reconciliation, checksums, file sizes or retained downloader log. The download stage is therefore not marked PASS.

## Required evidence for closure

- Complete local file inventory.
- Catalogue granule list for the same date range.
- Expected-versus-downloaded reconciliation, including missing/failed granules.
- HDF readability result for every downloaded file.
- File size and SHA-256 checksum.

## Follow-up

Generate and retain a machine-readable inventory. Do not assume that a large file count alone proves complete acquisition.
