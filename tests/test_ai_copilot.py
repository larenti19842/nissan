import ast
import json
from pathlib import Path
from fastapi.testclient import TestClient
import httpx
import pytest

from backend.ai import copilot
from backend.main import app, state


def test_ai_copilot_has_no_hardware_imports():
    """Guardrail Read-Only: copilot.py must never import elm327 or nissan_uds."""
    src = Path("backend/ai/copilot.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    for forbidden in ("elm327", "backend.elm327", "nissan_uds", "backend.nissan_uds"):
        assert not any(forbidden in m for m in imported), f"Forbidden import found: {imported}"


def test_ai_config_sanitizes_api_key_and_preserves_on_empty_update(tmp_path, monkeypatch):
    cfg_path = tmp_path / "ai_config.json"
    monkeypatch.setattr(state, "ai_config_path", cfg_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    client = TestClient(app)
    r1 = client.put(
        "/api/ai/config",
        json={
            "provider": "gemini",
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "model": "gemini-2.5-flash",
            "api_key": "AIzaSySecretTestKey9876",
        },
    )
    assert r1.status_code == 200
    body = r1.json()
    assert body["has_api_key"] is True
    assert "AIzaSySecretTestKey9876" not in json.dumps(body)
    assert body["api_key_masked"].endswith("9876")

    # Updating model without sending api_key preserves the stored key
    r2 = client.put("/api/ai/config", json={"provider": "gemini", "model": "gemini-2.5-pro"})
    assert r2.status_code == 200 and r2.json()["has_api_key"] is True
    loaded = copilot.load_ai_config(cfg_path)
    assert loaded["api_key"] == "AIzaSySecretTestKey9876"

    # GET /api/ai/config never leaks raw key
    r3 = client.get("/api/ai/config")
    assert r3.status_code == 200
    assert "AIzaSySecretTestKey9876" not in r3.text


@pytest.mark.parametrize(
    "provider,base_url,model,api_key",
    [
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-2.5-flash", "gem-key-123456"),
        ("ollama", "http://localhost:11434/v1/", "llama3.1:8b", "ollama"),
        ("openai_compatible", "https://api.openai.com/v1/", "gpt-4o-mini", "sk-proj-test-9999"),
    ],
)
def test_ask_copilot_three_profiles_with_mock_transport(tmp_path, provider, base_url, model, api_key):
    import asyncio

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization", "")
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "Nivel de riesgo: ALTO\n[EVIDENCIA DEL ESCÁNER]\n- B0010-13\n[HIPÓTESIS A VERIFICAR]\n- Conector amarillo"
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    cfg_path = tmp_path / f"{provider}.json"
    copilot.save_ai_config(
        {"provider": provider, "base_url": base_url, "model": model, "api_key": api_key},
        config_path=cfg_path,
    )

    res = asyncio.run(
        copilot.ask_copilot(
            question="Analizar B0010-13",
            context={"dtcs": [{"code": "B0010-13"}]},
            image_data_url="data:image/png;base64,iVBORw0KGgo=",
            config_path=cfg_path,
            transport=transport,
        )
    )
    assert res["ok"] is True
    assert res["read_only"] is True
    assert captured["url"] == f"{base_url.rstrip('/')}/chat/completions"
    assert captured["auth"] == f"Bearer {api_key}"
    user_msg = captured["payload"]["messages"][1]["content"]
    assert isinstance(user_msg, list)
    assert user_msg[1]["type"] == "image_url"
    assert user_msg[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_list_ollama_models_and_offline_connect_error(tmp_path):
    import asyncio

    def ollama_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://localhost:11434/api/tags"
        return httpx.Response(200, json={"models": [{"name": "llama3.1:8b"}, {"name": "qwen2.5:7b"}]})

    models = asyncio.run(
        copilot.list_ollama_models(
            base_url="http://localhost:11434/v1/",
            transport=httpx.MockTransport(ollama_handler),
        )
    )
    assert models == ["llama3.1:8b", "qwen2.5:7b"]

    # Simulate no internet while on ELM327 Wi-Fi (must NOT leak API key)
    def offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Network unreachable for key SUPER_SECRET_9999", request=request)

    cfg_path = tmp_path / "offline.json"
    copilot.save_ai_config(
        {"provider": "gemini", "api_key": "SUPER_SECRET_9999"},
        config_path=cfg_path,
    )
    res = asyncio.run(
        copilot.ask_copilot(
            question="Diagnóstico",
            context={},
            config_path=cfg_path,
            transport=httpx.MockTransport(offline_handler),
        )
    )
    assert res["ok"] is False
    assert "Ollama Local" in res["error"]
    assert "SUPER_SECRET_9999" not in res["error"]


def test_api_ai_analyze_works_disconnected_and_topology_colors(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "db_path", tmp_path / "topo.db")
    monkeypatch.setattr(state, "ai_config_path", tmp_path / "ai.json")
    monkeypatch.setattr(state, "last_modules_scan", [])
    monkeypatch.setattr(state, "mode", "disconnected")

    copilot.save_ai_config(
        {"provider": "ollama", "model": "llama3.1:8b"},
        config_path=state.ai_config_path,
    )

    async def fake_ask_copilot(**kwargs):
        assert "vehicle_profile" in kwargs["context"]
        return {"ok": True, "provider": "ollama", "model": "llama3.1:8b", "answer": "Nivel de riesgo: MEDIO", "read_only": True}

    monkeypatch.setattr("backend.main.ask_copilot", fake_ask_copilot)

    client = TestClient(app)
    # AI analyze works even while disconnected from ELM327
    resp = client.post("/api/ai/analyze", json={"question": "Evaluar historial"})
    assert resp.status_code == 200 and resp.json()["ok"] is True

    # Topology status classification: ok (green), historic (yellow), active (red), offline (gray)
    monkeypatch.setattr(
        state,
        "last_modules_scan",
        [
            {"id": "ECM", "name": "ECM", "tx": "7E0", "rx": "7E8", "reachable": True, "dtcs": []},
            {
                "id": "SRS",
                "name": "SRS",
                "tx": "752",
                "rx": "772",
                "reachable": True,
                "dtcs": [{"code": "B0010-13", "test_failed": False}],
            },
            {
                "id": "ABS",
                "name": "ABS",
                "tx": "740",
                "rx": "760",
                "reachable": True,
                "dtcs": [{"code": "C1109-16", "test_failed": True}],
            },
            {"id": "BCM", "name": "BCM", "tx": "745", "rx": "765", "reachable": False, "dtcs": []},
        ],
    )
    topo = client.get("/api/nissan/topology").json()
    by_id = {n["id"]: n for n in topo["nodes"]}
    assert by_id["ECM"]["status"] == "ok"
    assert by_id["SRS"]["status"] == "historic"
    assert by_id["ABS"]["status"] == "active"
    assert by_id["BCM"]["status"] == "offline"
    assert by_id["EPS"]["status"] == "offline"


def test_deep_inspect_updates_srs_node_in_topology(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "db_path", tmp_path / "srs_topo.db")
    monkeypatch.setattr(state, "last_modules_scan", [])
    client = TestClient(app)
    assert client.post("/api/connect", json={"mode": "simulator"}).status_code == 200

    # Deep inspect with active fault -> SRS node becomes active (red)
    d1 = client.post("/api/nissan/srs/deep-inspect")
    assert d1.status_code == 200
    topo1 = client.get("/api/nissan/topology").json()
    srs1 = next(n for n in topo1["nodes"] if n["id"] == "SRS")
    assert srs1["status"] == "active"
    assert srs1["dtc_count"] == 1

    # Toggle simulator SRS fault to historical (TestFailed=False) and re-run deep-inspect -> historic (yellow)
    assert client.post("/api/nissan/srs/sim-toggle").status_code == 200
    d2 = client.post("/api/nissan/srs/deep-inspect")
    assert d2.status_code == 200
    topo2 = client.get("/api/nissan/topology").json()
    srs2 = next(n for n in topo2["nodes"] if n["id"] == "SRS")
    assert srs2["status"] == "historic"
    assert srs2["active_dtc_count"] == 0

    client.post("/api/disconnect")
