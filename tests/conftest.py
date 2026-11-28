"""Suite-wide isolation: tests must never write the real scan state."""
import pytest

from scanner import health, status


@pytest.fixture(autouse=True)
def _isolated_scan_status(tmp_path, monkeypatch):
    # status.start()/finish() persist on every call. Without this, running the
    # suite replaced data/scan_status.json with a test's fake "last scan".
    monkeypatch.setattr(status, "SCAN_STATUS_PATH", tmp_path / "scan_status.json")


@pytest.fixture(autouse=True)
def _isolated_board_health(tmp_path, monkeypatch):
    # A scan run by a test must not write fake boards into the real history.
    monkeypatch.setattr(health, "HEALTH_PATH", tmp_path / "board_health.json")
    health.begin()

