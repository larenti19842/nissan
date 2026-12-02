"""
Local SQLite persistence for Nissan Kicks 1.6 Advance MT 2022 (P15 · Brasil · HR16DE).
Stores the configurable vehicle profile (chassis VIN, plate, odometer, service notes)
and scan/inspection history under data/kicks.db (excluded from VCS).
"""

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "kicks.db"

DEFAULT_VEHICLE_PROFILE: dict[str, Any] = {
    "model": "Nissan Kicks 1.6 Advance MT 2022",
    "platform": "P15 · Brasil · HR16DE 1.6L (MT, sin CVT, sin ADAS Exclusive, sin SGW)",
    "vin_chassis": "",
    "plate": "",
    "odometer_km": None,
    "service_notes": "",
}


def _resolve_db_path(db_path: Optional[Path] = None) -> Path:
    path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = _resolve_db_path(db_path)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[Path] = None) -> Path:
    """Create SQLite tables if missing and seed the default Kicks 1.6 Advance MT profile."""
    resolved = _resolve_db_path(db_path)
    with closing(_connect(resolved)) as conn, conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS vehicle_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                model TEXT NOT NULL,
                platform TEXT NOT NULL,
                vin_chassis TEXT NOT NULL DEFAULT '',
                plate TEXT NOT NULL DEFAULT '',
                odometer_km INTEGER,
                service_notes TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scan_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                kind TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL
            )
            """
        )
        row = conn.execute("SELECT id FROM vehicle_profile WHERE id = 1").fetchone()
        if not row:
            now = datetime.now().isoformat(timespec="seconds")
            conn.execute(
                """
                INSERT INTO vehicle_profile
                (id, model, platform, vin_chassis, plate, odometer_km, service_notes, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    DEFAULT_VEHICLE_PROFILE["model"],
                    DEFAULT_VEHICLE_PROFILE["platform"],
                    DEFAULT_VEHICLE_PROFILE["vin_chassis"],
                    DEFAULT_VEHICLE_PROFILE["plate"],
                    DEFAULT_VEHICLE_PROFILE["odometer_km"],
                    DEFAULT_VEHICLE_PROFILE["service_notes"],
                    now,
                ),
            )
    return resolved


def get_vehicle_profile(db_path: Optional[Path] = None) -> dict[str, Any]:
    """Return the persisted local vehicle profile (initializing defaults on first access)."""
    init_db(db_path)
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT model, platform, vin_chassis, plate, odometer_km, service_notes, updated_at "
            "FROM vehicle_profile WHERE id = 1"
        ).fetchone()
    if not row:
        return dict(DEFAULT_VEHICLE_PROFILE)
    return {
        "model": row["model"],
        "platform": row["platform"],
        "vin_chassis": row["vin_chassis"] or "",
        "plate": row["plate"] or "",
        "odometer_km": row["odometer_km"],
        "service_notes": row["service_notes"] or "",
        "updated_at": row["updated_at"],
    }


def _normalize_odometer(val: Any) -> Optional[int]:
    if val is None or val == "":
        return None
    km = int(val)
    if km < 0:
        raise ValueError("El kilometraje no puede ser negativo")
    return km


def update_vehicle_profile(updates: dict[str, Any], db_path: Optional[Path] = None) -> dict[str, Any]:
    """Update editable fields of the local vehicle profile and return the stored profile."""
    current = get_vehicle_profile(db_path)

    vin_chassis = (
        str(updates["vin_chassis"]).strip().replace(" ", "").upper()
        if "vin_chassis" in updates and updates["vin_chassis"] is not None
        else current["vin_chassis"]
    )
    plate = (
        str(updates["plate"]).strip().upper()
        if "plate" in updates and updates["plate"] is not None
        else current["plate"]
    )
    odometer_km = (
        _normalize_odometer(updates["odometer_km"])
        if "odometer_km" in updates
        else current["odometer_km"]
    )
    service_notes = (
        str(updates["service_notes"]).strip()
        if "service_notes" in updates and updates["service_notes"] is not None
        else current["service_notes"]
    )
    now = datetime.now().isoformat(timespec="seconds")

    with closing(_connect(db_path)) as conn, conn:
        conn.execute(
            """
            UPDATE vehicle_profile
            SET vin_chassis = ?, plate = ?, odometer_km = ?, service_notes = ?, updated_at = ?
            WHERE id = 1
            """,
            (vin_chassis, plate, odometer_km, service_notes, now),
        )
    return get_vehicle_profile(db_path)


def save_scan_session(
    kind: str, payload: Any, summary: str = "", db_path: Optional[Path] = None
) -> int:
    """Persist a diagnostic/module/SRS scan JSON snapshot and return its row id."""
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    serialized = json.dumps(payload, ensure_ascii=False)
    with closing(_connect(db_path)) as conn, conn:
        cur = conn.execute(
            "INSERT INTO scan_sessions (created_at, kind, summary, payload_json) VALUES (?, ?, ?, ?)",
            (now, kind, summary, serialized),
        )
        return int(cur.lastrowid)


def list_scan_sessions(
    limit: int = 20, kind: Optional[str] = None, db_path: Optional[Path] = None
) -> list[dict[str, Any]]:
    """List scan session metadata (without raw payload JSON) ordered newest-first."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 200))
    with closing(_connect(db_path)) as conn:
        if kind:
            rows = conn.execute(
                "SELECT id, created_at, kind, summary FROM scan_sessions "
                "WHERE kind = ? ORDER BY id DESC LIMIT ?",
                (kind, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, created_at, kind, summary FROM scan_sessions "
                "ORDER BY id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
    return [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "kind": r["kind"],
            "summary": r["summary"],
        }
        for r in rows
    ]


def get_scan_session(scan_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    """Fetch a single scan session by id, decoding its stored JSON payload."""
    init_db(db_path)
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, created_at, kind, summary, payload_json FROM scan_sessions WHERE id = ?",
            (scan_id,),
        ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"])
    except Exception:
        payload = None
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "kind": row["kind"],
        "summary": row["summary"],
        "payload": payload,
    }


def get_latest_modules_snapshot(db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    """Return the latest 'auto' or 'modules' scan session (used by CAN topology when idle)."""
    init_db(db_path)
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, created_at, kind, summary, payload_json FROM scan_sessions "
            "WHERE kind IN ('auto', 'modules') ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"])
    except Exception:
        payload = None
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "kind": row["kind"],
        "summary": row["summary"],
        "payload": payload,
    }


def update_scan_session_summary(
    scan_id: int, summary: str, db_path: Optional[Path] = None
) -> Optional[dict[str, Any]]:
    """Update the human label/summary of a saved scan session."""
    init_db(db_path)
    clean_summary = str(summary or "").strip()
    with closing(_connect(db_path)) as conn, conn:
        cur = conn.execute(
            "UPDATE scan_sessions SET summary = ? WHERE id = ?",
            (clean_summary, scan_id),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT id, created_at, kind, summary FROM scan_sessions WHERE id = ?",
            (scan_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "kind": row["kind"],
        "summary": row["summary"],
    }


def delete_scan_session(scan_id: int, db_path: Optional[Path] = None) -> bool:
    """Delete a saved scan session by id; returns True if deleted."""
    init_db(db_path)
    with closing(_connect(db_path)) as conn, conn:
        cur = conn.execute("DELETE FROM scan_sessions WHERE id = ?", (scan_id,))
        return cur.rowcount > 0
