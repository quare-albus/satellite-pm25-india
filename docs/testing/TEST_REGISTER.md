# INSAT-3DR Testing Register

**Project:** Satellite PM2.5/PM10 estimation for India  
**Branch:** `dev`  
**Scope:** INSAT-3DR Level-2G AOD ingestion and processing  
**Last updated:** 2026-12-13

## Purpose

This register is the source of truth for test status. A command being executed is not evidence of a passing test. A test is marked **PASS** only after its acceptance criteria have been checked and its evidence has been recorded.

## Status definitions

- **NOT STARTED** — no execution evidence.
- **READY** — test definition and inputs are ready.
- **RUNNING** — execution is in progress.
- **PASS** — all stated acceptance criteria passed and evidence is recorded.
- **FAIL** — one or more acceptance criteria failed.
- **BLOCKED** — cannot run because a prerequisite is missing.
- **NEEDS REVIEW** — output exists but requires scientific or engineering interpretation.
- **REPORTED** — result was described in project conversation, but no retained execution artefact is available for independent verification.

## Current test register

| Test ID | Stage | Test | Status | Depends on |
|---|---|---|---|---|
| INSAT-ACQ-001 | Acquisition | MOSDAC catalogue discovery for a pilot day | REPORTED | Source configuration |
| INSAT-ACQ-002 | Acquisition | Download pilot granules and confirm files exist | REPORTED | INSAT-ACQ-001 |
| INSAT-HDF-001 | Structural validation | Required datasets and dimensions consistent across all downloaded HDF files | READY — result awaited | INSAT-ACQ-002 |
| INSAT-HDF-002 | Numerical validation | AOD values, fill values, coordinate integrity and timestamps | NEEDS REVIEW | INSAT-HDF-001 |
| INSAT-HDF-003 | Scientific QA | Identify and apply official AOD quality flags/criteria | BLOCKED — QA specification not yet confirmed | Product ATBD and HDF inventory |
| INSAT-PROC-001 | Processing | Extract geolocated AOD with invalid pixels handled correctly | NOT STARTED | INSAT-HDF-002, INSAT-HDF-003 |
| INSAT-PROC-002 | Processing | Write model-ready output and verify schema/round-trip integrity | NOT STARTED | INSAT-PROC-001 |
| INSAT-META-001 | Provenance | Manifest, checksums and granule metadata are complete | NOT STARTED | INSAT-ACQ-002 |
| INSAT-IDEM-001 | Reliability | Re-running ingestion does not create duplicate or corrupt outputs | NOT STARTED | INSAT-META-001 |
| INSAT-E2E-001 | Integration | Reproducible end-to-end run from catalogue to processed output | NOT STARTED | All preceding tests |

## Evidence already reported (not yet equivalent to a PASS)

The following observations were shared during the development session. They are retained here as reported evidence; raw logs and machine-readable reports should be committed or generated before upgrading the corresponding test status.

- Catalogue discovery returned **7 granules** for the pilot day.
- HDF files were downloaded. A later inventory displayed at least 100 files across 1–15 January 2025; the expanded date range was intentional.
- One inspected HDF file contained `AOD`, `latitude`, `longitude`, and `time`.
- The inspected AOD array had shape `(1, 551, 551)`; latitude and longitude each had shape `(551,)`.
- The inspected file used `-999` as its AOD fill value.
- A sample-file profile reported approximately 26.92% valid AOD pixels after excluding the fill value. This is a profile observation, not a quality acceptance threshold.
- The sample latitude and longitude spacing was reported as 0.1 degrees. The time coordinate decoded to 2025-01-01 05:45 UTC and matched the filename.
- A sample AOD distribution was inspected. No scientifically justified AOD upper/lower rejection threshold has yet been approved.
- No official QA dataset/flag interpretation has yet been confirmed from the complete HDF hierarchy and product documentation.

## Immediate next action

Complete **INSAT-HDF-001** and attach its actual terminal output. Do not proceed to extraction based solely on the fact that a few files were inspected manually.

## Rules for changing status

1. Record the command/script version and exact input scope.
2. Record execution date, file count, result and any failures.
3. Save machine-readable output where practical (JSON/CSV) under `docs/testing/TEST_RESULTS/` or a designated run-artifact location.
4. For failures, record affected files, root cause (if known), remediation and retest ID.
5. Never overwrite a failed result with a later pass. Link the retest and preserve both records.
6. Do not use arbitrary scientific thresholds. Document the source and rationale for every data exclusion rule.
