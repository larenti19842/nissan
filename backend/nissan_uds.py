"""
Nissan Kicks (P15, 2022 MT, HR16DE) UDS (ISO 14229) multi-module definitions,
deterministic ISO 14229 parsers (19 02, 19 03, 19 04, 19 06, 19 0A, 22 F1xx),
strict CAN RX attribution, and safe read-only SRS forensic inspection.
"""

import asyncio
from datetime import datetime
import json
from pathlib import Path
from typing import Optional

from .elm327 import ELM327Client
from .obd_protocol import DTC_DESCRIPTIONS, decode_dtc_pair, strip_can_header_and_reassemble
from .srs_guard import is_srs_target, log_srs_audit, normalize_can_id, validate_srs_uds_command

BASE_DIR = Path(__file__).resolve().parent.parent
CAN_PROFILE_PATH = BASE_DIR / "data" / "can_profile.json"

# Renault-Nissan Alliance 11-bit CAN module addressing (500 kbps)
# Note: On Alliance platforms, 752/772 (and 770/778) is commonly SRS/ACU while 744/764 is HVAC.
# Use 'Descubrir Bus CAN' (safe read-only 22 F1xx) to verify exact IDs on the vehicle.
NISSAN_MODULES: list[dict] = [
    {
        "id": "ECM",
        "name": "ECM (Motor HR16DE)",
        "tx": "7E0",
        "rx": "7E8",
        "alt_tx": None,
        "alt_rx": None,
        "notes": "Control de motor, inyección, encendido y emisiones.",
    },
    {
        "id": "ABS",
        "name": "ABS / VDC (Frenos y Estabilidad)",
        "tx": "740",
        "rx": "760",
        "alt_tx": "7E2",
        "alt_rx": "7EA",
        "notes": "Frenos antibloqueo, control de tracción y estabilidad.",
    },
    {
        "id": "SRS",
        "name": "SRS / Airbag (ACU)",
        "tx": "752",
        "rx": "772",
        "alt_tx": "770",
        "alt_rx": "778",
        "notes": "Bolsas de aire y pretensores (752/772 Alliance o 770/778). Verifica con 'Descubrir Bus CAN'.",
    },
    {
        "id": "HVAC",
        "name": "HVAC (Climatizador / A.A.)",
        "tx": "744",
        "rx": "764",
        "alt_tx": None,
        "alt_rx": None,
        "notes": "Control de climatización y aire acondicionado.",
    },
    {
        "id": "BCM",
        "name": "BCM (Carrocería y Confort)",
        "tx": "745",
        "rx": "765",
        "alt_tx": None,
        "alt_rx": None,
        "notes": "Luces, cierre centralizado, inmovilizador NATS, llave inteligente.",
    },
    {
        "id": "EPS",
        "name": "EPS (Dirección Eléctrica)",
        "tx": "742",
        "rx": "762",
        "alt_tx": None,
        "alt_rx": None,
        "notes": "Asistencia eléctrica de dirección y sensor de ángulo.",
    },
    {
        "id": "METER",
        "name": "METER / IPC (Tablero)",
        "tx": "743",
        "rx": "763",
        "alt_tx": None,
        "alt_rx": None,
        "notes": "Cuadro de instrumentos, testigos y odómetro.",
    },
    {
        "id": "IPDM",
        "name": "IPDM E/R (Módulo de Energía)",
        "tx": "74D",
        "rx": "76D",
        "alt_tx": None,
        "alt_rx": None,
        "notes": "Distribución inteligente de relés, fusibles y alternador.",
    },
]

SRS_CANDIDATE_IDS: list[tuple[str, str]] = [
    ("752", "772"),
    ("770", "778"),
    ("768", "76C"),
]


def load_can_profile() -> dict:
    try:
        if CAN_PROFILE_PATH.exists():
            return json.loads(CAN_PROFILE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"srs_tx": None, "srs_rx": None, "discovered_modules": []}


def save_can_profile(profile: dict) -> dict:
    CAN_PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CAN_PROFILE_PATH.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
    return profile


def get_srs_candidates(tx: Optional[str] = None, rx: Optional[str] = None) -> list[tuple[str, str]]:
    if tx and rx:
        return [(normalize_can_id(tx), normalize_can_id(rx))]
    prof = load_can_profile()
    candidates = list(SRS_CANDIDATE_IDS)
    if prof.get("srs_tx") and prof.get("srs_rx"):
        pinned = (normalize_can_id(prof["srs_tx"]), normalize_can_id(prof["srs_rx"]))
        if pinned in candidates:
            candidates.remove(pinned)
        candidates.insert(0, pinned)
    return candidates

UDS_NRC_ES: dict[str, str] = {
    "11": "Servicio no soportado por el módulo (ServiceNotSupported)",
    "12": "Subfunción no soportada (SubFunctionNotSupported)",
    "13": "Longitud o formato de mensaje incorrecto",
    "22": "Condiciones no cumplidas (ej. motor encendido, velocidad > 0 o batería < 11.8V)",
    "24": "Secuencia de solicitud incorrecta",
    "31": "Solicitud fuera de rango (RequestOutOfRange)",
    "33": "Acceso de seguridad denegado (SecurityAccessDenied — requiere desbloqueo/SGW)",
    "35": "Llave de seguridad inválida",
    "78": "Respuesta pendiente (ResponsePending)",
    "7F": "Servicio no soportado en la sesión actual",
}

FTB_DESCRIPTIONS: dict[str, str] = {
    "11": "Cortocircuito a masa (Circuit Short To Ground)",
    "12": "Cortocircuito a batería/positivo (Circuit Short To Battery)",
    "13": "Circuito abierto / Ficha desconectada o falso contacto (Circuit Open)",
    "14": "Cortocircuito a masa o circuito abierto",
    "15": "Cortocircuito a batería o circuito abierto",
    "1A": "Resistencia del circuito por debajo del umbral",
    "1B": "Resistencia del circuito por encima del umbral",
    "1C": "Voltaje del circuito fuera de rango",
    "1D": "Corriente del circuito fuera de rango",
    "1E": "Resistencia fuera de rango",
    "2F": "Señal errática o intermitente",
    "87": "Mensaje faltante en bus CAN",
    "96": "Falla interna de componente",
}

SRS_INFO_DIDS: list[tuple[str, str]] = [
    ("F190", "VIN guardado en Central"),
    ("F187", "Número de Pieza (Part Number)"),
    ("F18A", "Proveedor / Fabricante ECU"),
    ("F197", "Nombre de Sistema ECU"),
    ("F18C", "Número de Serie ECU"),
    ("F194", "Número de Software"),
    ("F195", "Versión de Software"),
]

DTC_STATUS_BITS = [
    (0x01, "TestFailed (Falla activa ahora)"),
    (0x02, "TestFailedThisOperationCycle"),
    (0x04, "PendingDTC"),
    (0x08, "ConfirmedDTC"),
    (0x10, "TestNotCompletedSinceLastClear"),
    (0x20, "TestFailedSinceLastClear"),
    (0x40, "TestNotCompletedThisOperationCycle"),
    (0x80, "WarningIndicatorRequested (Testigo ON)"),
]


def decode_status_mask(mask: int) -> list[str]:
    return [label for bit, label in DTC_STATUS_BITS if mask & bit]


def check_uds_negative_response(payloads: list[str], expected_sid: Optional[str] = None) -> Optional[dict]:
    for p in payloads:
        if p.startswith("7F") and len(p) >= 6:
            req_sid = p[2:4]
            nrc = p[4:6]
            if expected_sid and req_sid != expected_sid.upper():
                continue
            return {
                "nrc": nrc,
                "message": UDS_NRC_ES.get(nrc, f"Código de rechazo UDS 0x{nrc}"),
                "raw": p,
            }
    return None


def parse_uds_19_02_dtcs(raw: str, expected_rx: Optional[str] = None) -> tuple[list[dict], Optional[str]]:
    """
    Parse UDS 0x19 0x02 (reply 59 02 <availabilityMask> [<DTC_H><DTC_M><FTB><Status>]...).
    Returns (dtcs_list, availability_mask_hex).
    """
    payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
    dtcs = []
    seen = set()
    avail_mask_hex = None

    for p in payloads:
        if not p.startswith("5902") or len(p) < 6:
            continue
        avail_mask_hex = p[4:6]
        avail_mask_int = int(avail_mask_hex, 16)
        rest = p[6:]
        bytes_arr = [int(rest[i : i + 2], 16) for i in range(0, len(rest) - 1, 2)]
        for i in range(0, len(bytes_arr) - 3, 4):
            b1, b2, ftb, status = bytes_arr[i], bytes_arr[i + 1], bytes_arr[i + 2], bytes_arr[i + 3]
            if b1 == 0 and b2 == 0:
                continue
            code = decode_dtc_pair(b1, b2)
            ftb_hex = f"{ftb:02X}"
            full_code = f"{code}-{ftb_hex}" if ftb else code
            if full_code not in seen:
                seen.add(full_code)
                effective_status = status & avail_mask_int if avail_mask_int else status
                test_failed = bool(effective_status & 0x01)
                confirmed = bool(effective_status & 0x08)
                mil_on = bool(effective_status & 0x80)
                status_bits = decode_status_mask(effective_status)
                status_labels = []
                if test_failed:
                    status_labels.append("Activo (TestFailed)")
                if effective_status & 0x02:
                    status_labels.append("Falló en este ciclo")
                if effective_status & 0x04:
                    status_labels.append("Pendiente")
                if confirmed:
                    status_labels.append("Confirmado")
                if effective_status & 0x10:
                    status_labels.append("Test no completado desde borrado")
                if effective_status & 0x20:
                    status_labels.append("Falló desde último borrado")
                if effective_status & 0x40:
                    status_labels.append("Test no completado en este ciclo")
                if mil_on:
                    status_labels.append("Luz Testigo ON")

                base_desc = DTC_DESCRIPTIONS.get(
                    code, "Código específico Nissan (verificar subcódigo FTB en manual)"
                )
                ftb_desc = FTB_DESCRIPTIONS.get(ftb_hex, "")
                full_desc = f"{base_desc} — {ftb_desc}" if ftb_desc else base_desc

                dtcs.append({
                    "code": full_code,
                    "base_code": code,
                    "raw_dtc_bytes": f"{b1:02X}{b2:02X}{ftb_hex}",
                    "ftb": ftb_hex,
                    "ftb_description": ftb_desc,
                    "test_failed": test_failed,
                    "confirmed": confirmed,
                    "mil_on": mil_on,
                    "status_hex": f"0x{status:02X}",
                    "status_effective_hex": f"0x{effective_status:02X}",
                    "status_bits": status_bits,
                    "status_text": ", ".join(status_labels) or "Almacenado",
                    "description": full_desc,
                })
    return dtcs, avail_mask_hex


def parse_19_01_dtc_count(raw: str, expected_rx: Optional[str] = None) -> dict:
    """
    Parse UDS 0x19 0x01 (reportNumberOfDTCByStatusMask):
    59 01 <DTCStatusAvailabilityMask:1> <DTCFormatIdentifier:1> <DTCCountHi:1> <DTCCountLo:1>
    """
    payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
    if check_uds_negative_response(payloads, "19"):
        return {}
    for p in payloads:
        idx = p.find("5901")
        if idx == -1 or len(p) < idx + 12:
            continue
        mask_val = int(p[idx + 4 : idx + 6], 16)
        fmt_val = int(p[idx + 6 : idx + 8], 16)
        dtc_count = int(p[idx + 8 : idx + 12], 16)
        return {
            "availability_mask_hex": f"0x{mask_val:02X}",
            "supported_status_bits": decode_status_mask(mask_val),
            "dtc_format_hex": f"0x{fmt_val:02X}",
            "dtc_count": dtc_count,
        }
    return {}


def parse_19_0a_supported_dtcs(raw: str, expected_rx: Optional[str] = None) -> dict:
    """Parse UDS 0x19 0x0A (reportSupportedDTC): 59 0A <availMask:1> [<DTC:3><status:1>]..."""
    payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
    for p in payloads:
        idx = p.find("590A")
        if idx == -1 or len(p) < idx + 6:
            continue
        mask_val = int(p[idx + 4 : idx + 6], 16)
        rest = p[idx + 6 :]
        bytes_arr = [int(rest[i : i + 2], 16) for i in range(0, len(rest) - 1, 2)]
        supported = []
        for i in range(0, len(bytes_arr) - 3, 4):
            b1, b2, ftb, status = bytes_arr[i], bytes_arr[i + 1], bytes_arr[i + 2], bytes_arr[i + 3]
            if b1 == 0 and b2 == 0:
                continue
            code = decode_dtc_pair(b1, b2)
            ftb_hex = f"{ftb:02X}"
            supported.append({
                "code": f"{code}-{ftb_hex}" if ftb else code,
                "base_code": code,
                "status_hex": f"0x{status:02X}",
            })
        b0010_supported = [d for d in supported if d["base_code"] == "B0010"]
        b0011_supported = [d for d in supported if d["base_code"] == "B0011"]
        return {
            "availability_mask_hex": f"0x{mask_val:02X}",
            "supported_status_bits": decode_status_mask(mask_val),
            "supported_dtc_count": len(supported),
            "b0010_entries": b0010_supported,
            "b0011_entries": b0011_supported,
        }
    return {}


def parse_19_03_snapshot_ids(raw: str, expected_rx: Optional[str] = None) -> list[dict]:
    """Parse UDS 0x19 0x03 (reportDTCSnapshotIdentification): 59 03 [<DTC:3><RecNum:1>]..."""
    payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
    entries = []
    for p in payloads:
        idx = p.find("5903")
        if idx == -1:
            continue
        rest = p[idx + 4 :]
        bytes_arr = [int(rest[i : i + 2], 16) for i in range(0, len(rest) - 1, 2)]
        for i in range(0, len(bytes_arr) - 3, 4):
            b1, b2, ftb, rec = bytes_arr[i], bytes_arr[i + 1], bytes_arr[i + 2], bytes_arr[i + 3]
            if b1 == 0 and b2 == 0:
                continue
            code = decode_dtc_pair(b1, b2)
            entries.append({
                "code": f"{code}-{ftb:02X}" if ftb else code,
                "dtc_hex": f"{b1:02X}{b2:02X}{ftb:02X}",
                "record_num": f"0x{rec:02X}",
            })
    return entries


def _parse_19_04_snapshot(raw: str, expected_rx: Optional[str] = None) -> list[dict]:
    """
    Parse UDS 19 04 ISO 14229 envelope:
    59 04 <DTC:3> <Status:1> <RecordNum:1> <NumDIDs:1> [<DID:2><Data...>]...
    Returns deterministic envelope fields + raw payload without inventing unverified DID lengths.
    """
    payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
    records = []
    for p in payloads:
        idx = p.find("5904")
        if idx == -1 or len(p) < idx + 12:
            continue
        rest = p[idx + 12 :]  # skip 59 04 + DTC(3B) + Status(1B)
        if len(rest) >= 4:
            rec_num = rest[:2]
            num_dids = int(rest[2:4], 16)
            data_after = rest[4:]
            first_did = data_after[:4] if len(data_after) >= 4 else ""
            rec: dict = {
                "record_num": f"0x{rec_num}",
                "num_dids": num_dids,
                "first_did_hint": first_did,
                "raw_hex": rest,
            }
            # Bosch Kicks ACU (0285015638) stores DID 1000 (3 bytes u24) at start of 19 04 snapshot
            if first_did == "1000" and len(data_after) >= 10:
                val_hex = data_after[4:10]
                u24 = int(val_hex, 16)
                rec["did_1000_hex"] = val_hex
                rec["did_1000_u24"] = u24
                rec["did_1000_note"] = (
                    f"[INFERIDO] Posible odómetro al grabarse la falla: {u24} km (verificar contra tablero)"
                )
            records.append(rec)
        elif rest:
            records.append({"raw_hex": rest})
    return records


def _parse_19_06_extended_data(raw: str, expected_rx: Optional[str] = None) -> list[dict]:
    """Parse UDS 19 06 ISO 14229 envelope: 59 06 <DTC:3> <Status:1> <ExtRecNum:1> <DataBytes...>."""
    payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
    records = []
    for p in payloads:
        idx = p.find("5906")
        if idx == -1 or len(p) < idx + 12:
            continue
        rest = p[idx + 12 :]
        if len(rest) >= 4:
            rec_num = rest[:2]
            data_hex = rest[2:]
            vals = [int(data_hex[i : i + 2], 16) for i in range(0, len(data_hex) - 1, 2)]
            records.append({
                "record": f"0x{rec_num}",
                "hex": data_hex,
                "bytes_dec": vals,
                "first_byte_dec": vals[0] if vals else None,
            })
    return records


def _hex_to_clean_ascii(hex_data: str) -> str:
    chars = []
    for i in range(0, len(hex_data) - 1, 2):
        val = int(hex_data[i : i + 2], 16)
        if 32 <= val <= 126:
            chars.append(chr(val))
    ascii_str = "".join(chars).strip()
    return (
        ascii_str
        if len(ascii_str) >= 3 and sum(c.isalnum() or c in "-_. /" for c in ascii_str) >= len(ascii_str) * 0.6
        else ""
    )


async def _enter_extended_session(client: ELM327Client, expected_rx: str) -> str:
    """Try 10 03 (Extended Session), falling back to 10 C0 (Alliance Extended Session) on NRC 0x12."""
    for sub in ("03", "C0"):
        raw = await client.send_command(f"10{sub}", timeout=1.5)
        if client.is_error_response(raw):
            continue
        payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
        if any(f"50{sub}" in p for p in payloads):
            return sub
        nrc = check_uds_negative_response(payloads, "10")
        if nrc and nrc["nrc"] == "12":
            continue
    return "01"


async def _exit_session(client: ELM327Client):
    try:
        # Must exceed ATSTFF (~1.02s) so non-responding ECUs return NO DATA cleanly instead of TIMEOUT
        await client.send_command("1001", timeout=1.5)
    except Exception:
        pass


async def _read_single_did(client: ELM327Client, did_hex: str, expected_rx: str, tx_id: Optional[str] = None) -> Optional[dict]:
    cmd = f"22{did_hex.upper()}"
    allowed, _ = validate_srs_uds_command(cmd, tx_id or "", expected_rx, source="api")
    if not allowed:
        return None
    raw = await client.send_command(cmd, timeout=1.5)
    if client.is_error_response(raw):
        return None
    payloads = strip_can_header_and_reassemble(raw, expected_rx=expected_rx)
    if check_uds_negative_response(payloads, "22"):
        return None
    prefix = f"62{did_hex.upper()}"
    for p in payloads:
        idx = p.find(prefix)
        if idx != -1:
            data_hex = p[idx + len(prefix) :]
            if not data_hex:
                continue
            return {
                "did": did_hex.upper(),
                "hex": data_hex,
                "ascii": _hex_to_clean_ascii(data_hex),
                "bytes": [int(data_hex[i : i + 2], 16) for i in range(0, len(data_hex) - 1, 2)],
            }
    return None


async def probe_and_read_module(client: ELM327Client, mod: dict) -> dict:
    """Query a single Nissan CAN module via UDS 19 02 FF with strict RX filtering and 10 03/C0 fallback."""
    attempts = [(mod["tx"], mod["rx"])]
    if mod.get("alt_tx") and mod.get("alt_rx"):
        attempts.append((mod["alt_tx"], mod["alt_rx"]))

    last_raw = ""
    for tx, rx in attempts:
        await client.set_can_target(tx, rx)
        try:
            await _enter_extended_session(client, expected_rx=rx)
            # Try 190209 first: matches the real availability mask (0x09) of Bosch ACU 0285015638
            for sub in ("190209", "1902FF", "190208"):
                raw = await client.send_command(sub, timeout=2.5)
                last_raw = raw
                if client.is_error_response(raw):
                    continue
                payloads = strip_can_header_and_reassemble(raw, expected_rx=rx)
                nrc = check_uds_negative_response(payloads, "19")
                if nrc:
                    if sub == "190208":
                        return {
                            "id": mod["id"],
                            "name": mod["name"],
                            "reachable": True,
                            "tx": tx,
                            "rx": rx,
                            "dtcs": [],
                            "warning": nrc["message"],
                            "raw": raw,
                            "notes": mod["notes"],
                        }
                    continue

                dtcs, avail_mask = parse_uds_19_02_dtcs(raw, expected_rx=rx)
                if avail_mask is None:
                    # Unheaded / mismatched CAN frame rejected by strict expected_rx filter; avoid false positive
                    continue
                return {
                    "id": mod["id"],
                    "name": mod["name"],
                    "reachable": True,
                    "tx": tx,
                    "rx": rx,
                    "availability_mask": avail_mask,
                    "dtcs": dtcs,
                    "raw": raw,
                    "notes": mod["notes"],
                }
        finally:
            await _exit_session(client)

    return {
        "id": mod["id"],
        "name": mod["name"],
        "reachable": False,
        "tx": mod["tx"],
        "rx": mod["rx"],
        "dtcs": [],
        "warning": "Sin respuesta del módulo (NO DATA)",
        "raw": last_raw,
        "notes": mod["notes"],
    }


async def clear_module_dtcs_uds(
    client: ELM327Client,
    module_id: str,
    tx_override: Optional[str] = None,
    rx_override: Optional[str] = None,
    confirm_srs_clear: bool = False,
) -> dict:
    """Attempt UDS 0x14 FF FF FF (ClearDiagnosticInformation) on a specific Nissan module."""
    mod = next((m for m in NISSAN_MODULES if m["id"] == module_id), None)
    if not mod:
        return {"success": False, "message": f"Módulo desconocido: {module_id}"}

    if tx_override and rx_override:
        attempts = [(normalize_can_id(tx_override), normalize_can_id(rx_override))]
    elif module_id == "SRS":
        attempts = get_srs_candidates()
    else:
        attempts = [(mod["tx"], mod["rx"])]
        if mod.get("alt_tx") and mod.get("alt_rx"):
            attempts.append((mod["alt_tx"], mod["alt_rx"]))

    # Defense-in-depth guard: block any SRS clear unless explicitly confirmed
    first_tx, first_rx = attempts[0]
    if module_id == "SRS" or is_srs_target(first_tx, first_rx):
        allowed, reason = validate_srs_uds_command(
            "14FFFFFF", first_tx, first_rx, confirm_srs_clear=confirm_srs_clear, source="api"
        )
        if not allowed:
            return {"success": False, "blocked": True, "module": module_id, "message": reason}

    try:
        for tx, rx in attempts:
            for attempt in range(2):
                await client.set_can_target(tx, rx, flow_control=(attempt == 0))
                try:
                    if attempt > 0:
                        await asyncio.sleep(0.3)
                        await client.send_command("3E00", timeout=1.5)
                    await _enter_extended_session(client, expected_rx=rx)
                    raw = await client.send_command("14FFFFFF", timeout=3.5)
                    if client.is_error_response(raw):
                        continue

                    payloads = strip_can_header_and_reassemble(raw, expected_rx=rx)
                    if any("54" in p for p in payloads):
                        return {
                            "success": True,
                            "module": module_id,
                            "tx": tx,
                            "rx": rx,
                            "raw": raw,
                            "message": f"Comando aceptado por {mod['name']} en {tx}/{rx} (respuesta positiva 0x54). Si la falla física persiste, el testigo volverá a encenderse.",
                        }

                    nrc = check_uds_negative_response(payloads, "14")
                    if nrc:
                        return {
                            "success": False,
                            "module": module_id,
                            "tx": tx,
                            "rx": rx,
                            "raw": raw,
                            "message": f"El módulo {mod['name']} ({tx}/{rx}) rechazó el borrado: {nrc['message']}",
                        }
                finally:
                    await _exit_session(client)

        return {
            "success": False,
            "module": module_id,
            "message": f"No hubo respuesta de {mod['name']} (NO DATA). Ejecuta 'Descubrir Bus CAN' para confirmar el ID TX/RX exacto de este módulo.",
        }
    finally:
        await client.reset_can_target()


async def monitor_srs_live_once(
    client: ELM327Client, tx: Optional[str] = None, rx: Optional[str] = None
) -> dict:
    """
    Poll SRS module UDS 19 02 FF to check TestFailed bit 0 and Confirmed bit 3.
    Note: Some SRS ECUs latch TestFailed for the entire ignition cycle (require IGN OFF->ON to re-test).
    Retries once per candidate with TesterPresent wake-up if first attempt gets NO DATA.
    """
    candidates = get_srs_candidates(tx, rx)
    max_attempts = 2
    try:
        for cand_tx, cand_rx in candidates:
            for attempt in range(max_attempts):
                await client.set_can_target(cand_tx, cand_rx, flow_control=(attempt == 0))
                try:
                    if attempt > 0:
                        await asyncio.sleep(0.3)
                        await client.send_command("3E00", timeout=1.5)
                    await _enter_extended_session(client, expected_rx=cand_rx)
                    # Try 190209 first: matches the real availability mask (0x09) of Bosch ACU 0285015638
                    for sub in ("190209", "1902FF", "190208"):
                        raw = await client.send_command(sub, timeout=4.5)
                        if client.is_error_response(raw):
                            continue
                        payloads = strip_can_header_and_reassemble(raw, expected_rx=cand_rx)
                        if check_uds_negative_response(payloads, "19"):
                            continue

                        dtcs, avail_mask = parse_uds_19_02_dtcs(raw, expected_rx=cand_rx)
                        any_active = any(d.get("test_failed", False) for d in dtcs)
                        return {
                            "reachable": True,
                            "tx": cand_tx,
                            "rx": cand_rx,
                            "availability_mask": avail_mask,
                            "dtcs": dtcs,
                            "circuit_ok_now": not any_active,
                            "can_clear_permanently": (len(dtcs) > 0 and not any_active),
                            "raw": raw,
                        }
                finally:
                    await _exit_session(client)

        return {
            "reachable": False,
            "tx": candidates[0][0],
            "rx": candidates[0][1],
            "dtcs": [],
            "circuit_ok_now": False,
            "can_clear_permanently": False,
            "warning": "Sin respuesta del módulo SRS (NO DATA). Ejecuta 'Descubrir Bus CAN' o verifica contacto ON.",
        }
    finally:
        await client.reset_can_target()


async def discover_can_modules_safe(client: ELM327Client) -> dict:
    """
    100% harmless read-only CAN bus sweep across 0x740-0x75F (rx = tx+0x20),
    0x770/0x778 and 0x7E0-0x7E7 using ONLY 22 F18A / F197 / F187 / F190 / 3E 00.
    Never uses 10 02, 27, 2E, 2F, 31 or 14. Identifies each ECU by its real DIDs.
    """
    pairs = [(f"{tx:03X}", f"{tx + 0x20:03X}") for tx in range(0x740, 0x760)]
    pairs.append(("770", "778"))
    pairs.extend([(f"{tx:03X}", f"{tx + 0x08:03X}") for tx in range(0x7E0, 0x7E8)])

    discovered = []
    try:
        for tx, rx in pairs:
            await client.set_can_target(tx, rx)
            # Harmless TesterPresent probe first (timeout > ATSTFF 1.02s to avoid false TIMEOUT)
            raw_tp = await client.send_command("3E00", timeout=1.5)
            tp_payloads = strip_can_header_and_reassemble(raw_tp, expected_rx=rx)
            responded_tp = any("7E00" in p or p.startswith("7F3E") for p in tp_payloads)

            # Also try 22 F190 directly (some ECUs answer 22 without 3E)
            f190 = await _read_single_did(client, "F190", expected_rx=rx, tx_id=tx)
            if not responded_tp and not f190:
                continue

            ident = {}
            if f190:
                ident["F190"] = f190["ascii"] or f190["hex"]
            for did in ("F187", "F18A", "F197"):
                val = await _read_single_did(client, did, expected_rx=rx, tx_id=tx)
                if val:
                    ident[did] = val["ascii"] or val["hex"]

            discovered.append({
                "tx": tx,
                "rx": rx,
                "ident": ident,
                "likely_role": _guess_module_role(tx, ident),
            })

        prof = load_can_profile()
        prof["discovered_modules"] = discovered
        for item in discovered:
            if "Confirmado por DID" in item["likely_role"]:
                prof["srs_tx"] = item["tx"]
                prof["srs_rx"] = item["rx"]
        save_can_profile(prof)
        return {"scanned_pairs": len(pairs), "found": discovered}
    finally:
        await client.reset_can_target()


def _guess_module_role(tx: str, ident: dict) -> str:
    joined = " ".join(ident.values()).upper()
    if any(k in joined for k in ("SRS", "ACU", "AIRBAG", "98820", "AUTOLIV", "VEONEER")):
        return "SRS / Airbag (Confirmado por DID)"
    if "7E0" == tx:
        return "ECM (Motor)"
    mapping = {
        "740": "ABS / VDC (probable)",
        "742": "EPS Dirección (probable)",
        "743": "METER / Tablero (probable)",
        "744": "HVAC o SRS (verificar DIDs/DTCs)",
        "745": "BCM (probable)",
        "74D": "IPDM (probable)",
        "752": "SRS / Airbag (probable Alliance)",
        "770": "SRS / Airbag (probable Nissan)",
    }
    return mapping.get(tx, "Módulo CAN detectado")


async def inspect_srs_deep(
    client: ELM327Client, tx: Optional[str] = None, rx: Optional[str] = None
) -> dict:
    """
    Forensic read-only inspection of Nissan SRS/Airbag module BEFORE any clearing or physical work:
    - ECU Identity: 22 F190, F187, F18A, F197, F18C, F194, F195
    - Supported DTCs & Availability Mask: 19 0A
    - Current/Confirmed DTCs: 19 02 FF
    - Snapshot Identification: 19 03
    - Freeze Frame Snapshot (19 04) + Extended Data Counters (19 06) per DTC
    """
    candidates = get_srs_candidates(tx, rx)
    timestamp = datetime.now().isoformat(timespec="seconds")
    max_attempts = 2  # Up to 2 attempts per candidate pair
    debug_attempts: list[dict] = []
    try:
        active_tx, active_rx = None, None
        session_used = "01"
        session_confirmed_pair: Optional[tuple[str, str, str]] = None
        dtc_read_ok = False
        dtcs = []
        avail_mask = None
        raw_dtc = ""

        async def _try_19_02(cand_rx: str, attempt_log: dict, label_prefix: str = "") -> bool:
            nonlocal raw_dtc, dtcs, avail_mask
            # Try 190209 first: matches the real availability mask (0x09) of Bosch ACU 0285015638
            for sub in ("190209", "1902FF", "190208"):
                raw = await client.send_command(sub, timeout=5.5)
                attempt_log["responses"].append({"sub": f"{label_prefix}{sub}", "raw": raw[:120] if raw else ""})
                if client.is_error_response(raw):
                    continue
                payloads = strip_can_header_and_reassemble(raw, expected_rx=cand_rx)
                if not check_uds_negative_response(payloads, "19"):
                    raw_dtc = raw
                    dtcs, avail_mask = parse_uds_19_02_dtcs(raw, expected_rx=cand_rx)
                    return True
            return False

        for cand_tx, cand_rx in candidates:
            for attempt in range(max_attempts):
                use_fc = attempt == 0
                await client.set_can_target(cand_tx, cand_rx, flow_control=use_fc)
                attempt_log: dict = {
                    "tx": cand_tx,
                    "rx": cand_rx,
                    "attempt": attempt + 1,
                    "flow_control": "ATFCSM1" if use_fc else "ATFCSM0",
                    "responses": [],
                }
                try:
                    if attempt > 0:
                        await asyncio.sleep(0.3)
                        tp_raw = await client.send_command("3E00", timeout=1.5)
                        attempt_log["tester_present"] = tp_raw

                    if attempt == 0:
                        session_used = await _enter_extended_session(client, expected_rx=cand_rx)
                        attempt_log["session"] = session_used
                        if session_used in ("03", "C0") and not session_confirmed_pair:
                            session_confirmed_pair = (cand_tx, cand_rx, session_used)
                        if await _try_19_02(cand_rx, attempt_log):
                            active_tx, active_rx = cand_tx, cand_rx
                            dtc_read_ok = True
                    else:
                        # Attempt 2: try Default Session (10 01) first with ATFCSM0, then Extended Session
                        await client.send_command("1001", timeout=1.5)
                        attempt_log["session"] = "01"
                        if await _try_19_02(cand_rx, attempt_log, label_prefix="01:"):
                            active_tx, active_rx = cand_tx, cand_rx
                            session_used = "01"
                            dtc_read_ok = True
                        else:
                            session_used = await _enter_extended_session(client, expected_rx=cand_rx)
                            attempt_log["session_ext"] = session_used
                            if session_used in ("03", "C0") and not session_confirmed_pair:
                                session_confirmed_pair = (cand_tx, cand_rx, session_used)
                            if await _try_19_02(cand_rx, attempt_log):
                                active_tx, active_rx = cand_tx, cand_rx
                                dtc_read_ok = True

                    debug_attempts.append(attempt_log)
                    if active_tx:
                        break
                finally:
                    if not active_tx:
                        await _exit_session(client)
                if active_tx:
                    break
            # Early stop: once a pair answers 50 03 / 50 C0 positively, do not probe remaining pairs (e.g. 770/778, 768/76C)
            if active_tx or session_confirmed_pair:
                break

        # If 19 02 failed on all attempts, but 10 03 / 10 C0 positively answered, still proceed with DIDs/19 0A/19 03
        if (not active_tx or not active_rx) and session_confirmed_pair:
            active_tx, active_rx, session_used = session_confirmed_pair
            await client.set_can_target(active_tx, active_rx, flow_control=True)
            session_used = await _enter_extended_session(client, expected_rx=active_rx)

        if not active_tx or not active_rx:
            tried_pairs = ", ".join(f"{c[0]}/{c[1]}" for c in candidates)
            return {
                "reachable": False,
                "timestamp": timestamp,
                "warning": f"No se detectó respuesta del módulo SRS en {tried_pairs}.",
                "debug_attempts": debug_attempts,
            }

        prof = load_can_profile()
        prof["srs_tx"] = active_tx
        prof["srs_rx"] = active_rx
        save_can_profile(prof)

        try:
            # 1. ECU Identification DIDs
            ecu_info = []
            for did, label in SRS_INFO_DIDS:
                val = await _read_single_did(client, did, expected_rx=active_rx, tx_id=active_tx)
                if val:
                    ecu_info.append({
                        "did": did,
                        "label": label,
                        "value": val["ascii"] or val["hex"],
                        "hex": val["hex"],
                    })

            # 2. 19 01 FF Number of DTCs by Status Mask (short 1-frame UDS check)
            raw_19_01 = await client.send_command("1901FF", timeout=2.5)
            dtc_count_info = (
                parse_19_01_dtc_count(raw_19_01, expected_rx=active_rx)
                if not client.is_error_response(raw_19_01)
                else {}
            )

            # 3. 19 0A Supported DTCs + Availability Mask
            raw_19_0a = await client.send_command("190A", timeout=4.0)
            supported_info = (
                parse_19_0a_supported_dtcs(raw_19_0a, expected_rx=active_rx)
                if not client.is_error_response(raw_19_0a)
                else {}
            )

            # 4. 19 03 Snapshot IDs
            raw_19_03 = await client.send_command("1903", timeout=3.5)
            snapshot_index = (
                parse_19_03_snapshot_ids(raw_19_03, expected_rx=active_rx)
                if not client.is_error_response(raw_19_03)
                else []
            )

            # 5. Per-DTC Snapshot (19 04) and Extended Data (19 06)
            enriched_dtcs = []
            for d in dtcs:
                raw_bytes = d.get("raw_dtc_bytes")
                snap_records = []
                ext_records = []
                snap_raw = ""
                ext_raw = ""
                if raw_bytes and len(raw_bytes) == 6:
                    snap_raw = await client.send_command(f"1904{raw_bytes}FF", timeout=3.5)
                    if not client.is_error_response(snap_raw):
                        snap_records = _parse_19_04_snapshot(snap_raw, expected_rx=active_rx)
                    ext_raw = await client.send_command(f"1906{raw_bytes}FF", timeout=3.5)
                    if not client.is_error_response(ext_raw):
                        ext_records = _parse_19_06_extended_data(ext_raw, expected_rx=active_rx)

                enriched_dtcs.append({
                    **d,
                    "snapshot_records": snap_records,
                    "snapshot_raw": snap_raw,
                    "extended_records": ext_records,
                    "extended_raw": ext_raw,
                })

            result = {
                "reachable": True,
                "timestamp": timestamp,
                "tx": active_tx,
                "rx": active_rx,
                "session_used": f"10 {session_used}",
                "availability_mask": avail_mask or dtc_count_info.get("availability_mask_hex"),
                "ecu_info": ecu_info,
                "dtc_count_info": dtc_count_info,
                "supported_info": supported_info,
                "snapshot_index": snapshot_index,
                "dtcs": enriched_dtcs,
                "raw_dtc": raw_dtc,
                "raw_19_01": raw_19_01,
                "raw_19_0a": raw_19_0a,
                "raw_19_03": raw_19_03,
            }
            if not dtc_read_ok:
                result["warning"] = (
                    f"El módulo SRS ({active_tx}/{active_rx}) respondió a sesión 10 {session_used}, "
                    "pero 19 02 no devolvió DTCs (ver debug_attempts)."
                )
                result["debug_attempts"] = debug_attempts
            return result
        finally:
            await _exit_session(client)
    finally:
        await client.reset_can_target()
