"""
Forensic raw capture export (JSON/CSV) and byte-by-byte hex diff tool
for UDS 19 04 (Snapshot) and 19 06 (Extended Data) records.
"""

import csv
import io
import re
from typing import Optional


def normalize_hex_bytes(raw_hex: str) -> list[int]:
    """Normalize a hex string (stripping spaces/0x) into a list of byte ints."""
    cleaned = re.sub(r"0x", "", raw_hex or "", flags=re.IGNORECASE)
    cleaned = re.sub(r"[^0-9A-Fa-f]", "", cleaned).upper()
    if len(cleaned) % 2 == 1:
        cleaned = cleaned[:-1]
    return [int(cleaned[i : i + 2], 16) for i in range(0, len(cleaned), 2)]


def diff_hex_records(hex_a: str, hex_b: str) -> dict:
    """
    Compare two raw UDS hex payloads byte by byte.
    Returns per-offset hex A vs B, decimal delta, XOR mask, and modified bit indices.
    """
    bytes_a = normalize_hex_bytes(hex_a)
    bytes_b = normalize_hex_bytes(hex_b)
    max_len = max(len(bytes_a), len(bytes_b))
    rows = []
    changed_offsets = []

    for idx in range(max_len):
        ba: Optional[int] = bytes_a[idx] if idx < len(bytes_a) else None
        bb: Optional[int] = bytes_b[idx] if idx < len(bytes_b) else None
        changed = ba != bb
        if changed:
            changed_offsets.append(idx)

        if ba is not None and bb is not None:
            delta: Optional[int] = bb - ba
            xor_val = ba ^ bb
            changed_bits = [f"bit{bit}" for bit in range(7, -1, -1) if xor_val & (1 << bit)]
            xor_hex = f"0x{xor_val:02X}"
        else:
            delta = None
            changed_bits = []
            xor_hex = "—"

        rows.append({
            "offset": idx,
            "hex_a": f"0x{ba:02X}" if ba is not None else "—",
            "hex_b": f"0x{bb:02X}" if bb is not None else "—",
            "dec_a": ba,
            "dec_b": bb,
            "delta": delta,
            "xor_hex": xor_hex,
            "changed_bits": changed_bits,
            "changed": changed,
        })

    return {
        "len_a": len(bytes_a),
        "len_b": len(bytes_b),
        "changed_count": len(changed_offsets),
        "changed_offsets": changed_offsets,
        "rows": rows,
    }


def capture_to_csv(capture: dict) -> str:
    """Serialize a deep SRS capture dict into a structured forensic CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "timestamp",
        "can_tx",
        "can_rx",
        "battery_voltage",
        "ignition_state",
        "service",
        "identifier",
        "status_hex",
        "raw_hex",
    ])

    ts = capture.get("timestamp", "")
    tx = capture.get("tx", "")
    rx = capture.get("rx", "")
    volt = capture.get("battery_voltage", "")
    ign = capture.get("ignition_state", "")

    for info in capture.get("ecu_info", []):
        writer.writerow([ts, tx, rx, volt, ign, "22", info.get("did", ""), "", info.get("hex", "")])

    if capture.get("raw_dtc"):
        writer.writerow([ts, tx, rx, volt, ign, "19 02", "ALL", capture.get("availability_mask", ""), capture.get("raw_dtc", "")])
    if capture.get("raw_19_0a"):
        writer.writerow([ts, tx, rx, volt, ign, "19 0A", "SUPPORTED", "", capture.get("raw_19_0a", "")])
    if capture.get("raw_19_03"):
        writer.writerow([ts, tx, rx, volt, ign, "19 03", "SNAP_INDEX", "", capture.get("raw_19_03", "")])

    for d in capture.get("dtcs", []):
        if d.get("snapshot_raw"):
            writer.writerow([ts, tx, rx, volt, ign, "19 04", d.get("code", ""), d.get("status_hex", ""), d.get("snapshot_raw", "")])
        if d.get("extended_raw"):
            writer.writerow([ts, tx, rx, volt, ign, "19 06", d.get("code", ""), d.get("status_hex", ""), d.get("extended_raw", "")])

    return buf.getvalue()
