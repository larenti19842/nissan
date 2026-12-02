---
trigger: always_on
---

# Regla: Seguridad del módulo SRS y el simulador

> Regla de aplicación **siempre activa** para el repositorio `c:\nissan`.
> Aplica a todo agente, subagente o LLM que opere sobre este código.

---

## 1. Prohibición absoluta de conexión real en tests

- **NUNCA** conectarse a `192.168.0.10:35000` en tests automatizados,
  scripts de CI o subagentes.
- **SIEMPRE** usar `NissanKicksSimulator` de `backend/simulator.py` como
  único target de tests.
- Si un test requiere hardware físico real, marcarlo con:
  `@pytest.mark.skip(reason="requiere hardware físico")`.

---

## 2. Servicios UDS prohibidos hacia IDs SRS

Los siguientes servicios UDS **nunca deben enviarse** a los IDs SRS,
ni generarse en código nuevo, ni sugerirse en respuestas.

**IDs SRS conocidos** (definidos en `SRS_CAN_IDS` en `srs_guard.py`):
`752`, `772`, `770`, `778`, `768`, `76C`.

| Servicio | Nombre |
|---|---|
| `2E` | WriteDataByIdentifier |
| `2F` | InputOutputControlByID |
| `31` | RoutineControl |
| `34` | RequestDownload |
| `36` | TransferData |
| `37` | RequestTransferExit |
| `27` | SecurityAccess |
| `11` | ECUReset |
| `10 02` | DiagnosticSessionControl — Programming Session |

**Bloqueo sobre `7DF` (broadcast funcional):** el guard
`validate_srs_uds_command()` también aplica cuando el adaptador tiene la
cabecera `ATSH 7DF` activa (broadcast funcional). Cualquier servicio
peligroso enviado con `7DF` como TX que elicite una respuesta desde un ID
SRS queda igualmente bloqueado.

**Servicio `22` (ReadDataByIdentifier):** permitido **solo** para DIDs en el
rango `F180–F19F` (identificación de módulo estándar). El guard valida el
**primer DID** de la trama (`norm[2:6]`). El multi-DID (ej. `22 F1 90 01 00`)
es bloqueado automáticamente porque el segundo DID queda fuera del rango
validado — nunca construir tramas multi-DID para sortear este control.

---

## 3. Borrado de DTCs SRS — confirmación explícita obligatoria

El servicio `14 FF FF FF` (ClearDiagnosticInformation) hacia el ACU SRS
**solo puede ejecutarse** si la llamada incluye `confirm_srs_clear=True`.

Firma real de la función (verificada en `backend/nissan_uds.py`):

```python
async def clear_module_dtcs_uds(
    client: ELM327Client,
    module_id: str,
    tx_override: Optional[str] = None,
    rx_override: Optional[str] = None,
    confirm_srs_clear: bool = False,
) -> dict: ...
```

```python
# CORRECTO
await clear_module_dtcs_uds(client, "SRS", confirm_srs_clear=True)

# INCORRECTO — validate_srs_uds_command bloqueará esto
await clear_module_dtcs_uds(client, "SRS")
```

Nunca generar código que eluda este parámetro.

---

## 4. Función guard — firma real

La función de control de seguridad en `backend/srs_guard.py` es
`validate_srs_uds_command()` (no `check_command`):

```python
def validate_srs_uds_command(
    cmd: str,
    tx_id: Optional[str],
    rx_id: Optional[str] = None,
    confirm_srs_clear: bool = False,
    advanced_unlock: bool = False,
    source: str = "api",
    extra_srs_ids: Optional[set[str]] = None,
) -> tuple[bool, str]: ...
```

Devuelve `(allowed: bool, reason: str)`.
El parámetro `advanced_unlock=True` solo está permitido cuando
`source == "console"` y queda registrado con decisión `ALLOWED_ADVANCED`
en el audit log.

---

## 5. Filtrado estricto de `expected_rx`

Toda llamada a `reassemble_isotp_detailed` debe pasar `expected_rx` con el
ID de respuesta correcto (ej. `"772"` para el ACU SRS).
Nunca omitir el parámetro ni pasar `None` para aceptar cualquier trama.

Firma real (verificada en `backend/obd_protocol.py`):

```python
def reassemble_isotp_detailed(raw: str, expected_rx: str | None = None) -> dict: ...
```

---

## 6. Pausa de telemetría durante operaciones SRS

Antes de cualquier operación SRS (monitor, inspect, clear) se debe setear
`state.telemetry_paused = True` y restaurarlo en `finally`.
Esto evita contención en el ELM327 por cambios de cabecera CAN (`ATSH`).

---

## 7. Audit log obligatorio

Toda acción SRS (lectura, monitor, borrado, bloqueo) se registra
automáticamente en `logs/srs_audit.jsonl` vía `log_srs_audit()` de
`backend/srs_guard.py`. El directorio `logs/` está en `.gitignore` y nunca
debe commitearse.

---

## 8. Reglas de seguridad física (contenido de UI y manuales)

El contenido de `static/manuals.js` y cualquier sección nueva de UI que
describa procedimientos físicos sobre el sistema SRS **debe incluir**:

- ⚠️ Llave en `OFF` y desconexión del borne negativo (`-`) de la batería 12 V.
- ⚠️ Espera mínima de **10 minutos** antes de tocar cualquier conector amarillo.
- 🚫 **Prohibido** medir continuidad o resistencia con multímetro directamente
  sobre los pines del inflador (squib) del airbag.
- 🚫 **Prohibido** enchufar o desenchufar conectores SRS (amarillos) con la
  batería conectada.
- 🚫 **Prohibido** circular con una resistencia de prueba (2.2 Ω) instalada;
  es únicamente para diagnóstico estático sobre el conector del cableado del
  vehículo, **nunca** sobre el airbag.
- ⚠️ Mantener cara y cuerpo fuera de la zona de despliegue del airbag al
  reconectar la batería y poner contacto por primera vez.
- 📍 Todo dato que dependa de verificación visual en el vehículo debe llevar
  la etiqueta `[VERIFICAR EN EL VEHÍCULO]`.

---

## 9. Cero datos inventados — etiquetado obligatorio de incertidumbre

**Prohibido inventar:**
- DIDs de squibs o lazos (resistencia en Ohmios del airbag).
- Fórmulas de escalado (ej. `byte * 0.1 Ω`) sin fuente verificada.
- Números de pines, colores de cables o ubicaciones de empalmes no
  confirmados en el arnés del vehículo real.
- Esquemas eléctricos (`SRC.pdf` o similares) que no existan en fuentes
  verificadas.

**Etiquetado requerido:**

| Situación | Etiqueta |
|---|---|
| Dato confirmado con fuente citada | `[VERIFICADO: fuente]` |
| Dato deducido por analogía técnica | `[INFERIDO]` |
| Dato no verificado en el vehículo real | `[NO VERIFICADO]` |
| Requiere inspección visual directa | `[VERIFICAR EN EL VEHÍCULO]` |

Ejemplos verificados vs pendientes en Kicks 1.6 Advance MT 2022 real:
- `[VERIFICADO: capturas reales 2026-11-28 / 2026-12-01]`: Par SRS `0x752` / `0x772`, central `988205R10A` / SW Bosch `0285015638` (`NID0a`), `10 03`, `19 02 09` (`availability_mask 0x09` con `7F 19 78` previo), `19 04` (`Rec 0x01`, `DID 1000` + `1001`) y `14 FF FF FF` (`7F 14 78` + `0x54`).
- `[INFERIDO]`: `DID 1000` (u24) en `19 04` coincide con el odómetro al momento de grabarse el DTC.
- `[NO VERIFICADO]`: DIDs de resistencia en Ohmios de squibs, significado exacto de `DID 1001` en `19 04` y existencia/cantidad de conectores intermedios en el mazo del tablero Mercosur 2022.

---

## 10. Tests — cobertura mínima obligatoria

- Cada nuevo endpoint o función de diagnóstico necesita al menos un test.
- **Toda la suite `python -m pytest -v`** debe pasar antes de cada commit.
- `node --check static/app.js` y `node --check static/manuals.js` deben
  pasar antes de todo commit que toque archivos JS.
