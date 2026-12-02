import pytest

from backend import nissan_uds, srs_guard
from backend.main import state


@pytest.fixture(autouse=True)
def isolate_runtime_files(tmp_path, monkeypatch):
    """Redirect SQLite DB, CAN profile, AI config, and SRS audit log to tmp_path during tests
    so pytest never touches or pollutes the real vehicle files in data/ and logs/."""
    monkeypatch.setattr(state, "db_path", tmp_path / "test_kicks.db")
    monkeypatch.setattr(state, "ai_config_path", tmp_path / "test_ai_config.json")
    monkeypatch.setattr(nissan_uds, "CAN_PROFILE_PATH", tmp_path / "test_can_profile.json")
    monkeypatch.setattr(srs_guard, "AUDIT_LOG_PATH", tmp_path / "test_srs_audit.jsonl")
    yield
