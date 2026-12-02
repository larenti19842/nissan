from fastapi.testclient import TestClient
from backend import srs_guard
from backend.main import app, state


def test_srs_guard_normalizes_and_blocks_dangerous_commands(tmp_path, monkeypatch):
    audit_file = tmp_path / "srs_audit.jsonl"
    monkeypatch.setattr(srs_guard, "AUDIT_LOG_PATH", audit_file)

    for bad in (
        "2e f1 90 11 22",
        "2F 01 02 03",
        "31 01 FF 00",
        "27 01",
        "11 01",
        "10 02",
        "34 00 44",
        "22 01 02",
        "14 FF FF FF",
    ):
        allowed, _ = srs_guard.validate_srs_uds_command(bad, "0752", "0772", source="api")
        assert not allowed, f"{bad} should be blocked"

    for ok in ("10 03", "10 C0", "10 01", "3E 00", "19 02 FF", "22 F1 90", "22 F1 87"):
        allowed, _ = srs_guard.validate_srs_uds_command(ok, "0752", "0772", source="api")
        assert allowed, f"{ok} should be allowed"

    allowed_clear, _ = srs_guard.validate_srs_uds_command(
        "14 FF FF FF", "752", "772", confirm_srs_clear=True, source="api"
    )
    assert allowed_clear
    assert audit_file.exists() and "BLOCKED" in audit_file.read_text(encoding="utf-8")


def test_api_blocks_raw_console_bypass_and_unconfirmed_clear(tmp_path, monkeypatch):
    audit_file = tmp_path / "srs_audit.jsonl"
    monkeypatch.setattr(srs_guard, "AUDIT_LOG_PATH", audit_file)

    client = TestClient(app)
    assert client.post("/api/connect", json={"mode": "simulator"}).status_code == 200

    # 1. Unconfirmed SRS clear via endpoint must fail 400
    r_bad_clr = client.post("/api/nissan/modules/SRS/clear")
    assert r_bad_clr.status_code == 400

    # 2. Raw console switch to 0752 with spaces/lowercase + dangerous commands must fail 403
    assert client.post("/api/raw", json={"command": "at sh 0752"}).status_code == 200
    assert state.raw_target == ("752", None)
    for forbidden in ("2e f1 90", "2f 01 02", "31 01 01", "27 01", "11 01", "10 02", "14 ff ff ff", "22 01 02"):
        r = client.post("/api/raw", json={"command": forbidden})
        assert r.status_code == 403, f"Expected 403 for {forbidden}, got {r.status_code}"

    # 3. Allowed read-only command works
    assert client.post("/api/raw", json={"command": "19 02 ff"}).status_code == 200

    # 4. Advanced unlock permits console command and logs ALLOWED_ADVANCED
    r_adv = client.post("/api/raw", json={"command": "22 01 02", "advanced_unlock": True})
    assert r_adv.status_code == 200
    assert "ALLOWED_ADVANCED" in audit_file.read_text(encoding="utf-8")

    client.post("/api/disconnect")


def test_clear_srs_pauses_and_restores_telemetry(monkeypatch):
    seen_paused = []

    async def fake_clear(client, module_id, tx_override=None, rx_override=None, confirm_srs_clear=False):
        seen_paused.append(state.telemetry_paused)
        return {"success": True, "module": module_id, "raw": "7720154", "message": "OK"}

    monkeypatch.setattr(state, "mode", "wifi")
    monkeypatch.setattr(state, "telemetry_paused", False)
    monkeypatch.setattr("backend.main.clear_module_dtcs_uds", fake_clear)

    client = TestClient(app)
    resp = client.post("/api/nissan/modules/SRS/clear?confirm_srs_clear=true")
    assert resp.status_code == 200
    assert seen_paused == [True]
    assert state.telemetry_paused is False

    monkeypatch.setattr(state, "mode", "disconnected")
