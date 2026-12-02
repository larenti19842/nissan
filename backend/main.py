"""
FastAPI backend for Nissan Kicks 2022 MT (Argentina) PRO ELM327 WiFi Scanner.
Provides REST API + WebSocket live telemetry + Automated Diagnostics + UDS Multi-Module Scan.
"""

import asyncio
import re
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .ai import (
    ask_copilot,
    list_ollama_models,
    load_ai_config,
    sanitize_ai_config_for_ui,
    save_ai_config,
)
from .diagnostics import run_automated_diagnostics
from .diff_tool import capture_to_csv, diff_hex_records
from .elm327 import ELM327Client, ELM327Error
from .report_builder import build_forensic_html_report, build_forensic_txt_report
from .nissan_uds import (
    NISSAN_MODULES,
    clear_module_dtcs_uds,
    discover_can_modules_safe,
    inspect_srs_deep,
    load_can_profile,
    monitor_srs_live_once,
    probe_and_read_module,
    save_can_profile,
)
from .obd_protocol import OBD_PIDS, decode_pid_response, parse_obd_dtcs, parse_obd_readiness_0101, parse_vin_response
from .simulator import NissanKicksSimulator
from .srs_guard import (
    is_srs_target,
    log_srs_audit,
    normalize_can_id,
    normalize_command,
    validate_srs_uds_command,
)
from .storage import (
    delete_scan_session,
    get_latest_modules_snapshot,
    get_scan_session,
    get_vehicle_profile,
    list_scan_sessions,
    save_scan_session,
    update_scan_session_summary,
    update_vehicle_profile,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Nissan Kicks 2022 PRO Scanner (ELM327 WiFi)")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class AppState:
    def __init__(self):
        self.mode: Literal["disconnected", "wifi", "simulator"] = "disconnected"
        self.elm = ELM327Client()
        self.sim = NissanKicksSimulator()
        self.vin: str = ""
        self.busy_exclusive = asyncio.Lock()
        self.last_live: dict = {}
        self._slow_counter: int = 0
        self.raw_target: Optional[tuple[str, Optional[str]]] = None
        self.last_srs_capture: Optional[dict] = None
        self.telemetry_paused: bool = False
        self.raw_vin_resp: str = ""
        self.db_path: Optional[Path] = None
        self.ai_config_path: Optional[Path] = None
        self.last_modules_scan: list[dict] = []


state = AppState()


class ConnectRequest(BaseModel):
    mode: Literal["wifi", "simulator"] = "wifi"
    host: str = "192.168.0.10"
    port: int = 35000


class RawCommandRequest(BaseModel):
    command: str
    advanced_unlock: bool = False


class VehicleProfileUpdate(BaseModel):
    vin_chassis: Optional[str] = None
    plate: Optional[str] = None
    odometer_km: Optional[int] = None
    service_notes: Optional[str] = None


class ScanSummaryUpdate(BaseModel):
    summary: str


@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/status")
async def get_status():
    prof = get_vehicle_profile(state.db_path)
    effective_vin = state.vin or prof.get("vin_chassis") or ""
    vin_source = "ecm" if state.vin else ("manual" if prof.get("vin_chassis") else "")
    return {
        "mode": state.mode,
        "connected": state.mode != "disconnected",
        "host": state.elm.host,
        "port": state.elm.port,
        "adapter_version": "ELM327 v1.5 (SIMULADOR)" if state.mode == "simulator" else state.elm.adapter_version,
        "protocol": "ISO 15765-4 (CAN 11/500)" if state.mode == "simulator" else state.elm.protocol_name,
        "vin": effective_vin,
        "vin_source": vin_source,
        "vehicle": f"{prof['model']} ({prof['platform']})",
        "vehicle_profile": prof,
    }


@app.get("/api/vehicle/profile")
async def api_get_vehicle_profile():
    return get_vehicle_profile(state.db_path)


@app.put("/api/vehicle/profile")
async def api_update_vehicle_profile(req: VehicleProfileUpdate):
    try:
        updates = req.model_dump(exclude_unset=True)
        return update_vehicle_profile(updates, db_path=state.db_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/history/scans")
async def api_list_scan_history(limit: int = 20, kind: Optional[str] = None):
    return {"scans": list_scan_sessions(limit=limit, kind=kind, db_path=state.db_path)}


@app.get("/api/history/scans/{scan_id}")
async def api_get_scan_history_item(scan_id: int):
    item = get_scan_session(scan_id, db_path=state.db_path)
    if not item:
        raise HTTPException(status_code=404, detail="Sesión de escaneo no encontrada")
    return item


@app.patch("/api/history/scans/{scan_id}")
async def api_update_scan_history_summary(scan_id: int, req: ScanSummaryUpdate):
    updated = update_scan_session_summary(scan_id, req.summary, db_path=state.db_path)
    if not updated:
        raise HTTPException(status_code=404, detail="Sesión de escaneo no encontrada")
    return updated


@app.delete("/api/history/scans/{scan_id}")
async def api_delete_scan_history_item(scan_id: int):
    deleted = delete_scan_session(scan_id, db_path=state.db_path)
    if not deleted:
        raise HTTPException(status_code=404, detail="Sesión de escaneo no encontrada")
    return {"deleted": True, "id": scan_id}


@app.post("/api/connect")
async def connect(req: ConnectRequest):
    async with state.busy_exclusive:
        await state.elm.disconnect()
        state.vin = ""
        state.raw_vin_resp = ""

        if req.mode == "simulator":
            state.mode = "simulator"
            state.sim = NissanKicksSimulator()
            state.vin = "3N1CP5AD8NL000000"
            return {
                "connected": True,
                "mode": "simulator",
                "adapter_version": "ELM327 v1.5 (SIMULADOR)",
                "protocol": "ISO 15765-4 (CAN 11/500)",
                "vin": state.vin,
                "init_log": [{"cmd": "SIM", "resp": "Modo Simulador Nissan Kicks 2022 MT activo"}],
            }

        try:
            info = await state.elm.connect(host=req.host.strip(), port=req.port)
            state.mode = "wifi"
            # Try reading VIN
            try:
                vin_raw = await state.elm.send_command("0902", timeout=2.5)
                state.raw_vin_resp = vin_raw
                state.vin = parse_vin_response(vin_raw)
            except Exception as exc:
                state.raw_vin_resp = f"ERROR: {exc}"
                state.vin = ""
            info["mode"] = "wifi"
            info["vin"] = state.vin
            return info
        except ELM327Error as e:
            state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/disconnect")
async def disconnect():
    async with state.busy_exclusive:
        await state.elm.disconnect()
        state.mode = "disconnected"
        state.vin = ""
        state.raw_vin_resp = ""
        state.raw_target = None
        return {"connected": False, "mode": "disconnected"}


async def poll_live_once() -> dict:
    if state.mode == "simulator":
        data = state.sim.get_live_data()
        state.last_live = data
        return data

    if state.mode != "wifi" or not state.elm.connected:
        raise ELM327Error("No hay conexión activa con el scanner")

    # Force 7DF broadcast header before OBD-II polling so no stale CAN target ever leaks to SRS
    await state.elm.reset_can_target()

    # Fast PIDs polled every cycle, slow PIDs polled every 5 cycles to keep ELM327 WiFi responsive
    fast_pids = ["0C", "0D", "05", "11", "04", "06", "07", "0B", "0E"]
    slow_pids = ["0F", "10", "42", "2F", "33", "46", "1F"]

    state._slow_counter += 1
    pids_to_query = list(fast_pids)
    if state._slow_counter % 5 == 1:
        pids_to_query.extend(slow_pids)

    result = dict(state.last_live)
    for pid in pids_to_query:
        raw = await state.elm.send_command(f"01{pid}", timeout=1.2)
        if not state.elm.is_error_response(raw):
            val = decode_pid_response(pid, raw)
            if val is not None:
                key = OBD_PIDS[pid]["key"]
                result[key] = val

    if state._slow_counter % 5 == 1:
        raw_v = await state.elm.send_command("ATRV", timeout=1.0)
        m = re.search(r"(\d+\.\d+)", raw_v)
        if m:
            result["adapter_voltage"] = float(m.group(1))

    state.last_live = result
    return result


@app.get("/api/telemetry")
async def get_telemetry():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    async with state.busy_exclusive:
        try:
            return await poll_live_once()
        except ELM327Error as e:
            state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/obd/dtcs")
async def get_obd_dtcs():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return state.sim.get_obd_dtcs()

    async with state.busy_exclusive:
        try:
            await state.elm.reset_can_target()
            raw_03 = await state.elm.send_command("03", timeout=3.0)
            raw_07 = await state.elm.send_command("07", timeout=3.0)
            raw_0a = await state.elm.send_command("0A", timeout=3.0)
            if not state.vin:
                raw_vin = await state.elm.send_command("0902", timeout=2.5)
                state.raw_vin_resp = raw_vin
                state.vin = parse_vin_response(raw_vin)
            return {
                "vin": state.vin,
                "stored": [] if state.elm.is_error_response(raw_03) else parse_obd_dtcs(raw_03, "43"),
                "pending": [] if state.elm.is_error_response(raw_07) else parse_obd_dtcs(raw_07, "47"),
                "permanent": [] if state.elm.is_error_response(raw_0a) else parse_obd_dtcs(raw_0a, "4A"),
            }
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/obd/readiness")
async def get_obd_readiness():
    """Query OBD-II Mode 01 PID 01 (emission monitors readiness for VTV/RTO inspection)."""
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return state.sim.get_obd_readiness()

    async with state.busy_exclusive:
        try:
            await state.elm.reset_can_target()
            raw = await state.elm.send_command("0101", timeout=2.5)
            if state.elm.is_error_response(raw):
                return {"ok": False, "mil_on": False, "dtc_count": 0, "monitors": [], "incomplete_count": 0, "vtv_ready": False, "raw": raw}
            return parse_obd_readiness_0101(raw)
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/obd/clear")
async def clear_obd_mil():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return state.sim.clear_obd_mil()

    async with state.busy_exclusive:
        try:
            await state.elm.reset_can_target()
            raw = await state.elm.send_command("04", timeout=3.5)
            ok = "44" in raw.replace(" ", "").upper()
            return {
                "success": ok,
                "raw": raw,
                "message": "Check Engine (Modo 04) borrado correctamente." if ok else f"Respuesta inesperada al borrar Modo 04: {raw}",
            }
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/nissan/modules")
async def scan_nissan_modules():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        mods = state.sim.scan_all_modules()
        state.last_modules_scan = mods
        save_scan_session("modules", {"modules": mods}, summary=_summarize_modules_scan(mods), db_path=state.db_path)
        return {"modules": mods}

    async with state.busy_exclusive:
        results = []
        try:
            for mod in NISSAN_MODULES:
                res = await probe_and_read_module(state.elm, mod)
                results.append(res)
            state.last_modules_scan = results
            save_scan_session("modules", {"modules": results}, summary=_summarize_modules_scan(results), db_path=state.db_path)
            return {"modules": results}
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))
        finally:
            try:
                await state.elm.reset_can_target()
            except Exception:
                pass


@app.post("/api/nissan/modules/{module_id}/clear")
async def clear_nissan_module(
    module_id: str,
    tx: Optional[str] = None,
    rx: Optional[str] = None,
    confirm_srs_clear: bool = False,
):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    module_id = module_id.upper()
    is_srs = module_id == "SRS" or is_srs_target(tx, rx)
    if is_srs:
        if not confirm_srs_clear:
            log_srs_audit(
                "api",
                tx or "752",
                rx or "772",
                "14FFFFFF",
                "BLOCKED",
                "Clear SRS rechazado: falta confirm_srs_clear=True",
            )
            raise HTTPException(
                status_code=400,
                detail="Bloqueado por seguridad: el borrado de SRS requiere confirm_srs_clear=true explícito.",
            )

    if state.mode == "simulator":
        if module_id == "SRS":
            log_srs_audit("api-sim", tx or "752", rx or "772", "14FFFFFF", "ALLOWED", "Borrado SRS en simulador confirmado")
        return state.sim.clear_module(module_id)

    if is_srs:
        state.telemetry_paused = True
    async with state.busy_exclusive:
        try:
            return await clear_module_dtcs_uds(
                state.elm, module_id, tx_override=tx, rx_override=rx, confirm_srs_clear=confirm_srs_clear
            )
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))
        finally:
            if is_srs:
                state.telemetry_paused = False


@app.get("/api/nissan/srs/monitor")
async def srs_live_monitor(tx: Optional[str] = None, rx: Optional[str] = None):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return state.sim.get_srs_monitor()

    state.telemetry_paused = True
    async with state.busy_exclusive:
        try:
            return await monitor_srs_live_once(state.elm, tx=tx, rx=rx)
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))
        finally:
            state.telemetry_paused = False


class CanProfileUpdate(BaseModel):
    srs_tx: str
    srs_rx: str


@app.get("/api/nissan/can/profile")
async def get_can_profile():
    return load_can_profile()


@app.post("/api/nissan/can/profile")
async def update_can_profile(req: CanProfileUpdate):
    prof = load_can_profile()
    prof["srs_tx"] = normalize_can_id(req.srs_tx)
    prof["srs_rx"] = normalize_can_id(req.srs_rx)
    return save_can_profile(prof)


@app.post("/api/nissan/can/discover")
async def can_discover():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return state.sim.discover_can_modules()

    async with state.busy_exclusive:
        try:
            return await discover_can_modules_safe(state.elm)
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/nissan/srs/sim-toggle")
async def srs_sim_toggle():
    if state.mode != "simulator":
        raise HTTPException(status_code=400, detail="Solo disponible en Modo Simulador")
    return state.sim.toggle_srs_fault_state()


@app.post("/api/nissan/srs/sim-scenario")
async def srs_sim_scenario(scenario: Optional[str] = None):
    if state.mode != "simulator":
        raise HTTPException(status_code=400, detail="Solo disponible en Modo Simulador")
    state.sim.srs_clear_scenario = scenario
    return {"scenario": state.sim.srs_clear_scenario}


class DiffRequest(BaseModel):
    hex_a: str
    hex_b: str


class TelemetryPauseRequest(BaseModel):
    paused: bool


class ReportRequest(BaseModel):
    wiggle_summary: Optional[dict] = None


class AiConfigUpdate(BaseModel):
    provider: Optional[str] = None
    base_url: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = None
    clear_api_key: bool = False


class AiAnalyzeRequest(BaseModel):
    question: str
    include_last_srs: bool = True
    include_last_modules: bool = True
    include_telemetry: bool = True
    image_data_url: Optional[str] = None


def _classify_module_topology_status(mod_res: Optional[dict]) -> tuple[str, int, int]:
    """Return (status: ok|historic|active|offline, dtc_count, active_count)."""
    if not mod_res or not mod_res.get("reachable"):
        return "offline", 0, 0
    dtcs = mod_res.get("dtcs") or []
    if not dtcs:
        return "ok", 0, 0
    active_count = sum(1 for d in dtcs if d.get("test_failed", True))
    if active_count > 0:
        return "active", len(dtcs), active_count
    return "historic", len(dtcs), 0


@app.get("/api/nissan/topology")
async def get_can_topology():
    """Return CAN bus topology state for the 8 Nissan Kicks 1.6 Advance MT modules."""
    modules_data = list(state.last_modules_scan or [])
    snapshot_meta = None
    if not modules_data:
        snap = get_latest_modules_snapshot(state.db_path)
        if snap and isinstance(snap.get("payload"), dict):
            modules_data = snap["payload"].get("modules") or []
            snapshot_meta = {"id": snap["id"], "created_at": snap["created_at"], "kind": snap["kind"]}

    by_id = {m.get("id"): m for m in modules_data if m.get("id")}
    nodes = []
    for mod in NISSAN_MODULES:
        mid = mod["id"]
        res = by_id.get(mid)
        status, dtc_count, active_count = _classify_module_topology_status(res)
        subtitle = "Bosch 988205R10A / 0285015638" if mid == "SRS" else mod["notes"]
        nodes.append({
            "id": mid,
            "name": mod["name"],
            "tx": (res or {}).get("tx") or mod["tx"],
            "rx": (res or {}).get("rx") or mod["rx"],
            "status": status,
            "reachable": bool(res and res.get("reachable")),
            "dtc_count": dtc_count,
            "active_dtc_count": active_count,
            "dtcs": (res or {}).get("dtcs") or [],
            "warning": (res or {}).get("warning") or "",
            "notes": subtitle,
        })

    return {
        "vehicle": "Nissan Kicks 1.6 Advance MT 2022 (P15 · Brasil · HR16DE)",
        "bus": "CAN 11-bit 500 kbps (ISO 15765-4 / ISO 14229-1)",
        "source": "live_memory" if state.last_modules_scan else ("sqlite_history" if snapshot_meta else "none"),
        "snapshot": snapshot_meta,
        "nodes": nodes,
    }


@app.get("/api/ai/config")
async def api_get_ai_config():
    cfg = load_ai_config(state.ai_config_path)
    return sanitize_ai_config_for_ui(cfg)


@app.put("/api/ai/config")
async def api_update_ai_config(req: AiConfigUpdate):
    try:
        updated = save_ai_config(req.model_dump(exclude_unset=True), config_path=state.ai_config_path)
        return sanitize_ai_config_for_ui(updated)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/ai/ollama/models")
async def api_list_ollama_models(base_url: Optional[str] = None):
    cfg = load_ai_config(state.ai_config_path)
    target_url = base_url or cfg.get("base_url") or "http://localhost:11434"
    try:
        models = await list_ollama_models(base_url=target_url)
        return {"models": models}
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/ai/analyze")
async def api_ai_analyze(req: AiAnalyzeRequest):
    """Strictly Read-Only AI Copilot analysis using only captured data/profile (never touches ELM327)."""
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="La consulta no puede estar vacía.")

    prof = get_vehicle_profile(state.db_path)
    context: dict = {"vehicle_profile": prof}

    if req.include_last_srs:
        srs_cap = state.last_srs_capture
        if not srs_cap:
            hist = list_scan_sessions(limit=1, kind="srs_deep", db_path=state.db_path)
            if hist:
                item = get_scan_session(hist[0]["id"], db_path=state.db_path)
                srs_cap = item.get("payload") if item else None
        if srs_cap:
            context["last_srs_capture"] = srs_cap

    if req.include_last_modules:
        mods = state.last_modules_scan
        if not mods:
            snap = get_latest_modules_snapshot(state.db_path)
            if snap and isinstance(snap.get("payload"), dict):
                mods = snap["payload"].get("modules") or []
        if mods:
            context["last_modules_scan"] = mods

    if req.include_telemetry and state.last_live:
        context["last_telemetry"] = state.last_live

    return await ask_copilot(
        question=req.question,
        context=context,
        image_data_url=req.image_data_url,
        config_path=state.ai_config_path,
    )


@app.post("/api/telemetry/pause")
async def set_telemetry_pause(req: TelemetryPauseRequest):
    state.telemetry_paused = req.paused
    return {"telemetry_paused": state.telemetry_paused}


@app.post("/api/nissan/srs/report")
async def generate_srs_report(req: ReportRequest):
    if not state.last_srs_capture:
        raise HTTPException(status_code=404, detail="No hay captura SRS reciente. Ejecuta 'Inspección Profunda SRS' primero.")
    txt = build_forensic_txt_report(state.last_srs_capture, wiggle_summary=req.wiggle_summary)
    return PlainTextResponse(
        content=txt,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=constancia_forense_srs_kicks.txt"},
    )


@app.get("/api/report/full-html", response_class=HTMLResponse)
async def generate_full_html_report(autoprint: bool = False):
    """Serve a complete A4 printable HTML/PDF technical report from current/SQLite captures (works offline)."""
    prof = get_vehicle_profile(state.db_path)

    srs_cap = state.last_srs_capture
    if not srs_cap:
        hist = list_scan_sessions(limit=1, kind="srs_deep", db_path=state.db_path)
        if hist:
            item = get_scan_session(hist[0]["id"], db_path=state.db_path)
            srs_cap = item.get("payload") if item else None

    modules_scan = list(state.last_modules_scan or [])
    if not modules_scan:
        snap = get_latest_modules_snapshot(state.db_path)
        if snap and isinstance(snap.get("payload"), dict):
            modules_scan = snap["payload"].get("modules") or []

    html_doc = build_forensic_html_report(
        vehicle_profile=prof,
        srs_capture=srs_cap,
        modules_scan=modules_scan,
        live_telemetry=state.last_live,
        autoprint=autoprint,
    )
    return HTMLResponse(content=html_doc)


def _upsert_srs_in_modules_scan(res: dict):
    """Sync the SRS node inside state.last_modules_scan right after deep-inspect."""
    if not res or not res.get("reachable"):
        return
    srs_entry = {
        "id": "SRS",
        "name": "SRS / Airbag (ACU)",
        "tx": res.get("tx") or "752",
        "rx": res.get("rx") or "772",
        "reachable": True,
        "dtcs": res.get("dtcs") or [],
        "warning": res.get("warning") or "",
        "notes": "Bosch 988205R10A / 0285015638",
    }
    scans = list(state.last_modules_scan or [])
    idx = next((i for i, m in enumerate(scans) if m.get("id") == "SRS"), None)
    if idx is not None:
        scans[idx] = srs_entry
    else:
        scans.append(srs_entry)
    state.last_modules_scan = scans


@app.post("/api/nissan/srs/deep-inspect")
async def srs_deep_inspect(tx: Optional[str] = None, rx: Optional[str] = None):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")

    def _enrich_capture(res: dict, live: dict, ecm_vin: str, raw_ecm_vin: str = "") -> dict:
        rpm = live.get("rpm")
        volt = live.get("ecu_voltage") or live.get("adapter_voltage")
        if rpm is None:
            ign = "Sin telemetría ECM (verificar Contacto ON / KOEO)"
        elif rpm > 300:
            ign = "Motor en marcha"
        else:
            ign = "KOEO (Contacto ON, Motor detenido)"
        res["battery_voltage"] = volt
        res["ignition_state"] = ign
        resolved_vin = ecm_vin or state.vin
        res["ecm_vin"] = resolved_vin
        res["vehicle_profile"] = get_vehicle_profile(state.db_path)
        raw_vin_val = raw_ecm_vin or state.raw_vin_resp or "NO_ATTEMPT"
        if not resolved_vin:
            # Check if ECM returned 0902 response with 17 null bytes (VIN not programmed)
            if "490201" in raw_vin_val.replace(" ", "").upper():
                hex_after = raw_vin_val.replace(" ", "").upper()
                idx = hex_after.find("490201")
                vin_hex = hex_after[idx + 6:]
                if all(c == "0" for c in vin_hex[:34]):  # 17 bytes = 34 hex chars of 0x00
                    res["ecm_vin"] = "No grabado en ECM (0902=0x00)"
                    res["raw_ecm_vin"] = raw_vin_val
                else:
                    res["raw_ecm_vin"] = raw_vin_val
            else:
                res["raw_ecm_vin"] = raw_vin_val
        return res

    if state.mode == "simulator":
        live = state.sim.get_live_data()
        res = _enrich_capture(state.sim.inspect_srs_deep(), live, state.vin)
        state.last_srs_capture = res
        _upsert_srs_in_modules_scan(res)
        save_scan_session("srs_deep", res, summary=_summarize_srs_capture(res), db_path=state.db_path)
        return res

    state.telemetry_paused = True
    async with state.busy_exclusive:
        try:
            live = dict(state.last_live)
            if not live:
                try:
                    live = await poll_live_once()
                except Exception:
                    live = {}
            raw_ecm_vin = state.raw_vin_resp
            if not state.vin:
                try:
                    await state.elm.reset_can_target()
                    vin_raw = await state.elm.send_command("0902", timeout=2.5)
                    raw_ecm_vin = vin_raw
                    state.raw_vin_resp = vin_raw
                    state.vin = parse_vin_response(vin_raw)
                except Exception as exc:
                    raw_ecm_vin = f"ERROR: {exc}"
                    state.raw_vin_resp = raw_ecm_vin
            res = await inspect_srs_deep(state.elm, tx=tx, rx=rx)
            res = _enrich_capture(res, live, state.vin, raw_ecm_vin)
            state.last_srs_capture = res
            _upsert_srs_in_modules_scan(res)
            save_scan_session("srs_deep", res, summary=_summarize_srs_capture(res), db_path=state.db_path)
            return res
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))
        finally:
            state.telemetry_paused = False


@app.get("/api/nissan/srs/export")
async def export_last_srs_capture(fmt: Literal["json", "csv"] = "json"):
    if not state.last_srs_capture:
        raise HTTPException(status_code=404, detail="No hay captura SRS reciente. Ejecuta 'Inspección Profunda SRS' primero.")
    if fmt == "csv":
        return PlainTextResponse(
            content=capture_to_csv(state.last_srs_capture),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=srs_capture.csv"},
        )
    return state.last_srs_capture


@app.post("/api/nissan/srs/diff")
async def diff_srs_captures(req: DiffRequest):
    return diff_hex_records(req.hex_a, req.hex_b)


def _summarize_modules_scan(modules: list[dict]) -> str:
    reachable = sum(1 for m in modules if m.get("reachable"))
    total_dtcs = sum(len(m.get("dtcs") or []) for m in modules)
    return f"{reachable}/{len(modules)} módulos respondieron · {total_dtcs} DTC(s)"


def _summarize_srs_capture(res: dict) -> str:
    if not res.get("reachable"):
        return "SRS sin respuesta"
    codes = [d.get("code") for d in (res.get("dtcs") or []) if d.get("code")]
    return f"SRS {res.get('tx')}/{res.get('rx')}: " + (", ".join(codes) if codes else "0 DTCs")


@app.post("/api/diagnostics/auto")
async def automated_diagnostics():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")

    if state.mode == "simulator":
        live = state.sim.get_live_data()
        obd = state.sim.get_obd_dtcs()
        mods = state.sim.scan_all_modules()
        report = run_automated_diagnostics(live, obd, mods)
        state.last_modules_scan = mods
        payload = {"live": live, "obd": obd, "modules": mods, "report": report}
        save_scan_session(
            "auto",
            payload,
            summary=f"Puntaje {report.get('health_score', '—')}/100 · {_summarize_modules_scan(mods)}",
            db_path=state.db_path,
        )
        return payload

    async with state.busy_exclusive:
        try:
            live = await poll_live_once()
            await state.elm.reset_can_target()
            raw_03 = await state.elm.send_command("03", timeout=3.0)
            raw_07 = await state.elm.send_command("07", timeout=3.0)
            obd = {
                "vin": state.vin,
                "stored": [] if state.elm.is_error_response(raw_03) else parse_obd_dtcs(raw_03, "43"),
                "pending": [] if state.elm.is_error_response(raw_07) else parse_obd_dtcs(raw_07, "47"),
                "permanent": [],
            }
            mods = []
            for mod in NISSAN_MODULES:
                mods.append(await probe_and_read_module(state.elm, mod))
            await state.elm.reset_can_target()
            report = run_automated_diagnostics(live, obd, mods)
            state.last_modules_scan = mods
            payload = {"live": live, "obd": obd, "modules": mods, "report": report}
            save_scan_session(
                "auto",
                payload,
                summary=f"Puntaje {report.get('health_score', '—')}/100 · {_summarize_modules_scan(mods)}",
                db_path=state.db_path,
            )
            return payload
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/raw")
async def send_raw(req: RawCommandRequest):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    cmd = req.command.strip()
    if not cmd:
        raise HTTPException(status_code=400, detail="Comando vacío")

    norm = normalize_command(cmd)
    cur_tx = state.raw_target[0] if state.raw_target else "7DF"
    cur_rx = state.raw_target[1] if state.raw_target else None

    # Track logical raw console CAN target without leaving hardware stuck on SRS
    if norm.startswith("ATSH"):
        new_tx = normalize_can_id(norm[4:])
        if new_tx == "7DF":
            state.raw_target = None
        else:
            state.raw_target = (new_tx, cur_rx)
        validate_srs_uds_command(norm, new_tx, cur_rx, advanced_unlock=req.advanced_unlock, source="console")
        if state.mode == "simulator":
            return {"command": norm, "response": f"OK (Target lógico consola: TX={new_tx})"}
        return {"command": norm, "response": f"OK (Target lógico consola fijado en TX={new_tx}; hardware se restaura a 7DF al finalizar cada envío)"}

    if norm.startswith("ATCRA"):
        new_rx = normalize_can_id(norm[5:])
        state.raw_target = (cur_tx, new_rx)
        return {"command": norm, "response": f"OK (Filtro lógico consola RX={new_rx})"}

    if norm in ("ATAR", "ATZ"):
        state.raw_target = None

    allowed, reason = validate_srs_uds_command(
        norm, cur_tx, cur_rx, advanced_unlock=req.advanced_unlock, source="console"
    )
    if not allowed:
        raise HTTPException(status_code=403, detail=f"Bloqueado por Guard SRS: {reason}")

    if state.mode == "simulator":
        return {"command": norm, "response": state.sim.send_raw(norm)}

    async with state.busy_exclusive:
        try:
            if state.raw_target:
                await state.elm.set_can_target(state.raw_target[0], state.raw_target[1])
            resp = await state.elm.send_command(norm, timeout=3.5)
            return {"command": norm, "response": resp}
        except ELM327Error as e:
            if not state.elm.connected:
                state.mode = "disconnected"
            raise HTTPException(status_code=502, detail=str(e))
        finally:
            try:
                await state.elm.reset_can_target()
            except Exception:
                pass


@app.websocket("/ws/telemetry")
async def telemetry_ws(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            if state.mode == "disconnected":
                await websocket.send_json({"connected": False, "mode": "disconnected"})
                await asyncio.sleep(1.0)
                continue

            if state.busy_exclusive.locked() or state.telemetry_paused:
                await asyncio.sleep(0.25)
                continue

            async with state.busy_exclusive:
                try:
                    data = await poll_live_once()
                    await websocket.send_json({"connected": True, "mode": state.mode, "data": data})
                except ELM327Error as e:
                    state.mode = "disconnected"
                    await websocket.send_json({"connected": False, "mode": "disconnected", "error": str(e)})

            await asyncio.sleep(0.45 if state.mode == "simulator" else 0.25)
    except WebSocketDisconnect:
        pass
