# 003 — Initial HDF structure and numerical profiling

- **Related tests:** INSAT-HDF-001, INSAT-HDF-002
- **Date recorded:** 2026-12-13
- **Status:** NEEDS REVIEW (manual sample profiling; not a full collection-wide pass)

## Sample inspected

`3RIMG_01JAN2025_0545_L2G_AOD_V02R00.h5`

## Reported structure

| Dataset | Shape | Reported type/details |
|---|---:|---|
| `AOD` | `(1, 551, 551)` | float32; fill value `-999.0` |
| `latitude` | `(551,)` | float64; degrees north |
| `longitude` | `(551,)` | float64; degrees east |
| `time` | `(1,)` | float64; minutes since 2000-01-01 00:00:00 |

The HDF dimension scales were reported as linking the AOD dimensions to time, latitude and longitude.

## Reported numerical/geospatial observations

- AOD fill-value count: 221,870 of 303,601 pixels.
- Valid-pixel fraction after excluding `-999`: approximately 26.92%.
- Valid AOD minimum: approximately 0.0000137.
- Valid AOD maximum: approximately 2.9895.
- Valid AOD mean: approximately 0.3048.
- Latitude endpoints: 45.05 to -9.95 degrees; first inspected increments were -0.1 degrees.
- Longitude endpoints: 45.05 to 100.05 degrees; first inspected increments were +0.1 degrees.
- Time decoded to 2025-01-01 05:45 UTC, consistent with the filename.

These are observations from one sample file, not validated product-wide ranges or acceptance thresholds.

## QA status

No QA field/flag interpretation has yet been established. The complete hierarchy and authoritative product documentation must be checked before any QA filtering is implemented.

## Required follow-up

1. Run the collection-wide structural test (INSAT-HDF-001).
2. Run collection-wide numerical and coordinate checks (INSAT-HDF-002).
3. Inspect the full HDF hierarchy and consult the official AOD ATBD for QA fields and encoding (INSAT-HDF-003).
4. Retain per-file reports and list anomalies explicitly.

## Evidence limitation

The values above were transcribed from development-session output. The original raw output file is not currently stored alongside this record. This record must not be interpreted as an independent re-analysis.
