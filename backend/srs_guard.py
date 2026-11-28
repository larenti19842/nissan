"""
Defense-in-depth SRS safety guard and local JSONL audit logger.
Blocks dangerous UDS write/routine/security commands when targeting SRS CAN IDs
unless explicitly unlocked for advanced console use, and logs every decision.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
AUDIT_LOG_PATH = BASE_DIR / "logs" / "srs_audit.jsonl"

# Known Nissan/Alliance SRS CAN TX/RX IDs (normalized 3-hex uppercase, no leading 0)
SRS_CAN_IDS: set[str] = {"752", "772", "770", "778", "768", "76C"}

# Explicitly forbidden UDS Service IDs towards SRS
FORBIDDEN_SRS_SIDS: dict[str, str] = {
    "11": "ECUReset (0x11) bloqueado por seguridad en módulo SRS",
    "27": "SecurityAccess (0x27) bloqueado por seguridad en módulo SRS",
    "2E": "WriteDataByIdentifier (0x2E) bloqueado por seguridad en módulo SRS",
    "2F": "InputOutputControl (0x2F) bloqueado por seguridad en módulo SRS",
    "31": "RoutineControl (0x31) bloqueado por seguridad en módulo SRS",
    "34": "RequestDownload (0x34) bloqueado por seguridad en módulo SRS",
    "36": "TransferData (0x36) bloqueado por seguridad en módulo SRS",
    "37": "RequestTransferExit (0x37) bloqueado por seguridad en módulo SRS",
}


def normalize_can_id(raw_id: Optional[str]) -> str:
    """Normalize CAN ID like '0752' or ' 752 ' -> '752'."""
    if not raw_id:
        return ""
    cleaned = re.sub(r"[^0-9A-Fa-f]", "", raw_id).upper().lstrip("0")
    return cleaned or "0"


def normalize_command(cmd: str) -> str:
    """Strip spaces/tabs and uppercase: 'at sh 0752' -> 'ATSH0752', '2e f1 90' -> '2EF190'."""
    return re.sub(r"\s+", "", cmd or "").upper()


def is_srs_target(tx_id: Optional[str], rx_id: Optional[str] = None, extra_srs_ids: Optional[set[str]] = None) -> bool:
    known = SRS_CAN_IDS | (extra_srs_ids or set())
    return normalize_can_id(tx_id) in known or normalize_can_id(rx_id) in known


def log_srs_audit(
    source: str,
    tx_id: Optional[str],
    rx_id: Optional[str],
    command: str,
    decision: str,
    reason: str,
    extra: Optional[dict] = None,
) -> None:
    try:
        AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "source": source,
            "tx": normalize_can_id(tx_id) or "7DF",
            "rx": normalize_can_id(rx_id) or None,
            "command": normalize_command(command),
            "decision": decision,
            "reason": reason,
        }
        if extra:
            entry["extra"] = extra
        with AUDIT_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def validate_srs_uds_command(
    cmd: str,
    tx_id: Optional[str],
    rx_id: Optional[str] = None,
    confirm_srs_clear: bool = False,
    advanced_unlock: bool = False,
    source: str = "api",
    extra_srs_ids: Optional[set[str]] = None,
) -> tuple[bool, str]:
    """
    Validate a command against the strict SRS whitelist when target is SRS.
    Returns (allowed, reason). Also records audit entry when target is SRS or command alters header to SRS.
    """
    norm = normalize_command(cmd)
    if not norm:
        return False, "Comando vacío"

    # Detect ATSH header switch toward an SRS ID
    if norm.startswith("ATSH"):
        target = normalize_can_id(norm[4:])
        if is_srs_target(target, extra_srs_ids=extra_srs_ids):
            log_srs_audit(source, target, rx_id, norm, "ALLOWED", "Cambio de cabecera lógica hacia posible SRS")
        return True, "OK"

    if norm.startswith("AT"):
        return True, "OK"

    if not is_srs_target(tx_id, rx_id, extra_srs_ids=extra_srs_ids):
        return True, "OK (destino no es SRS)"

    # Target IS SRS -> apply strict whitelist
    sid = norm[:2]

    if sid in FORBIDDEN_SRS_SIDS:
        reason = FORBIDDEN_SRS_SIDS[sid]
        if advanced_unlock and source == "console":
            log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED_ADVANCED", f"{reason} (desbloqueo avanzado explícito)")
            return True, "Permitido por modo avanzado explícito"
        log_srs_audit(source, tx_id, rx_id, norm, "BLOCKED", reason)
        return False, reason

    if sid == "10":
        sub = norm[2:4] if len(norm) >= 4 else ""
        if sub == "02":
            reason = "ProgrammingSession (10 02) bloqueada en módulo SRS"
            if advanced_unlock and source == "console":
                log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED_ADVANCED", reason)
                return True, "Permitido por modo avanzado"
            log_srs_audit(source, tx_id, rx_id, norm, "BLOCKED", reason)
            return False, reason
        if sub in ("01", "03", "C0"):
            log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED", f"Sesión permitida (10 {sub})")
            return True, "OK"
        reason = f"Subfunción de sesión 10 {sub or '??'} no incluida en lista blanca SRS (solo 01, 03, C0)"
        log_srs_audit(source, tx_id, rx_id, norm, "BLOCKED", reason)
        return False, reason

    if sid in ("19", "3E"):
        log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED", f"Servicio de solo lectura UDS 0x{sid}")
        return True, "OK"

    if sid == "22":
        did = norm[2:6] if len(norm) >= 6 else ""
        # Strict default whitelist: standard F180..F19F identification DIDs only
        if len(did) == 4 and did.startswith("F1") and 0x80 <= int(did[2:4], 16) <= 0x9F:
            log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED", f"Lectura DID estándar F1xx ({did})")
            return True, "OK"
        reason = f"DID 0x22 '{did or norm}' fuera de la lista blanca estándar F180–F19F para SRS"
        if advanced_unlock and source == "console":
            log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED_ADVANCED", reason)
            return True, "Permitido por modo avanzado"
        log_srs_audit(source, tx_id, rx_id, norm, "BLOCKED", reason)
        return False, reason

    if sid == "14":
        if confirm_srs_clear or (advanced_unlock and source == "console"):
            log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED", "Borrado DTC SRS (0x14) con confirmación explícita")
            return True, "OK"
        reason = "ClearDiagnosticInformation (0x14) hacia SRS requiere confirmación explícita (confirm_srs_clear=True)"
        log_srs_audit(source, tx_id, rx_id, norm, "BLOCKED", reason)
        return False, reason

    reason = f"Servicio 0x{sid} no permitido por lista blanca de seguridad SRS"
    if advanced_unlock and source == "console":
        log_srs_audit(source, tx_id, rx_id, norm, "ALLOWED_ADVANCED", reason)
        return True, "Permitido por modo avanzado"
    log_srs_audit(source, tx_id, rx_id, norm, "BLOCKED", reason)
    return False, reason
