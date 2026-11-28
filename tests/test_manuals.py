from fastapi.testclient import TestClient
from backend.main import app


def test_manuals_static_assets_and_mandatory_safety_content():
    client = TestClient(app)

    idx = client.get("/")
    assert idx.status_code == 200
    assert 'data-tab="manuals"' in idx.text
    assert "/static/manuals.js" in idx.text

    js = client.get("/static/manuals.js")
    assert js.status_code == 200
    text = js.text

    # Mandatory pyrotechnic safety rules
    assert "10 minutos" in text
    assert "borne negativo" in text
    assert "PROHIBIDO" in text and "multímetro" in text
    assert "2.2 Ω" in text
    assert "JAMÁS debe quedar colocada para circular" in text
    assert "[VERIFICAR EN EL VEHÍCULO]" in text

    # Coherence with actual codebase & UI names
    for token in (
        "data/can_profile.json",
        "logs/srs_audit.jsonl",
        "srs_guard.py",
        "Descubrir Bus CAN (Solo Lectura)",
        "Inspección Profunda SRS",
        "Comparador Forense Byte-a-Byte (Diff)",
        "Exportar Constancia (.txt)",
        "/api/telemetry/pause",
    ):
        assert token in text, f"Missing expected manual reference: {token}"
