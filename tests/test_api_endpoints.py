from fastapi.testclient import TestClient
from backend.main import app


def test_full_api_flow_with_simulator_and_nrc_scenarios():
    client = TestClient(app)
    assert client.get("/").status_code == 200
    assert client.post("/api/connect", json={"mode": "simulator"}).status_code == 200

    # Telemetry pause/resume
    assert client.post("/api/telemetry/pause", json={"paused": True}).json()["telemetry_paused"] is True
    assert client.post("/api/telemetry/pause", json={"paused": False}).json()["telemetry_paused"] is False

    # CAN discover & profile persistence
    disc = client.post("/api/nissan/can/discover").json()
    assert any(m["tx"] == "752" and m["rx"] == "772" for m in disc["found"])
    prof = client.post("/api/nissan/can/profile", json={"srs_tx": "0752", "srs_rx": "0772"}).json()
    assert prof["srs_tx"] == "752" and prof["srs_rx"] == "772"

    # Deep inspect + JSON/CSV export + TXT report + Diff
    deep = client.post("/api/nissan/srs/deep-inspect").json()
    assert deep["tx"] == "752" and deep["dtcs"][0]["code"] == "B0010-13"
    assert client.get("/api/nissan/srs/export?fmt=json").status_code == 200
    csv_resp = client.get("/api/nissan/srs/export?fmt=csv")
    assert csv_resp.status_code == 200 and "B0010-13" in csv_resp.text
    rep = client.post("/api/nissan/srs/report", json={"wiggle_summary": {"samples": 3, "transitions": 0, "classification": "Activa constante", "events": []}})
    assert rep.status_code == 200 and "B0010-13" in rep.text

    diff_resp = client.post("/api/nissan/srs/diff", json={"hex_a": "5906801013890107", "hex_b": "5906801013880108"}).json()
    assert diff_resp["changed_count"] == 2

    # Pre-VTV / RTO OBD-II Mode 01 01 readiness
    rd = client.get("/api/obd/readiness")
    assert rd.status_code == 200
    assert rd.json()["ok"] is True and rd.json()["vtv_ready"] is True

    # Injectable NRC scenarios: 7F 14 22, 7F 14 33, 7F 14 78 -> 54
    client.post("/api/nissan/srs/sim-scenario?scenario=nrc_22")
    r22 = client.post("/api/nissan/modules/SRS/clear?confirm_srs_clear=true").json()
    assert r22["success"] is False and "7F1422" in r22["raw"]

    client.post("/api/nissan/srs/sim-scenario?scenario=nrc_33")
    r33 = client.post("/api/nissan/modules/SRS/clear?confirm_srs_clear=true").json()
    assert r33["success"] is False and "7F1433" in r33["raw"]

    client.post("/api/nissan/srs/sim-scenario?scenario=nrc_78_ok")
    r78 = client.post("/api/nissan/modules/SRS/clear?confirm_srs_clear=true").json()
    assert r78["success"] is True and "54" in r78["raw"]

    client.post("/api/disconnect")
