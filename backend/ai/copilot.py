"""
Read-Only Multi-Provider AI Copilot for Nissan Kicks 1.6 Advance MT 2022 (P15 · Brasil · HR16DE).
Supports Gemini API (OpenAI-compatible endpoint, free tier default), Ollama Local (100% offline),
and any generic OpenAI-compatible server via async httpx.

CRITICAL SAFETY GUARDRAIL:
This module MUST remain strictly read-only. It NEVER imports ELM327Client or nissan_uds,
NEVER touches the CAN bus, and NEVER executes DTC clear commands.
"""

import json
import os
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_AI_CONFIG_PATH = BASE_DIR / "data" / "ai_config.json"
DEFAULT_ENV_PATH = BASE_DIR / ".env"

AI_PROFILES: dict[str, dict[str, str]] = {
    "gemini": {
        "label": "Gemini API (Google AI Studio — Capa Gratuita)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "default_model": "gemini-2.5-flash",
        "env_key": "GEMINI_API_KEY",
        "default_api_key": "",
        "requires_key": "true",
    },
    "ollama": {
        "label": "Ollama Local (100 % Offline)",
        "base_url": "http://localhost:11434/v1/",
        "default_model": "llama3.1:8b",
        "env_key": "OLLAMA_API_KEY",
        "default_api_key": "ollama",
        "requires_key": "false",
    },
    "openai_compatible": {
        "label": "OpenAI / Compatible Genérico (ChatGPT, llama.cpp, LM Studio)",
        "base_url": "https://api.openai.com/v1/",
        "default_model": "gpt-4o-mini",
        "env_key": "OPENAI_API_KEY",
        "default_api_key": "",
        "requires_key": "true",
    },
}

COPILOT_SYSTEM_PROMPT = """Eres un ingeniero especialista en diagnóstico automotriz dedicado exclusivamente al **Nissan Kicks 1.6 Advance MT 2022 (plataforma P15 · Brasil · motor HR16DE 1.6L manual, sin CVT, sin radar ADAS Exclusive, sin SGW)**.
En este vehículo concreto, la central SRS verificada es Bosch 0285015638 (software NID0a, CAN TX 0x752 / RX 0x772, availability mask 0x09) y ni el ECM (0902) ni el SRS (22 F190) tienen VIN grabado de fábrica (devuelven ceros).

REGLAS ESTRICTAS DE RESPUESTA (en español):
1. Modo SOLO LECTURA: Nunca sugieras comandos de programación (`10 02`), acceso de seguridad (`27`), escritura (`2E`/`2F`/`31`) ni borrado prematuro (`14 FF FF FF` o `04`) sin resolver la causa física antes.
2. CERO DATOS INVENTADOS: Prohibido inventar DIDs de resistencia de squibs, fórmulas de Ohmios, números de pines, colores de cables ni esquemas eléctricos no provistos en el JSON de contexto.
3. ESTRUCTURA OBLIGATORIA DE SALIDA:
   - **Nivel de riesgo:** `ALTO` / `MEDIO` / `BAJO` (justificado en 1 línea).
   - **`[EVIDENCIA DEL ESCÁNER]`:** hechos exactos observados en las capturas/telemetría/perfil recibidos.
   - **`[HIPÓTESIS A VERIFICAR]`:** causas probables ordenadas de mayor a menor probabilidad, marcando claramente lo que requiere inspección visual en el vehículo.
   - **Pasos físicos seguros:** si involucra SRS/Airbag, exige SIEMPRE: llave en OFF, desconexión del borne negativo (-) de la batería 12 V, espera mínima de 10 minutos antes de tocar conectores amarillos, PROHIBIDO medir el inflador/squib con multímetro, PROHIBIDO enchufar/desenchufar conectores SRS con batería conectada, PROHIBIDO circular con resistencia de prueba 2.2 Ohm instalada, y mantener cara/cuerpo fuera de la zona de despliegue al reconectar.
"""


def _resolve_config_path(config_path: Optional[Path] = None) -> Path:
    return Path(config_path) if config_path is not None else DEFAULT_AI_CONFIG_PATH


def _read_dotenv_var(var_name: str, env_path: Path = DEFAULT_ENV_PATH) -> str:
    if not var_name:
        return ""
    env_val = os.environ.get(var_name, "").strip()
    if env_val:
        return env_val
    if not env_path.exists():
        return ""
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == var_name:
                return v.strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


def _mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s or s == "ollama":
        return ""
    if len(s) <= 6:
        return "*" * len(s)
    return f"{s[:3]}...{s[-4:]}"


def _scrub_secret(text: str, secret: str) -> str:
    if not text:
        return ""
    cleaned = str(text)
    if secret and len(secret) > 4 and secret != "ollama":
        cleaned = cleaned.replace(secret, "[REDACTED_API_KEY]")
    return cleaned


def load_ai_config(
    config_path: Optional[Path] = None, env_path: Path = DEFAULT_ENV_PATH
) -> dict[str, Any]:
    """Load local AI configuration from data/ai_config.json with .env / env var fallback."""
    path = _resolve_config_path(config_path)
    stored: dict[str, Any] = {}
    if path.exists():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            stored = {}

    provider = str(stored.get("provider") or "gemini").strip()
    if provider not in AI_PROFILES:
        provider = "gemini"
    profile = AI_PROFILES[provider]

    base_url = str(stored.get("base_url") or profile["base_url"]).strip()
    model = str(stored.get("model") or profile["default_model"]).strip()

    api_key = str(stored.get("api_key") or "").strip()
    key_source = "config" if api_key else ""
    if not api_key:
        env_key = _read_dotenv_var(profile["env_key"], env_path=env_path)
        if env_key:
            api_key = env_key
            key_source = "env"
        elif profile["default_api_key"]:
            api_key = profile["default_api_key"]
            key_source = "default"

    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "key_source": key_source,
    }


def save_ai_config(updates: dict[str, Any], config_path: Optional[Path] = None) -> dict[str, Any]:
    """Save local AI configuration to data/ai_config.json without overwriting an existing key with empty string."""
    path = _resolve_config_path(config_path)
    current = load_ai_config(path)

    provider = str(updates.get("provider") or current["provider"]).strip()
    if provider not in AI_PROFILES:
        raise ValueError(f"Proveedor IA no soportado: {provider}")
    profile = AI_PROFILES[provider]

    base_url = str(updates.get("base_url") or profile["base_url"]).strip()
    model = str(updates.get("model") or profile["default_model"]).strip()

    incoming_key = updates.get("api_key")
    if incoming_key is not None and str(incoming_key).strip():
        api_key = str(incoming_key).strip()
    elif updates.get("clear_api_key"):
        api_key = ""
    elif provider == current["provider"] and current.get("key_source") == "config":
        api_key = current.get("api_key", "")
    elif provider == "ollama":
        api_key = "ollama"
    else:
        api_key = ""

    to_store = {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_store, indent=2, ensure_ascii=False), encoding="utf-8")
    return load_ai_config(path)


def sanitize_ai_config_for_ui(cfg: dict[str, Any]) -> dict[str, Any]:
    """Never expose raw API keys to the frontend or logs."""
    raw_key = str(cfg.get("api_key") or "").strip()
    provider = cfg.get("provider", "gemini")
    has_key = bool(raw_key and (provider != "ollama" or raw_key == "ollama"))
    return {
        "provider": provider,
        "base_url": cfg.get("base_url", ""),
        "model": cfg.get("model", ""),
        "has_api_key": has_key,
        "api_key_masked": _mask_secret(raw_key),
        "key_source": cfg.get("key_source", ""),
        "profiles": {
            k: {
                "label": v["label"],
                "base_url": v["base_url"],
                "default_model": v["default_model"],
                "requires_key": v["requires_key"] == "true",
            }
            for k, v in AI_PROFILES.items()
        },
    }


def _ollama_root_from_base_url(base_url: str) -> str:
    parsed = urlparse((base_url or "http://localhost:11434/v1/").strip())
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return "http://localhost:11434"


async def list_ollama_models(
    base_url: str = "http://localhost:11434",
    timeout: float = 4.0,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> list[str]:
    """Query Ollama local /api/tags endpoint to list installed offline models."""
    root = _ollama_root_from_base_url(base_url)
    url = f"{root}/api/tags"
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
        models = [m.get("name", "") for m in (data.get("models") or []) if m.get("name")]
        return models
    except httpx.ConnectError as exc:
        raise RuntimeError(
            f"No se pudo conectar con Ollama local en {root}. Verifica que Ollama esté iniciado."
        ) from exc
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"Tiempo de espera agotado al consultar Ollama en {root}.") from exc
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(f"Ollama devolvió HTTP {exc.response.status_code}.") from exc


def _extract_reply_text(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    content = msg.get("content", "")
    if isinstance(content, list):
        parts = [p.get("text", "") for p in content if isinstance(p, dict) and p.get("text")]
        return "\n".join(parts).strip()
    return str(content).strip()


async def ask_copilot(
    question: str,
    context: dict[str, Any],
    image_data_url: Optional[str] = None,
    config_override: Optional[dict[str, Any]] = None,
    config_path: Optional[Path] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    timeout: float = 45.0,
) -> dict[str, Any]:
    """
    Send diagnostic context (and optional base64 image) to the configured OpenAI-compatible
    endpoint using async httpx. Strictly read-only: never accesses hardware.
    """
    q = (question or "").strip()
    if not q:
        raise ValueError("La consulta para el Copiloto IA está vacía.")

    cfg = load_ai_config(config_path)
    if config_override:
        for k in ("provider", "base_url", "model", "api_key"):
            if config_override.get(k):
                cfg[k] = str(config_override[k]).strip()

    provider = cfg.get("provider", "gemini")
    base_url = str(cfg.get("base_url") or AI_PROFILES["gemini"]["base_url"]).rstrip("/")
    model = str(cfg.get("model") or AI_PROFILES["gemini"]["default_model"]).strip()
    api_key = str(cfg.get("api_key") or ("ollama" if provider == "ollama" else "")).strip()

    if provider != "ollama" and not api_key:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "error": (
                f"Falta configurar la API Key para '{provider}'. Ingresa tu clave en Configuración IA "
                "o cambia al perfil Ollama Local (100 % offline)."
            ),
        }

    context_json = json.dumps(context or {}, ensure_ascii=False, indent=2)
    user_text = (
        f"Consulta del usuario:\n{q}\n\n"
        f"Contexto técnico capturado (JSON read-only):\n```json\n{context_json}\n```"
    )

    if image_data_url and str(image_data_url).startswith("data:image/"):
        user_content: Any = [
            {"type": "text", "text": user_text},
            {"type": "image_url", "image_url": {"url": str(image_data_url)}},
        ]
    else:
        user_content = user_text

    endpoint = f"{base_url}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": COPILOT_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.2,
    }

    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()

        answer = _extract_reply_text(data)
        if not answer:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "error": "El proveedor IA respondió sin texto útil en choices[0].message.content.",
            }
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "answer": answer,
            "read_only": True,
        }
    except httpx.ConnectError as exc:
        offline_hint = (
            "Si estás conectado al Wi-Fi del scanner ELM327 (192.168.0.10) sin salida a internet, "
            "cambiá al perfil 'Ollama Local (100 % Offline)' o reconectate a internet."
            if provider != "ollama"
            else f"Verificá que Ollama esté corriendo en {base_url}."
        )
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "error": _scrub_secret(f"Sin conexión con el servidor IA ({exc}). {offline_hint}", api_key),
        }
    except httpx.TimeoutException:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "error": f"Tiempo de espera agotado al consultar {provider} ({model}).",
        }
    except httpx.HTTPStatusError as exc:
        detail = _scrub_secret(exc.response.text[:300], api_key)
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "error": f"Error HTTP {exc.response.status_code} desde {provider}: {detail}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "error": _scrub_secret(f"Error inesperado consultando Copiloto IA: {exc}", api_key),
        }
