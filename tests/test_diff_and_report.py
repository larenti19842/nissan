from backend.diagnostics import run_automated_diagnostics
from backend.diff_tool import capture_to_csv, diff_hex_records
from backend.report_builder import build_forensic_txt_report


def test_diff_hex_records_detects_deltas_and_bits():
    res = diff_hex_records("59 06 80 10 13 89 01 07", "59 06 80 10 13 88 01 0A")
    assert res["changed_count"] == 2
    assert res["changed_offsets"] == [5, 7]
    row5 = res["rows"][5]
    assert row5["delta"] == -1
    assert row5["xor_hex"] == "0x01"
    assert row5["changed_bits"] == ["bit0"]
    row7 = res["rows"][7]
    assert row7["delta"] == 3


def test_capture_to_csv_and_txt_report():
    capture = {
        "timestamp": "2026-11-28T00:10:00",
        "tx": "752",
        "rx": "772",
        "session_used": "10 03",
        "battery_voltage": 12.45,
        "ignition_state": "KOEO (Contacto ON, Motor detenido)",
        "ecm_vin": "3N1CP5AD8NL000000",
        "availability_mask": "0xFF",
        "ecu_info": [{"did": "F190", "label": "VIN guardado", "value": "3N1CP5AD8NL000000", "hex": "334E"}],
        "supported_info": {"availability_mask_hex": "0xFF", "supported_status_bits": ["TestFailed"], "b0011_entries": []},
        "dtcs": [{
            "code": "B0010-13",
            "description": "Airbag acompañante",
            "status_hex": "0x89",
            "status_bits": ["TestFailed (Falla activa ahora)", "ConfirmedDTC"],
            "snapshot_raw": "772 10 0E 59 04 ...",
            "extended_raw": "772 07 59 06 ...",
        }],
        "raw_dtc": "772 07 59 02 FF 80 10 13 89",
        "raw_19_0a": "772 ...",
        "raw_19_03": "772 ...",
    }
    csv_text = capture_to_csv(capture)
    assert "battery_voltage" in csv_text and "B0010-13" in csv_text

    txt = build_forensic_txt_report(
        capture,
        wiggle_summary={"samples": 5, "transitions": 2, "classification": "Intermitente (2 transición/es)", "events": [{"ts": "00:10:02", "label": "Toqué mazo", "test_failed": False}]},
    )
    assert "COINCIDE" in txt
    assert "Intermitente (2 transición/es)" in txt
    assert "[VERIFICADO]" in txt and "[NO VERIFICADO]" in txt


def test_diagnostics_gives_b0010_specific_guidance():
    rep_active = run_automated_diagnostics(
        {"ecu_voltage": 12.5, "rpm": 0, "coolant_temp": 30, "stft_b1": 0.0, "ltft_b1": 0.0},
        {"stored": [], "pending": []},
        [{"id": "SRS", "name": "SRS / Airbag (ACU)", "dtcs": [{"code": "B0010-13", "base_code": "B0010", "test_failed": True, "description": "Airbag acompañante", "status_text": "Activo"}]}],
    )
    srs_active = next(f for f in rep_active["findings"] if "B0010-13" in f["title"])
    assert "guantera" in srs_active["detail"] and "clockspring" not in srs_active["detail"].lower()
    assert "mínimo 10 min" in srs_active["detail"]
    assert "ACTIVA" in srs_active["detail"]

    rep_hist = run_automated_diagnostics(
        {"ecu_voltage": 12.5, "rpm": 0, "coolant_temp": 30, "stft_b1": 0.0, "ltft_b1": 0.0},
        {"stored": [], "pending": []},
        [{"id": "SRS", "name": "SRS / Airbag (ACU)", "dtcs": [{"code": "B0010-13", "base_code": "B0010", "test_failed": False, "description": "Airbag acompañante", "status_text": "Confirmado"}]}],
    )
    srs_hist = next(f for f in rep_hist["findings"] if "B0010-13" in f["title"])
    assert "histórica/intermitente" in srs_hist["detail"]


def test_full_html_pdf_report_endpoint_works_offline_and_includes_sections(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app, state

    monkeypatch.setattr(state, "db_path", tmp_path / "pdf_report.db")
    monkeypatch.setattr(state, "mode", "disconnected")
    monkeypatch.setattr(state, "last_srs_capture", None)
    monkeypatch.setattr(state, "last_modules_scan", [])

    client = TestClient(app)
    # Seed profile with potential HTML injection characters to verify escaping
    client.put(
        "/api/vehicle/profile",
        json={
            "vin_chassis": "94DFCAP15NB208318",
            "plate": "AF538BO",
            "odometer_km": 45500,
            "service_notes": "Test <script>alert(1)</script> airbag",
        },
    )

    # Connect simulator briefly to persist modules + SRS deep capture, then disconnect
    assert client.post("/api/connect", json={"mode": "simulator"}).status_code == 200
    assert client.post("/api/diagnostics/auto").status_code == 200
    assert client.post("/api/nissan/srs/deep-inspect").status_code == 200
    assert client.post("/api/disconnect").status_code == 200
    monkeypatch.setattr(state, "last_srs_capture", None)
    monkeypatch.setattr(state, "last_modules_scan", [])

    # Should still render full HTML report offline from SQLite history
    resp = client.get("/api/report/full-html?autoprint=true")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    html = resp.text
    assert "94DFCAP15NB208318" in html
    assert "AF538BO" in html
    assert "B0010-13" in html
    assert "[NO VERIFICADO]" in html
    assert "10 minutos" in html
    assert "window.print()" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
