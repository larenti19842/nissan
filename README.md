# Nissan Kicks 1.6 Advance MT 2022 — PRO Scanner ELM327 WiFi

Aplicación web de diagnóstico automotriz **dedicada exclusivamente a Nissan Kicks 1.6 Advance MT 2022** (plataforma P15 · Brasil/Mercosur · motor HR16DE 1.6L manual, sin CVT, sin radar ADAS Exclusive y sin SGW) mediante adaptadores **ELM327 WiFi** (`192.168.0.10:35000`) y protocolo UDS ISO 14229-1 sobre ISO-TP ISO 15765-2 (CAN 11-bit 500 kbps fijado en `ATSP6`).

---

## Características principales

- **Telemetría en Tiempo Real (WebSocket):** RPM, velocidad, refrigerante (ECT), aire de admisión (IAT), MAF, MAP, avance, mariposa (TPS), carga del motor, ajustes STFT/LTFT y voltaje de batería/ECU.
- **Diagnóstico Automatizado:** Evalúa carga de alternador/batería, temperatura de refrigerante, mezcla aire/combustible, DTCs OBD-II y sondeo multi-módulo CAN con puntaje de salud y recomendaciones específicas para HR16DE / SRS.
- **Escáner Multi-Módulo UDS (8 módulos CAN):**
  - `ECM (7E0/7E8)` · `ABS/VDC (740/760)` · `SRS/Airbag Bosch 988205R10A (752/772)` · `HVAC (744/764)` · `BCM (745/765)` · `EPS (742/762)` · `METER (743/763)` · `IPDM (74D/76D)`.
- **Mapa Visual de Topología CAN (SVG interactivo):** Diagrama del bus CAN 11-bit 500 kbps coloreado automáticamente según el último escaneo (verde = 0 DTCs, amarillo = histórico `TestFailed=0`, rojo = activo `TestFailed=1`, gris = sin respuesta) y detalle al hacer clic en cada módulo.
- **Inspección Forense SRS y Evidencia:**
  - Lee identificación estándar `22 F1xx` (`F187` Part Number, `F18A`, `F18C`, `F190`, `F194`, `F195`), DTCs `19 02 09/FF/08` (con manejo de `NRC 0x78 ResponsePending` + `ATAT0`), Freeze Frame `19 04` (con decodificación `[INFERIDO]` de `DID 1000`), `19 0A` y `19 03`.
  - Comparador byte-a-byte (`Diff 19 04 / 19 06`), exportación JSON / CSV, **Constancia Técnica (`.txt`)** e **Informe Técnico Completo A4 imprimible a PDF** (`/api/report/full-html`, disponible también offline).
- **Perfil Local del Vehículo + Historial SQLite (`data/kicks.db`):** Permite guardar VIN de chasis manual (útil porque ECM `0902` y SRS `F190` vienen sin VIN grabado de fábrica), patente, kilometraje y notas, además de consultar y cargar capturas históricas en el comparador Diff. *(Excluido de Git por `.gitignore`).*
- **Copiloto IA Read-Only Multi-Proveedor (`backend/ai/copilot.py`):** Soporta **Gemini API** (capa gratuita por defecto), **Ollama Local (100 % offline)** y cualquier servidor **OpenAI-compatible** vía `httpx`. Sin acceso al hardware (`ELM327Client`) ni al bus CAN; interpreta capturas JSON, telemetría y fotos locales respetando reglas de seguridad SRS.
- **Guard de Seguridad SRS (`srs_guard.py`):** Bloquea servicios de escritura/programación (`2E`, `2F`, `31`, `34`, `36`, `37`, `27`, `11`, `10 02`), restringe `22` a DIDs `F180–F19F`, exige confirmación explícita para `14 FF FF FF`, pausa la telemetría durante operaciones SRS y audita todo en `logs/srs_audit.jsonl`.
- **Manuales Offline Integrados:** Guía de uso de la app, configuración Wi-Fi estática en Windows y manual de revisión física segura para `B0010-13` con checklist obligatorio (batería desconectada mínimo **10 minutos**).
- **Modo Simulador:** Simula el vehículo completo (`B0010-13` activo/histórico, escenarios NRC `0x22`, `0x33`, `0x78 → 0x54`, topología e informes) sin conectarse al auto real.

---

## Cómo usar

1. Ejecutá `start.bat` (o `python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000`).
2. Abrí `http://localhost:8000` en tu navegador.
3. Para conectar al auto real:
   - Enchufá el ELM327 al puerto OBD-II del Kicks y poné el auto en **Contacto ON completo (KOEO)** o en marcha.
   - Conectá el Wi-Fi de la PC a la red del adaptador (ej. `WiFi_OBDII`; si Windows no recibe IP o cambia de red sola, desactivá "Conectar automáticamente" en tus otras redes o configurá IP estática `192.168.0.11 / 255.255.255.0`).
   - En la app elegí **ELM327 WiFi (Auto Real)** (`192.168.0.10:35000`) y tocá **Conectar** (confirmá que Protocolo muestre `ISO 15765-4 (CAN 11/500)`).

---

## Desarrollo y Tests

```powershell
# Ejecutar toda la suite (SIEMPRE contra simulador/mocks, NUNCA contra 192.168.0.10)
python -m pytest -v

# Verificar sintaxis JavaScript
node --check static/app.js
node --check static/manuals.js
```
