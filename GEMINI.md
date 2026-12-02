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
  report_builder.py  # build_forensic_txt_report y build_forensic_html_report (A4 PDF)
  storage.py         # Persistencia local SQLite (data/kicks.db): perfil vehículo e historial
  simulator.py       # NissanKicksSimulator: mock ELM327 completo para tests
  ai/
    copilot.py       # Copiloto IA estrictamente Read-Only (Gemini/Ollama/OpenAI vía httpx)

tests/
  conftest.py                         # Aislamiento autouse hacia tmp_path (data/ y logs/ protegidos)
  test_api_endpoints.py               # Flujo completo FastAPI + simulador
  test_diff_and_report.py             # diff_tool, report_builder TXT/HTML-PDF, guía diagnóstica
  test_elm327_nrc.py                  # NRC 0x78, timeouts parciales/vacíos, fail-fast TCP, ATSP6/ATH1
  test_isotp.py                       # Ensamblado ISO-TP: single/multi frame, filtrado NRC78
  test_manuals.py                     # Presencia de contenido crítico en manuals.js
  test_srs_guard.py                   # Bloqueos, normalización, pausa de telemetría en clear SRS
  test_uds_decoders.py                # Parseo UDS Service 19 (01/02/03/04/06/0A), reintento 3E00
  test_vehicle_profile_and_storage.py # Perfil local Kicks Advance MT y SQLite scan_sessions
  test_ai_copilot.py                  # Copiloto IA Read-Only (mocks httpx) y Topología CAN
```

### Estado en `AppState` (singleton FastAPI, `backend/main.py`)

| Atributo | Tipo | Descripción |
|---|---|---|
| `busy_exclusive` | `asyncio.Lock` | Exclusión mutua entre todos los endpoints que acceden al ELM327 |
| `telemetry_paused` | `bool` | Pausado automáticamente durante operaciones SRS (monitor, inspect, clear) |
| `last_srs_capture` | `Optional[dict]` | Última captura de Inspección Profunda SRS |
| `last_modules_scan` | `list[dict]` | Último barrido multi-módulo CAN (sincronizado también tras deep-inspect) |
| `raw_target` | `Optional[tuple[str, Optional[str]]]` | Target lógico de consola; hardware restaurado a `7DF` al salir de `/api/raw` |
| `raw_vin_resp` | `str` | Última respuesta cruda de `0902` (diagnóstico cuando ECM devuelve ceros o `NO DATA`) |
| `db_path` | `Optional[Path]` | Ruta de SQLite (`None` → `data/kicks.db`; inyectable en tests) |
| `ai_config_path` | `Optional[Path]` | Ruta de config IA (`None` → `data/ai_config.json`; inyectable en tests) |

> **Nota:** el perfil CAN **no es un atributo de `AppState`**. Se persiste en
> `data/can_profile.json` y se lee/escribe con `load_can_profile()` /
> `save_can_profile()` definidas en `backend/nissan_uds.py`.

---

## IDs CAN del módulo SRS

El par CAN SRS por defecto es **TX `0x752` / RX `0x772`** (Nissan Kicks P15
Brasil/Mercosur) — `[VERIFICADO en capturas reales 2026-11-28 y 2026-12-01]`.
Este par es configurable y persistido en `data/can_profile.json`.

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

- **Vehículo:** Nissan Kicks 1.6 Advance MT 2022 — P15 — HR16DE 1.6L — Brasil/Mercosur (sin CVT, sin ADAS Exclusive, sin SGW)
- **Protocolo CAN fijado:** `ATSP6` (ISO 15765-4 CAN 11-bit 500 kbps); no hacer fallback a `ATSP0` si `0100` da `NO DATA`.
- **SRS ACU TX/RX por defecto:** `0x752` / `0x772` `[VERIFICADO: respuesta positiva 0x54 y lectura UDS completa en capturas reales 2026-11-28 / 2026-12-01]`
- **Central SRS instalada:** Part Number `988205R10A` (`F187`), Proveedor `1R01` (`F18A`), Software Bosch `0285015638` (`F194`) / `NID0a` (`F195`) `[VERIFICADO]`
- **Comportamiento UDS verificado de la Bosch ACU:**
  - Sesión extendida `10 03` (`50 03`) y `3E 00` (`7E 00`) soportados `[VERIFICADO]`.
  - `19 02 09` soportado (`availability_mask = 0x09`: bits `TestFailed` + `ConfirmedDTC`); responde primero `7F 19 78` (`ResponsePending`) y luego `59 02 09 ...` (requiere `ATAT0` en `set_can_target()`) `[VERIFICADO]`.
  - `19 04` (Freeze Frame) soportado (`Rec 0x01`, `DID 1000` 3B u24 = posible odómetro `[INFERIDO]`, `DID 1001` `[NO VERIFICADO]`) `[VERIFICADO]`.
  - `19 01 FF`, `19 03`, `19 0A` devuelven NRC `0x12`; `19 06` vacío/no soportado `[VERIFICADO]`.
  - `14 FF FF FF` soportado: responde `7F 14 78` + `0x54` `[VERIFICADO: borrado real 2026-12-01]`.
  - VIN de fábrica: ECM (`0902`) y SRS (`22 F190`) devuelven ceros (`0x00` / `00000000000000000`) `[VERIFICADO]` → usar perfil local en `data/kicks.db`.
- **DTC de referencia:** `B0010-13` (bytes UDS `80 10 13`) — Circuit Open — squib del airbag frontal del acompañante, Stage 1
- **ELM327:** WiFi económico (`192.168.0.10:35000`), 1 sola sesión TCP simultánea; desactivar "Conectar automáticamente" en otras redes Wi-Fi de Windows o fijar IP estática `192.168.0.11 / 255.255.255.0`.
