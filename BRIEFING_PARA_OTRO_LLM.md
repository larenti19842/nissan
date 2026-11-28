# Prompt + Contexto Técnico para Investigar: Nissan Kicks 2022 MT (Argentina) — Falla SRS `B0010(13)` y Aplicación ELM327 WiFi

> **Instrucción de uso:** Copia y pega **todo este archivo completo** en el otro LLM. Incluye el prompt de investigación y todo el contexto técnico de nuestro vehículo y aplicación.

---

## Prompt para el LLM

Actúa como un **ingeniero especialista en diagnóstico automotriz Nissan/Renault (Consult-III+, `ddt4all`, `PyRen`, CAN-bus y UDS ISO 14229 sobre ELM327)** y técnico electromecánico experto en sistemas **SRS / Airbag**.

Necesito que realices una **investigación exhaustiva y verificable** buscando específicamente en:
- **GitHub** (repositorios como `cedricp/ddt4all`, `pyren`, bases XML/JSON de ECUs Nissan/Renault ACU, proyectos de UDS/ELM327 para Nissan Kicks / Versa / Sentra / Renault CMF).
- **Reddit** (`r/Nissan`, `r/NissanKicks`, `r/MechanicAdvice`, `r/AskMechanics`, `r/CarHacking`, `r/Cartalk`).
- **Foros técnicos especializados y boletines oficiales** (foros Nissan Club / Kicks / Versa, `nissan-techinfo`, boletines **TSB / NTB** de Nissan Norteamérica, México, Brasil y Argentina, manuales de servicio ESM de Nissan Kicks P15 / HR16DE).
- **Estándares UDS ISO 14229-1 / SAE J2012** aplicados a módulos SRS (Bosch, Continental, Autoliv, Veoneer).

Con base en todo el contexto técnico detallado abajo:
1. **No inventes DIDs, bytes ni fórmulas:** si un DID o parámetro no está confirmado en fuentes reales (ej. bases `ddt4all`, manual ESM o capturas reales), indícalo explícitamente y aporta solo datos verificados o los rangos exactos donde buscarlos.
2. Entréganos **respuestas concretas y listas para programar en Python/ELM327** (comandos hexadecimales exactos, IDs CAN TX/RX, subfunciones `0x10`, `0x19`, `0x22`, `0x14`, fórmulas de conversión a Ohmios, manejo de SecurityAccess o Gateway SGW si aplica).
3. Entréganos el **procedimiento técnico y físico específico para el Nissan Kicks 2022 (P15)** respecto a **`B0010(13)` (`Passenger Frontal Stage 1 Deployment Control — Circuit Open`)**: ubicación exacta de cada conector involucrado, empalmes del arnés, puntos débiles conocidos, boletines técnicos aplicables y protocolo de verificación segura antes y después de borrar la falla.

---

## 1. Datos del Vehículo y del Hardware Disponible

- **Vehículo:** Nissan Kicks 2022, Transmisión Manual (MT), motor HR16DE 1.6L (mercado Argentina / Mercosur, plataforma P15).
- **Historial del caso:**
  - Comprado usado con ~10.000 km.
  - Al mes de uso se encendió la luz roja del Airbag (SRS) en el tablero.
  - Fue llevado al concesionario oficial, donde supuestamente lo repararon (apagaron la luz).
  - Al mes siguiente volvió a encenderse el testigo de Airbag en el tablero.
- **Hardware de diagnóstico del usuario:**
  - Scanner **ELM327 WiFi multimarca** (IP `192.168.0.10`, puerto TCP `35000`).
  - Confirmado funcional: ya logró comunicarse por CAN 11-bit con el módulo SRS del auto y leer el código exacto.

---

## 2. Error Exacto Detectado en el Vehículo

Lectura obtenida directamente del módulo SRS:
- **Módulo:** `SRS/Airbags (11 bit)`
- **Código DTC:** `B0010(13)` (formato UDS ISO 14229: `B0010-13`, bytes `80 10 13`)
- **Descripción:** `Passenger Frontal Stage 1 Deployment Control`
- **Failure Type Byte (FTB `0x13`):** `Circuit Open` (circuito abierto / resistencia elevada / conector flojo o intermitente).
- **Estatus:** `Prueba fallada, Confirmada` (`TestFailed = 1`, `Confirmed = 1`, `WarningIndicatorRequested = 1`).

### Análisis técnico actual del problema
1. **Ubicación funcional:** El Stage 1 del airbag frontal del acompañante corresponde al circuito del primer inflador del airbag del pasajero delantero (en el torpedo, detrás de la guantera), no al airbag lateral del asiento ni a la cinta espiral del volante (`clockspring`). Sin embargo, también se debe revisar cualquier tramo del arnés del tablero o masa/alimentación compartida si hubo intervenciones previas.
2. **Por qué vuelve a encenderse:** Al estar en estado `TestFailed = 1` (falla activa en tiempo real), la central SRS detecta circuito abierto en cada ciclo de encendido (y de forma continua). Borrar el DTC con UDS `14 FF FF FF` sin corregir la causa física solo apaga el testigo por ~1-2 segundos hasta el siguiente chequeo.
3. **Hipótesis principales:**
   - Conector amarillo del airbag frontal del acompañante flojo, con traba CPA mal calzada, pin retraído, doblado o con falso contacto/oxidación.
   - Daño o pellizco en el sub-ramal/arnés detrás del tablero/guantera (especialmente si hubo desarme previo en tablero, guantera o batería).
   - Falla interna del inflador del airbag del acompañante (se aísla solo con simulador de resistencia ~2.2 Ω en taller, nunca midiendo el inflador con multímetro).
   - Falla interna de la central SRS (última hipótesis) o central previamente reemplazada/reparada (verificar coincidencia de VIN `22 F1 90`).
4. **Seguridad obligatoria:** No medir el inflador con tester/multímetro ni manipular conectores amarillos sin desconectar previamente el borne negativo de la batería y esperar 3–10 minutos.

---

## 3. Qué ya hace nuestra Aplicación (`c:\nissan`)

Desarrollamos una aplicación web completa en **Python (FastAPI + WebSocket + asyncio TCP)** con interfaz HTML/CSS/JS en español y modo simulador offline.

### Arquitectura de archivos
- `backend/elm327.py`: Cliente TCP asíncrono para ELM327 WiFi (`192.168.0.10:35000`). Configura `ATZ`, `ATE0`, `ATL0`, `ATS0`, `ATH1`, `ATAL`, `ATSP6` (ISO 15765-4 CAN 11-bit 500k, con fallback a `ATSP0`), y configura cabeceras CAN + control de flujo ISO-TP (`ATSH`, `ATCRA`, `ATFCSH`, `ATFCSD 300000`, `ATFCSM 1`) para recibir respuestas UDS multi-frame.
- `backend/obd_protocol.py`: Decodificador de tramas ISO-TP (single-frame y multi-frame), PIDs OBD-II en vivo (RPM, velocidad, refrigerante, IAT, MAF, MAP, TPS, avance, STFT/LTFT, voltaje ECU, `ATRV`), lectura de VIN (`0902`), DTCs OBD-II (`03`, `07`, `0A`) y diccionario de fallas `P/C/B/U`.
- `backend/nissan_uds.py`: Implementación UDS (ISO 14229) para módulos Nissan Kicks P15:
  - **Módulos configurados:** `ECM (7E0/7E8)`, `ABS/VDC (740/760 o 7E2/7EA)`, `SRS/Airbag (744/764 o 770/778)`, `BCM (745/765)`, `EPS (742/762)`, `METER (743/763)`, `IPDM (74D/76D)`.
  - **Barrido de IDs CAN SRS:** `probe_srs_can_ids` prueba `744/764`, `770/778`, `768/76C`, `752/772`.
  - **Lectura y decodificación de DTCs + FTB:** `10 03` (Extended Session) + `19 02 FF` / `19 02 09` / `19 02 08`, decodificando los 3 bytes de DTC + byte FTB (`11`, `12`, `13`, `1A`, `1B`, etc.) y el byte de estado (`TestFailed`, `Pending`, `Confirmed`, `WarningIndicatorRequested`).
  - **Monitor SRS en Vivo (Test de Falso Contacto / Wiggle Test):** `monitor_srs_live_once` consulta periódicamente cada ~1.2 s el módulo SRS para detectar en tiempo real cuándo el bit `TestFailed` pasa de `1` (circuito abierto activo) a `0` (circuito OK — falla solo histórica, lista para borrar).
  - **Inspección Profunda SRS (`inspect_srs_deep`):**
    - Lee DIDs estándar ISO 14229 (`22 F1 90` VIN interno de la central SRS, `22 F1 87` Part Number, `22 F1 8C` Serial, `22 F1 8A` Proveedor, `22 F1 94` / `F1 95` Versión SW).
    - Consulta **Snapshot / Freeze Frame** del DTC (`19 04 <3B_DTC> FF`) y **Datos Extendidos / Contadores** (`19 06 <3B_DTC> FF`).
  - **Escáner Seguro de Parámetros Read-Only (`scan_srs_readonly_dids`):** Barre DIDs de solo lectura (`0x22`) en rangos `F180–F19D`, `0100–0117`, `0200–0217`, `2000–2017`, `D000–D017` para descubrir datos en vivo expuestos por el módulo SRS.
  - **Borrado UDS por módulo:** `10 03` + `14 FF FF FF` con traducción de Negative Response Codes (`7F 14 XX`: `0x22`, `0x33`, etc.).
- `backend/diagnostics.py`: Diagnóstico automatizado integral (salud batería/alternador, refrigeración, STFT/LTFT y resumen de módulos).
- `backend/simulator.py`: Simulador de Nissan Kicks 2022 MT (incluye `B0010-13`, toggle `TestFailed` activo/histórico, respuesta simulada `19 04`/`19 06`/`F190`/`F187` y scan de DIDs).
- `backend/main.py` + `static/*`: Servidor FastAPI + WebSocket de telemetría en vivo + UI web con:
  - Dashboard de telemetría en vivo,
  - Diagnóstico automatizado,
  - Escáner multi-módulo, Monitor SRS en vivo, Inspección profunda SRS, Escáner de DIDs `0x22` y **Exportación de Constancia Técnica (`.txt`) para presentar en concesionario**,
  - Reseteos y guías de procedimiento,
  - Consola directa AT / OBD / UDS.

---

## 4. Qué Necesitamos Investigar con Otro LLM para Avanzar Más

Por favor, investiga y aporta datos técnicos concretos, verificables y específicos para **Nissan Kicks P15 (2018–2024, especialmente 2022 Mercosur/Brasil/México/Argentina)** sobre los siguientes puntos:

1. **DIDs UDS (`0x22`) exactos de Nissan/Renault ACU (Airbag Control Unit) para resistencia de los lazos (squibs):**
   - En herramientas como **ddt4all / PyRen / Nissan Consult-III+**, ¿qué DIDs hexadecimales exactos (2 bytes tras `22`) devuelven la **resistencia en Ohmios** del circuito del airbag frontal del acompañante Etapa 1 (`Passenger Frontal Stage 1 / AS1`) y del resto de los lazos en centrales Bosch / Continental / Autoliv / Veoneer usadas en Nissan Kicks P15?
   - ¿Qué fórmula de escalado (ej. `byte * 0.1` Ω o 2 bytes en mΩ) utilizan esos DIDs para mostrar la lectura real en Ohmios en nuestra app?
2. **Identificadores CAN exactos y protocolo del SRS en Nissan Kicks 2022:**
   - Confirmar cuál es exactamente el par CAN TX/RX del SRS en Kicks P15 2022 (`744/764`, `770/778`, `752/772` u otro), y si la central SRS requiere alguna sesión especial (`10 03` vs `10 C0` Renault/Nissan) o `SecurityAccess (0x27)` para borrar DTCs (`14 FF FF FF`) o leer ciertos DIDs.
   - ¿Existe algún **Security Gateway (SGW)** en Nissan Kicks 2022 Argentina que bloquee escritura (`14 FF FF FF`) por OBD-II si no se conecta por bypass, o en este modelo el puerto OBD-II permite borrado directo de SRS por ELM327?
3. **Ubicación física exacta, conectores y fallas conocidas del `B0010-13` en Nissan Kicks P15:**
   - ¿Existe algún **TSB / NTB / Recall / Boletín Técnico** de Nissan (Norteamérica, México, Brasil o Argentina) relacionado con `B0010` / `B0010-13` o el conector del airbag frontal del acompañante (detrás de la guantera o empalme del arnés principal del tablero) en Kicks / Versa / Sentra?
   - ¿Cuántos conectores intermedios hay entre la central SRS (túnel central) y el módulo de airbag del pasajero en el Kicks P15 (ej. conector directo amarillo en el inflador + conector intermedio en el mazo del tablero/pilar A)?
   - ¿Cuál es el número de pieza habitual del módulo SRS y del kit de reparación de conector/arnés si existe?
4. **Decodificación exacta de registros `19 04` (Snapshot) y `19 06` (Extended Data) en SRS Nissan:**
   - ¿Qué bytes/DIDs específicos guarda Nissan en `19 04` (ej. voltaje de batería en el instante de la falla, contador de ciclo de encendido) y en `19 06` (ej. Record `0x01` = contador de ocurrencias, `0x02` = contador de envejecimiento/aging)?
5. **Otras rutinas útiles de Nissan Consult-III+ implementables por UDS sobre ELM327:**
   - Qué otras funciones de diagnóstico seguro (solo lectura o reseteos estándar sin riesgo de desconfigurar el módulo) podemos sumar a nuestra aplicación para el Kicks 2022 MT (ECM, ABS, BCM, EPS, IPDM, Meter).
