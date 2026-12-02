"""
Standard OBD-II (SAE J1979) PID definitions, frame decoders, and DTC dictionary
tailored for Nissan Kicks 2022 MT (HR16DE 1.6L).
"""

import re
from typing import Any


# Mode 01 PIDs: pid_hex -> metadata + decoder
OBD_PIDS: dict[str, dict[str, Any]] = {
    "04": {
        "name": "Carga del Motor",
        "key": "engine_load",
        "unit": "%",
        "min": 0,
        "max": 100,
        "decode": lambda b: round(b[0] * 100 / 255, 1),
    },
    "05": {
        "name": "Temp. Refrigerante",
        "key": "coolant_temp",
        "unit": "°C",
        "min": -40,
        "max": 130,
        "decode": lambda b: b[0] - 40,
    },
    "06": {
        "name": "Ajuste Combustible Corto (STFT)",
        "key": "stft_b1",
        "unit": "%",
        "min": -25,
        "max": 25,
        "decode": lambda b: round((b[0] - 128) * 100 / 128, 1),
    },
    "07": {
        "name": "Ajuste Combustible Largo (LTFT)",
        "key": "ltft_b1",
        "unit": "%",
        "min": -25,
        "max": 25,
        "decode": lambda b: round((b[0] - 128) * 100 / 128, 1),
    },
    "0B": {
        "name": "Presión Múltiple (MAP)",
        "key": "map_kpa",
        "unit": "kPa",
        "min": 0,
        "max": 255,
        "decode": lambda b: b[0],
    },
    "0C": {
        "name": "RPM Motor",
        "key": "rpm",
        "unit": "rpm",
        "min": 0,
        "max": 7500,
        "decode": lambda b: round(((b[0] * 256) + b[1]) / 4),
    },
    "0D": {
        "name": "Velocidad",
        "key": "speed",
        "unit": "km/h",
        "min": 0,
        "max": 220,
        "decode": lambda b: b[0],
    },
    "0E": {
        "name": "Avance de Encendido",
        "key": "timing_advance",
        "unit": "°",
        "min": -30,
        "max": 60,
        "decode": lambda b: round(b[0] / 2 - 64, 1),
    },
    "0F": {
        "name": "Temp. Aire Admisión (IAT)",
        "key": "iat_temp",
        "unit": "°C",
        "min": -40,
        "max": 100,
        "decode": lambda b: b[0] - 40,
    },
    "10": {
        "name": "Flujo de Aire (MAF)",
        "key": "maf_gs",
        "unit": "g/s",
        "min": 0,
        "max": 200,
        "decode": lambda b: round(((b[0] * 256) + b[1]) / 100, 2),
    },
    "11": {
        "name": "Posición Mariposa (TPS)",
        "key": "throttle_pos",
        "unit": "%",
        "min": 0,
        "max": 100,
        "decode": lambda b: round(b[0] * 100 / 255, 1),
    },
    "1F": {
        "name": "Tiempo desde Arranque",
        "key": "runtime_sec",
        "unit": "s",
        "min": 0,
        "max": 65535,
        "decode": lambda b: (b[0] * 256) + b[1],
    },
    "2F": {
        "name": "Nivel Combustible",
        "key": "fuel_level",
        "unit": "%",
        "min": 0,
        "max": 100,
        "decode": lambda b: round(b[0] * 100 / 255, 1),
    },
    "33": {
        "name": "Presión Barométrica",
        "key": "baro_kpa",
        "unit": "kPa",
        "min": 50,
        "max": 115,
        "decode": lambda b: b[0],
    },
    "42": {
        "name": "Voltaje Módulo Control (ECU)",
        "key": "ecu_voltage",
        "unit": "V",
        "min": 0,
        "max": 18,
        "decode": lambda b: round(((b[0] * 256) + b[1]) / 1000, 2),
    },
    "46": {
        "name": "Temp. Ambiente",
        "key": "ambient_temp",
        "unit": "°C",
        "min": -40,
        "max": 60,
        "decode": lambda b: b[0] - 40,
    },
}


# Common OBD-II + Nissan P/C/B/U DTC descriptions in Spanish
DTC_DESCRIPTIONS: dict[str, str] = {
    # Engine / Powertrain
    "P0101": "Sensor MAF - Problema de rango/rendimiento",
    "P0102": "Sensor MAF - Señal de entrada baja",
    "P0113": "Sensor IAT (Temp. aire admisión) - Señal alta",
    "P0118": "Sensor ECT (Temp. refrigerante) - Señal alta",
    "P0128": "Termostato - Temperatura de refrigerante por debajo del rango",
    "P0130": "Sonda Lambda (B1S1) - Mal funcionamiento del circuito",
    "P0171": "Mezcla demasiado pobre (Banco 1)",
    "P0172": "Mezcla demasiado rica (Banco 1)",
    "P0300": "Fallo de encendido aleatorio/múltiple detectado (Misfire)",
    "P0301": "Fallo de encendido en Cilindro 1",
    "P0302": "Fallo de encendido en Cilindro 2",
    "P0303": "Fallo de encendido en Cilindro 3",
    "P0304": "Fallo de encendido en Cilindro 4",
    "P0335": "Sensor de posición del cigüeñal (CKP) - Circuito",
    "P0340": "Sensor de posición del árbol de levas (CMP) - Circuito",
    "P0420": "Eficiencia del catalizador por debajo del umbral (Banco 1)",
    "P0442": "Sistema EVAP - Fuga pequeña detectada",
    "P0455": "Sistema EVAP - Fuga grande detectada",
    "P0500": "Sensor de velocidad del vehículo (VSS)",
    "P0505": "Sistema de control de ralentí (IAC)",
    "P0507": "Control de ralentí - RPM más altas de lo esperado",
    "P0603": "Error de memoria KAM del módulo ECM",
    "P1148": "Nissan: Control de bucle cerrado (Banco 1)",
    "P1564": "Nissan: Interruptor de control crucero ASCD",
    "P1610": "Nissan: Modo de bloqueo NATS (Inmovilizador)",
    "P1614": "Nissan: Cadena de comunicación llave NATS / BCM",
    # ABS / Chassis
    "C0031": "Sensor velocidad rueda delantera izquierda",
    "C0034": "Sensor velocidad rueda delantera derecha",
    "C0037": "Sensor velocidad rueda trasera izquierda",
    "C0040": "Sensor velocidad rueda trasera derecha",
    "C1109": "Nissan ABS: Voltaje de batería anormal",
    "C1111": "Nissan ABS: Motor de bomba ABS / Relé",
    "C1130": "Nissan VDC: Señal del motor (ECM) inválida",
    "C1142": "Nissan VDC: Sensor de presión de freno",
    "C1155": "Nissan VDC: Nivel de líquido de frenos / Circuito",
    # Airbag / SRS (Body)
    "B0001": "Airbag conductor - Circuito etapa 1",
    "B0002": "Airbag conductor - Circuito etapa 2",
    "B0010": "Airbag frontal acompañante - Control de despliegue Etapa 1 (detrás de la guantera)",
    "B0011": "Airbag frontal acompañante - Control de despliegue Etapa 2",
    "B0020": "Airbag lateral izquierdo - Circuito",
    "B0028": "Airbag lateral derecho - Circuito",
    "B0050": "Sensor cinturón conductor - Circuito",
    "B0070": "Pretensor cinturón conductor - Circuito",
    "B0072": "Pretensor cinturón acompañante - Circuito",
    "B1015": "Nissan SRS: Unidad de diagnóstico Airbag (Falla interna / Crash)",
    "B1049": "Nissan SRS: Módulo Airbag conductor (Circuito abierto / Cinta espiral Clockspring)",
    "B1054": "Nissan SRS: Módulo Airbag conductor (Cortocircuito a masa/positivo)",
    "B1065": "Nissan SRS: Módulo Airbag acompañante (Circuito abierto)",
    "B1209": "Nissan SRS: Registro de colisión (Crash Data almacenado)",
    "B1210": "Nissan SRS: Detección de colisión frontal",
    # Network / CAN
    "U0100": "Pérdida de comunicación con ECM/PCM",
    "U0121": "Pérdida de comunicación con módulo ABS/VDC",
    "U0140": "Pérdida de comunicación con BCM",
    "U0151": "Pérdida de comunicación con módulo Airbag (SRS)",
    "U0155": "Pérdida de comunicación con tablero (IPC/Meter)",
    "U1000": "Nissan: Falla de circuito de comunicación CAN",
    "U1001": "Nissan: Circuito de comunicación CAN (ECM)",
}


def reassemble_isotp_detailed(raw: str, expected_rx: str | None = None) -> dict:
    """
    Reassemble ELM327 ATH1/ATS0 frames per ECU with strict ISO-TP (ISO 15765-2) validation:
    - Strict expected_rx CAN ID filtering (rejects mismatched or unheaded lines when expected_rx is set)
    - Single frame 0N (1 <= N <= 7) with padding trim
    - Multi-frame 1x xx + 21..2F->20 sequence wrap-around validation and truncation detection
    Returns {"payloads": list[str], "errors": list[str]}.
    """
    if not raw:
        return {"payloads": [], "errors": []}

    lines = [ln.strip().replace(" ", "").upper() for ln in raw.splitlines() if ln.strip()]
    frames_by_ecu: dict[str, list[str]] = {}
    exp = expected_rx.upper().lstrip("0") if expected_rx else None

    for ln in lines:
        if not re.fullmatch(r"[0-9A-F]+", ln):
            continue
        if len(ln) >= 5 and ln[0] == "7":
            ecu = ln[:3].lstrip("0") or "0"
            data = ln[3:]
        else:
            if exp:
                continue  # Strict mode: discard non-CAN-headed lines
            ecu = "000"
            data = ln
        if exp and ecu != exp:
            continue
        frames_by_ecu.setdefault(ecu, []).append(data)

    payloads: list[str] = []
    errors: list[str] = []

    for ecu, frames in frames_by_ecu.items():
        assembled = ""
        expected_len: int | None = None
        next_seq = 1
        corrupted = False

        def flush_assembled():
            nonlocal assembled, expected_len, next_seq, corrupted
            if expected_len is not None:
                if not corrupted and len(assembled) >= expected_len * 2:
                    payloads.append(assembled[: expected_len * 2])
                else:
                    errors.append(
                        f"ECU {ecu}: trama ISO-TP incompleta o corrupta (esperado {expected_len}B, recibido {len(assembled)//2}B)"
                    )
            assembled = ""
            expected_len = None
            next_seq = 1
            corrupted = False

        for f in frames:
            # Filter out NRC 7F xx 78 (ResponsePending) intermediate frames with or without padding
            if len(f) >= 6 and f[:2] == "03" and f[2:4] == "7F" and f[6:8] == "78":
                continue  # skip padded single-frame NRC78 (e.g. "037F197800000000")
            if len(f) >= 6 and f[:2] == "7F" and f[4:6] == "78":
                continue  # skip raw NRC78 payload already stripped of CAN header
            pci_type = f[0] if f else ""
            if pci_type == "0" and len(f) >= 2:
                flush_assembled()
                sf_len = int(f[1], 16)
                if 1 <= sf_len <= 7 and len(f) >= 2 + sf_len * 2:
                    payloads.append(f[2 : 2 + sf_len * 2])
                else:
                    errors.append(f"ECU {ecu}: Single Frame inválido ({f})")
            elif pci_type == "1" and len(f) >= 4:
                flush_assembled()
                expected_len = int(f[1:4], 16)
                if expected_len == 0:
                    errors.append(f"ECU {ecu}: First Frame con longitud 0")
                    expected_len = None
                else:
                    assembled = f[4:]
                    next_seq = 1
                    corrupted = False
            elif pci_type == "2" and len(f) >= 2:
                if expected_len is None:
                    errors.append(f"ECU {ecu}: Consecutive Frame sin First Frame ({f})")
                    continue
                seq = int(f[1], 16)
                if seq != next_seq:
                    errors.append(f"ECU {ecu}: secuencia ISO-TP fuera de orden (esperado {next_seq:X}, recibido {seq:X})")
                    corrupted = True
                else:
                    assembled += f[2:]
                    next_seq = (next_seq + 1) & 0x0F
            else:
                if expected_len is None:
                    payloads.append(f)

        flush_assembled()

    return {"payloads": payloads, "errors": errors}


def strip_can_header_and_reassemble(raw: str, expected_rx: str | None = None) -> list[str]:
    return reassemble_isotp_detailed(raw, expected_rx=expected_rx)["payloads"]


def decode_pid_response(pid_hex: str, raw: str) -> Any:
    pid_hex = pid_hex.upper()
    if pid_hex not in OBD_PIDS:
        return None
    payloads = strip_can_header_and_reassemble(raw)
    target_prefix = "41" + pid_hex
    for p in payloads:
        idx = p.find(target_prefix)
        if idx != -1:
            data_hex = p[idx + 4 :]
            byte_list = [int(data_hex[i : i + 2], 16) for i in range(0, len(data_hex) - 1, 2)]
            if byte_list:
                try:
                    return OBD_PIDS[pid_hex]["decode"](byte_list)
                except Exception:
                    return None
    return None


def decode_dtc_pair(b1: int, b2: int) -> str:
    """Decode 2-byte SAE J2012 / ISO 15031 DTC into P/C/B/U code."""
    first_char_map = {0: "P", 1: "C", 2: "B", 3: "U"}
    prefix = first_char_map[(b1 >> 6) & 0x03]
    d1 = (b1 >> 4) & 0x03
    d2 = b1 & 0x0F
    d3 = (b2 >> 4) & 0x0F
    d4 = b2 & 0x0F
    return f"{prefix}{d1}{d2:X}{d3:X}{d4:X}"


def parse_obd_dtcs(raw: str, mode_reply_prefix: str = "43") -> list[dict]:
    """Parse Mode 03 (43), Mode 07 (47), or Mode 0A (4A) DTCs."""
    payloads = strip_can_header_and_reassemble(raw)
    dtcs = []
    seen = set()
    for p in payloads:
        idx = p.find(mode_reply_prefix)
        if idx == -1:
            continue
        rest = p[idx + 2 :]
        # On CAN ISO 15765-4, byte after 43 is often DTC count; check if length is odd-byte
        bytes_arr = [int(rest[i : i + 2], 16) for i in range(0, len(rest) - 1, 2)]
        if len(bytes_arr) % 2 == 1:
            bytes_arr = bytes_arr[1:]  # skip count byte
        for i in range(0, len(bytes_arr) - 1, 2):
            b1, b2 = bytes_arr[i], bytes_arr[i + 1]
            if b1 == 0 and b2 == 0:
                continue
            code = decode_dtc_pair(b1, b2)
            if code not in seen:
                seen.add(code)
                dtcs.append({
                    "code": code,
                    "description": DTC_DESCRIPTIONS.get(code, "Código específico del fabricante (Consultar manual Nissan)"),
                })
    return dtcs


def parse_vin_response(raw: str) -> str:
    payloads = strip_can_header_and_reassemble(raw)
    for p in payloads:
        idx = p.find("4902")
        if idx != -1:
            hex_str = p[idx + 6 :]  # skip 49 02 01
            chars = []
            for i in range(0, len(hex_str) - 1, 2):
                val = int(hex_str[i : i + 2], 16)
                if 32 <= val <= 126:
                    chars.append(chr(val))
            vin = "".join(chars).strip()
            if len(vin) >= 10:
                return vin
    return ""


def parse_obd_readiness_0101(raw: str) -> dict:
    """
    Decode SAE J1979 Mode 01 PID 01 (41 01 A B C D) for spark-ignition gasoline engines (HR16DE):
    - A bit 7: MIL status, A bits 6..0: confirmed emission DTC count
    - B bits 0..2 supported continuous monitors; bits 4..6 incomplete flags (0 = ready)
    - C supported non-continuous monitors; D incomplete flags (0 = ready)
    """
    payloads = strip_can_header_and_reassemble(raw)
    for p in payloads:
        idx = p.find("4101")
        if idx == -1 or len(p) < idx + 12:
            continue
        a = int(p[idx + 4 : idx + 6], 16)
        b = int(p[idx + 6 : idx + 8], 16)
        c = int(p[idx + 8 : idx + 10], 16)
        d = int(p[idx + 10 : idx + 12], 16)

        mil_on = bool(a & 0x80)
        dtc_count = a & 0x7F

        monitors = []
        continuous_defs = [
            (0x01, 0x10, "Misfire (Fallo de encendido)"),
            (0x02, 0x20, "Sistema de Combustible"),
            (0x04, 0x40, "Componentes Integrales"),
        ]
        for sup_bit, inc_bit, label in continuous_defs:
            if b & sup_bit:
                monitors.append({"name": label, "ready": not bool(b & inc_bit)})

        non_continuous_defs = [
            (0x01, "Catalizador"),
            (0x02, "Catalizador Calefaccionado"),
            (0x04, "Sistema EVAP"),
            (0x08, "Aire Secundario"),
            (0x10, "Refrigerante A/A"),
            (0x20, "Sonda Lambda (O2)"),
            (0x40, "Calefactor Sonda O2"),
            (0x80, "Sistema EGR / VVT"),
        ]
        for bit, label in non_continuous_defs:
            if c & bit:
                monitors.append({"name": label, "ready": not bool(d & bit)})

        incomplete_count = sum(1 for m in monitors if not m["ready"])
        vtv_ready = (not mil_on) and (dtc_count == 0) and (incomplete_count == 0) and bool(monitors)
        return {
            "ok": True,
            "mil_on": mil_on,
            "dtc_count": dtc_count,
            "monitors": monitors,
            "incomplete_count": incomplete_count,
            "vtv_ready": vtv_ready,
            "raw": raw,
        }
    return {"ok": False, "mil_on": False, "dtc_count": 0, "monitors": [], "incomplete_count": 0, "vtv_ready": False, "raw": raw}
