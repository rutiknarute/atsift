"""Suite-wide isolation: tests must never write the real scan state."""
import pytest

from scanner import status


@pytest.fixture(autouse=True)
def _isolated_scan_status(tmp_path, monkeypatch):
    # status.start()/finish() persist on every call. Without this, running the
    # suite replaced data/scan_status.json with a test's fake "last scan".
    monkeypatch.setattr(status, "SCAN_STATUS_PATH", tmp_path / "scan_status.json")
