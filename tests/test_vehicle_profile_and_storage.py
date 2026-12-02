from fastapi.testclient import TestClient
from backend.main import app, state
from backend.storage import (
    get_latest_modules_snapshot,
    get_scan_session,
    get_vehicle_profile,
    list_scan_sessions,
    save_scan_session,
    update_vehicle_profile,
)


def test_storage_vehicle_profile_defaults_and_updates(tmp_path):
    db_file = tmp_path / "test_kicks.db"
    prof = get_vehicle_profile(db_file)
    assert "Nissan Kicks 1.6 Advance MT 2022" in prof["model"]
    assert "HR16DE" in prof["platform"]
    assert prof["vin_chassis"] == ""

    updated = update_vehicle_profile(
        {
            "vin_chassis": " 94dbcan15n0000001 ",
            "plate": " af123bc ",
            "odometer_km": 28450,
            "service_notes": "B0010-13 intermitente en guantera",
        },
        db_path=db_file,
    )
    assert updated["vin_chassis"] == "94DBCAN15N0000001"
    assert updated["plate"] == "AF123BC"
    assert updated["odometer_km"] == 28450
    assert "B0010-13" in updated["service_notes"]

    # Re-read persists
    again = get_vehicle_profile(db_file)
    assert again["vin_chassis"] == "94DBCAN15N0000001"


def test_storage_scan_sessions_history_and_latest_modules(tmp_path):
    db_file = tmp_path / "test_scans.db"
    sid1 = save_scan_session("srs_deep", {"tx": "752", "dtcs": []}, summary="SRS OK", db_path=db_file)
    sid2 = save_scan_session(
        "modules",
        {"modules": [{"id": "SRS", "reachable": True, "dtcs": [{"code": "B0010-13"}]}]},
        summary="1 DTC",
        db_path=db_file,
    )
    sessions = list_scan_sessions(limit=10, db_path=db_file)
    assert len(sessions) == 2
    assert sessions[0]["id"] == sid2
    assert sessions[1]["id"] == sid1

    loaded = get_scan_session(sid1, db_path=db_file)
    assert loaded["payload"]["tx"] == "752"

    latest_mod = get_latest_modules_snapshot(db_path=db_file)
    assert latest_mod["kind"] == "modules"
    assert latest_mod["payload"]["modules"][0]["id"] == "SRS"


def test_api_vehicle_profile_history_and_report_integration(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "db_path", tmp_path / "api_kicks.db")
    client = TestClient(app)

    # Update local profile
    resp = client.put(
        "/api/vehicle/profile",
        json={
            "vin_chassis": "94dbcan15n9999999",
            "plate": "ae999zz",
            "odometer_km": 31200,
            "service_notes": "Revisión ficha acompañante",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["vin_chassis"] == "94DBCAN15N9999999"

    # Simulate ECM returning empty VIN while manual profile has VIN
    monkeypatch.setattr(state, "vin", "")
    status = client.get("/api/status").json()
    assert status["vin"] == "94DBCAN15N9999999"
    assert status["vin_source"] == "manual"
    assert status["vehicle_profile"]["plate"] == "AE999ZZ"

    # Connect simulator and run auto + deep-inspect
    assert client.post("/api/connect", json={"mode": "simulator"}).status_code == 200
    auto = client.post("/api/diagnostics/auto")
    assert auto.status_code == 200

    deep = client.post("/api/nissan/srs/deep-inspect")
    assert deep.status_code == 200
    assert deep.json()["vehicle_profile"]["vin_chassis"] == "94DBCAN15N9999999"

    # Report TXT contains [PERFIL LOCAL] with manual VIN, plate & km
    rep = client.post("/api/nissan/srs/report", json={})
    assert rep.status_code == 200
    assert "[PERFIL LOCAL]" in rep.text
    assert "94DBCAN15N9999999" in rep.text
    assert "AE999ZZ" in rep.text
    assert "31.200 km" in rep.text

    # Scan history contains both sessions
    hist = client.get("/api/history/scans").json()["scans"]
    kinds = [s["kind"] for s in hist]
    assert "auto" in kinds and "srs_deep" in kinds

    first_id = hist[0]["id"]
    detail = client.get(f"/api/history/scans/{first_id}")
    assert detail.status_code == 200
    assert "payload" in detail.json()

    # Label & delete scan history items
    patched = client.patch(f"/api/history/scans/{first_id}", json={"summary": "Antes de revisar ficha guantera"})
    assert patched.status_code == 200
    assert patched.json()["summary"] == "Antes de revisar ficha guantera"

    deleted = client.delete(f"/api/history/scans/{first_id}")
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get(f"/api/history/scans/{first_id}").status_code == 404

    client.post("/api/disconnect")
