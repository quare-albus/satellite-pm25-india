"""Discover and download INSAT-3DR AOD granules from MOSDAC."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Any

import requests
import yaml
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SEARCH_URL = "https://mosdac.gov.in/apios/datasets.json"
DEFAULT_TIMEOUT_SECONDS = 60


def load_settings() -> tuple[dict[str, Any], dict[str, Any]]:
    """Load the acquisition settings and source registry from the config directory."""
    documents = []
    for name in ("sources.yaml", "insat3dr.yaml"):
        path = PROJECT_ROOT / "config" / name
        if not path.is_file():
            raise FileNotFoundError(f"Required configuration file not found: {path}")
        with path.open(encoding="utf-8") as stream:
            documents.append(yaml.safe_load(stream) or {})

    settings = next(
        (item for item in documents if "acquisition" in item or "dataset_id" in item),
        None,
    )
    registry = next((item for item in documents if "sources" in item), {})
    if settings is None:
        raise ValueError("Neither YAML config contains INSAT-3DR acquisition settings.")
    return settings, registry


def resolve_project_path(value: str | Path) -> Path:
    """Resolve configured container paths to the equivalent local project paths."""
    path_text = str(value)
    path = Path(path_text)
    if path.is_absolute() and path.exists():
        return path
    if path_text.startswith("/data/"):
        return PROJECT_ROOT / "data" / path_text.removeprefix("/data/")
    if path_text.startswith("/app/"):
        return PROJECT_ROOT / path_text.removeprefix("/app/")
    return path if path.is_absolute() else PROJECT_ROOT / path


def dataset_id_from(settings: dict[str, Any], registry: dict[str, Any]) -> str:
    dataset_id = settings.get("dataset_id")
    if not dataset_id:
        dataset_id = (
            registry.get("sources", {})
            .get("insat3dr", {})
            .get("dataset", {})
            .get("dataset_id")
        )
    if not dataset_id:
        raise ValueError("Missing INSAT-3DR dataset_id in YAML configuration.")
    return str(dataset_id)


def acquisition_parameters(settings: dict[str, Any], dataset_id: str) -> dict[str, Any]:
    acquisition = settings.get("acquisition", {})
    date_range = acquisition.get("date_range", {})
    start = date.fromisoformat(str(date_range.get("start_date", "")))
    end = date.fromisoformat(str(date_range.get("end_date", "")))
    if start > end:
        raise ValueError("acquisition.date_range.start_date must not be after end_date")

    limit = int(acquisition.get("max_files_per_request", 100))
    if not 1 <= limit <= 100:
        raise ValueError("acquisition.max_files_per_request must be between 1 and 100")

    bbox = settings.get("geography", {}).get("bounding_box", {})
    bounding_box = ""
    if bbox:
        coordinates = [
            bbox.get("min_longitude"),
            bbox.get("min_latitude"),
            bbox.get("max_longitude"),
            bbox.get("max_latitude"),
        ]
        if any(value is None for value in coordinates):
            raise ValueError("geography.bounding_box requires all four min/max coordinates")
        bounding_box = ",".join(f"{float(value):g}" for value in coordinates)

    return {
        "datasetId": dataset_id,
        "startTime": start.isoformat(),
        "endTime": end.isoformat(),
        "startIndex": 1,
        "count": limit,
        "boundingBox": bounding_box,
    }


def discover_granules(parameters: dict[str, Any]) -> list[dict[str, Any]]:
    """Page through the MOSDAC catalogue and return matching granule records."""
    records: list[dict[str, Any]] = []
    page_size = int(parameters["count"])
    total_results: int | None = None
    start_index = int(parameters["startIndex"])

    while total_results is None or start_index <= total_results:
        query = {key: value for key, value in parameters.items() if value not in (None, "")}
        query["startIndex"] = start_index
        response = requests.get(SEARCH_URL, params=query, timeout=DEFAULT_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("MOSDAC catalogue returned an unexpected response format.")
        entries = payload.get("entries", [])
        total_results = int(payload.get("totalResults", len(entries)))
        records.extend(item for item in entries if isinstance(item, dict))
        if not entries:
            break
        start_index += page_size

    return records


def make_client_config(
    settings: dict[str, Any],
    parameters: dict[str, Any],
    download_path: Path,
    logs_path: Path,
) -> dict[str, Any]:
    mosdac = settings.get("mosdac", {})
    username = os.getenv(str(mosdac.get("username_env", "MOSDAC_USERNAME")), "")
    password = os.getenv(str(mosdac.get("password_env", "MOSDAC_PASSWORD")), "")
    if not username or not password:
        raise ValueError(
            "MOSDAC credentials are required to download. Set the configured username "
            "and password variables in the environment or .env file."
        )

    retry = settings.get("acquisition", {}).get("retry", {})
    return {
        "user_credentials": {"username/email": username, "password": password},
        "search_parameters": {
            "datasetId": parameters["datasetId"],
            "startTime": parameters["startTime"],
            "endTime": parameters["endTime"],
            "startIndex": 1,
            # Empty count asks the MOSDAC client to use totalResults and page
            # through the full result set instead of treating page size as a cap.
            "count": "",
            "boundingBox": parameters.get("boundingBox", ""),
            "gId": "",
        },
        "download_settings": {
            "download_path": str(download_path),
            "organize_by_date": True,
            "skip_user_input": True,
            "generate_error_logs": True,
            "error_logs_dir": str(logs_path),
            "retry_max_attempts": int(retry.get("max_attempts", 3)),
            "retry_delay_seconds": int(retry.get("delay_seconds", 10)),
            "retry_exponential_backoff": bool(retry.get("exponential_backoff", True)),
        },
    }


def run() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--dry-run", action="store_true", help="Discover granules without downloading")
    choice.add_argument("--execute", action="store_true", help="Download even if YAML sets dry_run: true")
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    settings, registry = load_settings()
    dataset_id = dataset_id_from(settings, registry)
    parameters = acquisition_parameters(settings, dataset_id)
    acquisition = settings.get("acquisition", {})
    configured_dry_run = settings.get("execution", {}).get(
        "dry_run", acquisition.get("dry_run", False)
    )
    dry_run = args.dry_run or (configured_dry_run and not args.execute)
    storage = settings.get("storage", {})
    bronze_path = resolve_project_path(storage.get("bronze", {}).get("path", "data/bronze/insat3dr/aod"))
    logs_path = resolve_project_path(storage.get("logs", {}).get("path", "logs/insat3dr"))

    print(f"Searching MOSDAC for {dataset_id} granules from {parameters['startTime']} to {parameters['endTime']}.")
    granules = discover_granules(parameters)
    print(f"MOSDAC catalogue returned {len(granules)} granule(s).")
    for granule in granules:
        identifier = granule.get("identifier", granule.get("id", "<unknown identifier>"))
        print(f"  {identifier}")

    if not granules:
        return 0
    if dry_run:
        print("Dry run: no files downloaded.")
        return 0

    bronze_path.mkdir(parents=True, exist_ok=True)
    logs_path.mkdir(parents=True, exist_ok=True)
    client_path = resolve_project_path(settings.get("mosdac", {}).get("client_directory", "ingestion/insat3dr/vendor"))
    client_script = client_path / str(settings.get("mosdac", {}).get("executable", "mdapi.py"))
    if not client_script.is_file():
        raise FileNotFoundError(f"MOSDAC client not found: {client_script}")

    client_config = make_client_config(settings, parameters, bronze_path, logs_path)
    attempts = int(acquisition.get("retry", {}).get("max_attempts", 3))
    delay = int(acquisition.get("retry", {}).get("delay_seconds", 10))
    exponential = bool(acquisition.get("retry", {}).get("exponential_backoff", True))
    with tempfile.TemporaryDirectory(prefix="insat3dr-mosdac-") as temporary_directory:
        temp_path = Path(temporary_directory)
        (temp_path / "config.json").write_text(json.dumps(client_config, indent=2), encoding="utf-8")
        for attempt in range(1, max(1, attempts) + 1):
            result = subprocess.run([sys.executable, str(client_script)], cwd=temp_path, check=False)
            if result.returncode == 0:
                validator = Path(__file__).with_name("validate_download.py")
                validation_result = subprocess.run(
                    [sys.executable, str(validator)], cwd=PROJECT_ROOT, check=False
                )
                return validation_result.returncode
            if attempt < attempts:
                wait = delay * (2 ** (attempt - 1) if exponential else 1)
                print(f"MOSDAC downloader exited with {result.returncode}; retrying in {wait}s ({attempt}/{attempts}).")
                time.sleep(wait)
        return result.returncode or 1


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except (FileNotFoundError, ValueError, requests.RequestException, json.JSONDecodeError) as exc:
        print(f"Download setup failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
