# Nissan Kicks 2022 MT (Argentina) — PRO Scanner ELM327 WiFi

Aplicación web de diagnóstico automotriz diseñada específicamente para **Nissan Kicks 2022 MT (motor HR16DE 1.6L)** usando adaptadores **ELM327 WiFi** (`192.168.0.10:35000`).

## Características
- **Telemetría en Tiempo Real (WebSocket):** RPM, velocidad, temperatura de refrigerante, temperatura de admisión (IAT), flujo MAF, presión MAP, avance de encendido, posición de mariposa (TPS), carga de motor, ajustes de combustible STFT/LTFT y voltaje de batería/alternador.
- **Diagnóstico Automatizado:** Analiza salud de batería/alternador, refrigeración, mezcla de combustible y códigos de falla de todos los módulos, generando un puntaje de salud y recomendaciones específicas.
- **Escáner Multi-Módulo Nissan UDS (CAN 11-bit):** Sondea `ECM (7E0)`, `ABS/VDC (740)`, `SRS/Airbag (744)`, `BCM (745)`, `EPS (742)`, `METER (743)` e `IPDM (74D)`.
- **Reseteos y Procedimientos de Servicio:**
  - Borrado de Check Engine (OBD-II Modo 04).
  - Intento de borrado UDS (`14 FF FF FF`) por módulo individual (incluido **SRS / Airbag**), mostrando la respuesta exacta del ECU o el código NRC si el vehículo/adaptador lo bloquea.
  - Guías paso a paso para **Aprendizaje de Volumen de Aire en Ralentí (IAVL)**, recalibración de mariposa electrónica y revisión de cinta espiral/fichas de Airbag.
- **Consola Terminal AT / OBD / UDS:** Para enviar comandos manuales (`ATZ`, `ATRV`, `ATSH744`, `1902FF`, etc.).
- **Modo Simulador:** Permite probar toda la aplicación en la PC sin estar conectado al auto.

## Cómo usar
1. Ejecuta `start.bat` (o `python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000`).
2. Abre `http://localhost:8000` en tu navegador (también accesible desde el celular en la misma red usando la IP de tu PC).
3. Para conectar al auto real:
   - Enchufa el ELM327 al puerto OBD-II del Nissan Kicks y pon el auto en **Contacto (ON)** o en marcha.
   - Conecta el WiFi de tu PC/notebook a la red del scanner (ej. `WiFi_OBDII`).
   - En la app, elige **ELM327 WiFi** (`192.168.0.10`, puerto `35000`) y presiona **Conectar**.
