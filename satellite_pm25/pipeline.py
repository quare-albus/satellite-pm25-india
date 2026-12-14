"""Run the repository's PM2.5 pipeline stages with an auditable run report.

The default workflow never invents missing inputs. INSAT AOD extraction is explicitly
marked raw/un-QA-filtered until the product QA specification is approved.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(name: str, command: list[str], report: dict) -> bool:
    started = datetime.now(timezone.utc).isoformat()
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=False)
    report["stages"].append({
        "stage": name, "command": command, "started_at_utc": started,
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "return_code": result.returncode, "stdout": result.stdout[-12000:],
        "stderr": result.stderr[-12000:], "status": "PASS" if result.returncode == 0 else "FAIL",
    })
    return result.returncode == 0


def run_pipeline(args: argparse.Namespace) -> dict:
    report = {
        "pipeline": "satellite-pm25-india", "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository_root": str(ROOT), "stages": [], "status": "RUNNING",
        "scientific_guardrails": [
            "AOD is a column-integrated aerosol measure, not surface PM2.5.",
            "No QA bit interpretation is applied until supported by the official product specification.",
            "Model validation uses station-group holdout; independent temporal validation remains required.",
        ],
    }
    py = sys.executable
    if not args.skip_download:
        if not _run("insat3dr_catalogue_and_download",
                    [py, "-m", "ingestion.insat3dr.run_download", "--execute"], report):
            report["status"] = "FAILED"
            return _finish(report, args.report)

    if not _run("insat3dr_hdf_quality_control",
                [py, "-m", "processing.insat3dr.quality_control", "--skip-db"], report):
        report["status"] = "FAILED"
        return _finish(report, args.report)

    if not args.skip_extraction:
        if not args.allow_unreviewed_aod:
            report["status"] = "BLOCKED"
            report["blocked_reason"] = (
                "INSAT-3DR QA field/bit interpretation is not yet approved. "
                "Use --allow-unreviewed-aod only to create a raw, explicitly un-QA-filtered "
                "intermediate; do not treat it as research-ready PM2.5 input."
            )
            return _finish(report, args.report)
        if not _run("insat3dr_raw_aod_extraction",
                    [py, "-m", "processing.insat3dr.extract_aod", "--force", "--skip-db"], report):
            report["status"] = "FAILED"
            return _finish(report, args.report)

    if not args.skip_dataset:
        if not _run("build_station_day_dataset",
                    [py, "-m", "satellite_pm25.merge", "--root", str(ROOT)], report):
            report["status"] = "BLOCKED"
            report["blocked_reason"] = (
                "Dataset assembly needs CPCB, ERA5, AOD and station covariate input tables "
                "under data/processed/. See docs/PIPELINE_EXECUTION.md."
            )
            return _finish(report, args.report)

    if not args.skip_model:
        if not _run("train_and_station_holdout_evaluation",
                    [py, "-m", "satellite_pm25.train",
                     "--data", str(ROOT / "data/processed/final/pm25_training.parquet"),
                     "--output-dir", str(ROOT / "results/model")], report):
            report["status"] = "FAILED"
            return _finish(report, args.report)

    report["status"] = "PASS"
    return _finish(report, args.report)


def _finish(report: dict, output: Path | None) -> dict:
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    if output is None:
        output = ROOT / "results" / "pipeline" / (
            "run_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(output)
    print(json.dumps(report, indent=2))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-download", action="store_true", help="Use already downloaded INSAT granules")
    parser.add_argument("--skip-extraction", action="store_true", help="Do not create NetCDF AOD intermediates")
    parser.add_argument("--allow-unreviewed-aod", action="store_true",
                        help="Explicitly permit raw extraction without product QA filtering")
    parser.add_argument("--skip-dataset", action="store_true", help="Do not merge source tables")
    parser.add_argument("--skip-model", action="store_true", help="Do not train/evaluate the baseline model")
    parser.add_argument("--report", type=Path, help="Override JSON run-report path")
    args = parser.parse_args()
    result = run_pipeline(args)
    return 0 if result["status"] == "PASS" else 2 if result["status"] == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
