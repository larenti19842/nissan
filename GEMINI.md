# Nissan Kicks 2022 MT PRO — ELM327 WiFi Scanner

## Descripción del proyecto

Escáner de diagnóstico automotriz **dedicado exclusivamente a Nissan Kicks 1.6 Advance MT 2022**
(plataforma P15, Brasil/Mercosur, motor HR16DE 1.6L, sin CVT, sin radar ADAS Exclusive,
sin SGW). Usa un adaptador ELM327 WiFi conectado al puerto OBD-II del vehículo y se
comunica mediante UDS ISO 14229-1 sobre ISO-TP ISO 15765-2 con CAN 11-bit a 500 kbps.

**Falla activa de referencia:** `B0010-13` — Passenger Frontal Stage 1
Deployment Control – Circuit Open (SRS ACU, ID CAN `0x752`, respuesta `0x772`).

**Hardware de diagnóstico:** ELM327 WiFi en `192.168.0.10:35000`.
> **NUNCA** conectarse a esa IP en tests automatizados. Usar el simulador
> (`backend/simulator.py`) siempre.

---

## Arquitectura

```
static/
  index.html         # SPA principal (una sola página)
  app.js             # Lógica de UI: WebSocket, fetch, tabs, monitor SRS
  manuals.js         # Módulo Manuales: uso de la app + revisión física SRS
  styles.css         # Estilos + @media print

backend/
  main.py            # FastAPI app, endpoints REST, WebSocket /ws/telemetry
  elm327.py          # ELM327Client: asyncio TCP, lock exclusivo, ISO-TP TX/RX
  obd_protocol.py    # reassemble_isotp_detailed, parse_service_19, decoders UDS
  nissan_uds.py      # Funciones de alto nivel: clear_module_dtcs_uds,
                     #   monitor_srs_live_once, inspect_srs_deep,
                     #   _read_single_did, load_can_profile, save_can_profile
  srs_guard.py       # validate_srs_uds_command, is_srs_target, normalize_command,
                     #   log_srs_audit — guard de seguridad y audit log
  diagnostics.py     # Interpretación de DTCs y guía contextual B0010-xx
  diff_tool.py       # Comparador byte a byte de capturas HEX
  report_builder.py  # Exporta TXT forense y CSV de capturas
  storage.py         # Persistencia local SQLite (data/kicks.db): perfil vehículo e historial
  simulator.py       # NissanKicksSimulator: mock ELM327 completo para tests
  ai/
    copilot.py       # Copiloto IA estrictamente Read-Only (Gemini/Ollama/OpenAI vía httpx)

tests/
  test_api_endpoints.py             # Flujo completo FastAPI + simulador
  test_diff_and_report.py           # diff_tool, report_builder, guía diagnóstica
  test_elm327_nrc.py                # NRC 0x78, timeout, restauración de header CAN
  test_isotp.py                     # Ensamblado ISO-TP: single/multi frame, edge cases
  test_manuals.py                   # Presencia de contenido crítico en manuals.js
  test_srs_guard.py                 # Bloqueos, normalización, aislamiento de consola
  test_uds_decoders.py              # Parseo de respuestas UDS Service 19 y sesiones
  test_vehicle_profile_and_storage.py # Perfil local Kicks Advance MT y SQLite scan_sessions
  test_ai_copilot.py                # Copiloto IA Read-Only (mocks httpx) y Topología CAN
```

### Estado en `AppState` (singleton FastAPI, `backend/main.py`)

| Atributo | Tipo | Descripción |
|---|---|---|
| `busy_exclusive` | `asyncio.Lock` | Exclusión mutua entre todos los endpoints |
| `telemetry_paused` | `bool` | Pausado automáticamente durante operaciones SRS |
| `last_srs_capture` | `Optional[dict]` | Última trama del monitor SRS |
| `raw_target` | `Optional[tuple[str, Optional[str]]]` | Target lógico de consola; restaurado a `7DF` al salir de `/api/raw` |

> **Nota:** el perfil CAN **no es un atributo de `AppState`**. Se persiste en
> `data/can_profile.json` y se lee/escribe con `load_can_profile()` /
> `save_can_profile()` definidas en `backend/nissan_uds.py`.

---

## IDs CAN del módulo SRS

El par CAN SRS por defecto es **TX `0x752` / RX `0x772`** (Nissan Kicks P15
Mercosur/Argentina). Este par es el punto de partida, pero es **configurable y
persistido en `data/can_profile.json`**. Marcar como `[NO VERIFICADO EN EL
VEHÍCULO]` hasta que la primera captura real confirme la respuesta de `0x772`.

IDs habilitados en `SRS_CAN_IDS` (definidos en `srs_guard.py`):
`752`, `772`, `770`, `778`, `768`, `76C`.

---

## Comandos de desarrollo

```powershell
# Tests — SIEMPRE contra el simulador, NUNCA contra 192.168.0.10
python -m pytest -v

# Verificación de sintaxis JS — obligatoria antes de cada commit con cambios JS
node --check static/app.js
node --check static/manuals.js

# Iniciar servidor local (modo Wi-Fi: ELM327 físico; modo offline: simulador)
start.bat
```

**Regla:** toda la suite `python -m pytest -v` debe pasar antes de cualquier
commit. Cada nueva funcionalidad requiere al menos un test nuevo.

---

## Convenciones del código

### Python / Backend

- Todo acceso al ELM327 pasa por `ELM327Client` bajo `state.busy_exclusive`.
- Toda comunicación con IDs SRS debe pasar por `validate_srs_uds_command()`
  de `srs_guard.py`.
- `expected_rx` siempre se filtra estrictamente en `reassemble_isotp_detailed`
  (nunca omitir el parámetro ni pasar `None`).
- `confirm_srs_clear=True` es obligatorio en `clear_module_dtcs_uds()` para
  cualquier llamada al módulo SRS (firma real:
  `clear_module_dtcs_uds(client, module_id, ..., confirm_srs_clear=False)`).
- Nunca usar `10 02` (sesión de programación) ni `27` (security access) al SRS.
- `state.telemetry_paused` debe setearse en `True` antes de cualquier
  operación SRS y restaurarse en el bloque `finally`.

### JavaScript / Frontend

- Usar `fetch` con `await` para todos los endpoints REST.
- `stopSrsMonitor()` debe llamarse con `await` en el handler de desconexión.
- Todos los bloques `try/finally` del monitor SRS deben restaurar el estado UI.
- Los comandos de consola que llegan al backend pasan por `/api/raw`,
  que restaura el adaptador a `7DF` en su propio `finally`.

### Seguridad SRS (ver también `.agents/rules/srs-safety.md`)

- Función guard: `validate_srs_uds_command(cmd, tx_id, rx_id, ...)` —
  devuelve `(allowed: bool, reason: str)`.
- Servicios bloqueados hacia SRS: `2E`, `2F`, `31`, `34`, `36`, `37`, `27`,
  `11`, `10 02`.
- Servicio `22` restringido a DIDs `F180–F19F` (identificación de módulo).
  El guard valida solo el **primer DID** de la trama; el multi-DID (ej.
  `22 F1 90 01 00`) queda bloqueado por caer fuera del rango.
- Servicio `14 FF FF FF` requiere `confirm_srs_clear=True`.
- Toda acción SRS se registra en `logs/srs_audit.jsonl` vía `log_srs_audit()`.

---

## Archivos excluidos de VCS (`.gitignore`)

```
logs/
data/
__pycache__/
*.pyc
.env
*.egg-info/
dist/
.pytest_cache/
```

> **IMPORTANTE:** `logs/` y `data/` contienen VINs reales, trazas CAN y
> perfiles de módulos. Nunca deben commitearse.

---

## Notas de plataforma

- **Vehículo:** Nissan Kicks 2022 MT — P15 — HR16DE 1.6L — Mercosur/Argentina
- **SRS ACU TX/RX por defecto:** `0x752` / `0x772` `[VERIFICADO: respuesta positiva 0x54 en captura real 2026-11-28]`
- **DTC activo:** `B0010-13` (bytes UDS `80 10 13`) — Circuit Open — squib del
  airbag frontal del acompañante, Stage 1
- **ELM327:** WiFi económico, sin DHCP fijo; configurar IP estática Windows
  `192.168.0.11 / 255.255.255.0` si el adaptador no asigna por DHCP
