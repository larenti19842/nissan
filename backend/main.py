"""
FastAPI backend for Nissan Kicks 2022 MT (Argentina) PRO ELM327 WiFi Scanner.
Provides REST API + WebSocket live telemetry + Automated Diagnostics + UDS Multi-Module Scan.
"""

import asyncio
import re
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .diagnostics import run_automated_diagnostics
from .elm327 import ELM327Client, ELM327Error
from .nissan_uds import (
    NISSAN_MODULES,
    clear_module_dtcs_uds,
    discover_can_modules_safe,
    inspect_srs_deep,
    monitor_srs_live_once,
    probe_and_read_module,
)
from .obd_protocol import OBD_PIDS, decode_pid_response, parse_obd_dtcs, parse_vin_response
from .simulator import NissanKicksSimulator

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


state = AppState()


class ConnectRequest(BaseModel):
    mode: Literal["wifi", "simulator"] = "wifi"
    host: str = "192.168.0.10"
    port: int = 35000


class RawCommandRequest(BaseModel):
    command: str


@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/status")
async def get_status():
    return {
        "mode": state.mode,
        "connected": state.mode != "disconnected",
        "host": state.elm.host,
        "port": state.elm.port,
        "adapter_version": "ELM327 v1.5 (SIMULADOR)" if state.mode == "simulator" else state.elm.adapter_version,
        "protocol": "ISO 15765-4 (CAN 11/500)" if state.mode == "simulator" else state.elm.protocol_name,
        "vin": state.vin,
        "vehicle": "Nissan Kicks 2022 MT (HR16DE 1.6L - Argentina)",
    }


@app.post("/api/connect")
async def connect(req: ConnectRequest):
    async with state.busy_exclusive:
        await state.elm.disconnect()
        state.vin = ""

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
                state.vin = parse_vin_response(vin_raw)
            except Exception:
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
        return {"connected": False, "mode": "disconnected"}


async def poll_live_once() -> dict:
    if state.mode == "simulator":
        data = state.sim.get_live_data()
        state.last_live = data
        return data

    if state.mode != "wifi" or not state.elm.connected:
        raise ELM327Error("No hay conexión activa con el scanner")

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
                state.vin = parse_vin_response(raw_vin)
            return {
                "vin": state.vin,
                "stored": [] if state.elm.is_error_response(raw_03) else parse_obd_dtcs(raw_03, "43"),
                "pending": [] if state.elm.is_error_response(raw_07) else parse_obd_dtcs(raw_07, "47"),
                "permanent": [] if state.elm.is_error_response(raw_0a) else parse_obd_dtcs(raw_0a, "4A"),
            }
        except ELM327Error as e:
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
            raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/nissan/modules")
async def scan_nissan_modules():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return {"modules": state.sim.scan_all_modules()}

    async with state.busy_exclusive:
        results = []
        try:
            for mod in NISSAN_MODULES:
                res = await probe_and_read_module(state.elm, mod)
                results.append(res)
            return {"modules": results}
        except ELM327Error as e:
            raise HTTPException(status_code=502, detail=str(e))
        finally:
            try:
                await state.elm.reset_can_target()
            except Exception:
                pass


@app.post("/api/nissan/modules/{module_id}/clear")
async def clear_nissan_module(module_id: str, tx: Optional[str] = None, rx: Optional[str] = None):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    module_id = module_id.upper()
    if state.mode == "simulator":
        return state.sim.clear_module(module_id)

    async with state.busy_exclusive:
        try:
            return await clear_module_dtcs_uds(state.elm, module_id, tx_override=tx, rx_override=rx)
        except ELM327Error as e:
            raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/nissan/srs/monitor")
async def srs_live_monitor(tx: Optional[str] = None, rx: Optional[str] = None):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return state.sim.get_srs_monitor()

    async with state.busy_exclusive:
        try:
            return await monitor_srs_live_once(state.elm, tx=tx, rx=rx)
        except ELM327Error as e:
            raise HTTPException(status_code=502, detail=str(e))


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
            raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/nissan/srs/sim-toggle")
async def srs_sim_toggle():
    if state.mode != "simulator":
        raise HTTPException(status_code=400, detail="Solo disponible en Modo Simulador")
    return state.sim.toggle_srs_fault_state()


@app.post("/api/nissan/srs/deep-inspect")
async def srs_deep_inspect(tx: Optional[str] = None, rx: Optional[str] = None):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    if state.mode == "simulator":
        return state.sim.inspect_srs_deep()

    async with state.busy_exclusive:
        try:
            return await inspect_srs_deep(state.elm, tx=tx, rx=rx)
        except ELM327Error as e:
            raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/diagnostics/auto")
async def automated_diagnostics():
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")

    if state.mode == "simulator":
        live = state.sim.get_live_data()
        obd = state.sim.get_obd_dtcs()
        mods = state.sim.scan_all_modules()
        report = run_automated_diagnostics(live, obd, mods)
        return {"live": live, "obd": obd, "modules": mods, "report": report}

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
            return {"live": live, "obd": obd, "modules": mods, "report": report}
        except ELM327Error as e:
            raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/raw")
async def send_raw(req: RawCommandRequest):
    if state.mode == "disconnected":
        raise HTTPException(status_code=400, detail="Scanner no conectado")
    cmd = req.command.strip()
    if not cmd:
        raise HTTPException(status_code=400, detail="Comando vacío")
    if state.mode == "simulator":
        return {"command": cmd.upper(), "response": state.sim.send_raw(cmd)}

    async with state.busy_exclusive:
        try:
            resp = await state.elm.send_command(cmd, timeout=3.5)
            return {"command": cmd.upper(), "response": resp}
        except ELM327Error as e:
            raise HTTPException(status_code=502, detail=str(e))


@app.websocket("/ws/telemetry")
async def telemetry_ws(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            if state.mode == "disconnected":
                await websocket.send_json({"connected": False, "mode": "disconnected"})
                await asyncio.sleep(1.0)
                continue

            if state.busy_exclusive.locked():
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
