from pathlib import Path
import hashlib


def test_bronze_directory_exists():
    path = Path("data/bronze/insat3dr/aod")
    assert path.exists()


def test_insat_config_exists():
    assert Path("config/insat3dr.yaml").exists()


def test_sources_config_exists():
    assert Path("config/sources.yaml").exists()


def test_sha256_calculation():
    test_file = Path("test_sample.txt")
    test_file.write_text("INSAT-3DR")

    digest = hashlib.sha256(test_file.read_bytes()).hexdigest()

    assert len(digest) == 64

    test_file.unlink()