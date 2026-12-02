"""
Realistic Nissan Kicks 2022 MT (HR16DE 1.6L) Simulator for offline testing
and UI exploration without being connected to the car.
"""

import math
import random
import time


class NissanKicksSimulator:
    def __init__(self):
        self.start_time = time.time()
        self.engine_running = True
        self.srs_active_fault = True
        self.srs_clear_scenario: str | None = None  # None | "nrc_22" | "nrc_33" | "nrc_78_ok"
        self.sim_dtcs = {
            "ECM": [
                {
                    "code": "P0171",
                    "base_code": "P0171",
                    "status_hex": "0x04",
                    "status_text": "Pendiente",
                    "description": "Mezcla demasiado pobre (Banco 1) — revisar manguera de admisión o MAF",
                }
            ],
            "SRS": [
                {
                    "code": "B0010-13",
                    "base_code": "B0010",
                    "raw_dtc_bytes": "801013",
                    "ftb": "13",
                    "ftb_description": "Circuito abierto / Ficha desconectada o falso contacto (Circuit Open)",
                    "test_failed": True,
                    "confirmed": True,
                    "mil_on": True,
                    "status_hex": "0x89",
                    "status_text": "Activo (TestFailed), Confirmado, Luz Testigo ON",
                    "description": "Airbag frontal acompañante - Control de despliegue Etapa 1 (detrás de la guantera) — Circuito abierto / Ficha desconectada o falso contacto (Circuit Open)",
                }
            ],
            "HVAC": [],
            "ABS": [],
            "BCM": [],
            "EPS": [],
            "METER": [],
            "IPDM": [],
        }

    def toggle_srs_fault_state(self) -> dict:
        """Simulate fixing/wiggling the B0010-13 yellow connector so TestFailed flips between active and historical."""
        self.srs_active_fault = not self.srs_active_fault
        if self.sim_dtcs["SRS"]:
            d = self.sim_dtcs["SRS"][0]
            d["test_failed"] = self.srs_active_fault
            if self.srs_active_fault:
                d["status_hex"] = "0x89"
                d["status_text"] = "Activo (TestFailed), Confirmado, Luz Testigo ON"
            else:
                d["status_hex"] = "0x88"
                d["status_text"] = "Confirmado, Luz Testigo ON (Circuito OK ahora — listo para borrar)"
        return self.get_srs_monitor()

    def get_srs_monitor(self) -> dict:
        dtcs = list(self.sim_dtcs.get("SRS", []))
        any_active = any(d.get("test_failed", True) for d in dtcs)
        return {
            "reachable": True,
            "tx": "752",
            "rx": "772",
            "availability_mask": "0xFF",
            "dtcs": dtcs,
            "circuit_ok_now": not any_active,
            "can_clear_permanently": not any_active,
            "raw": "772 07 59 02 FF 80 10 13 " + ("89" if any_active else "88"),
        }

    def inspect_srs_deep(self) -> dict:
        from datetime import datetime
        dtcs = []
        for d in self.sim_dtcs.get("SRS", []):
            dtcs.append({
                **d,
                "snapshot_records": [{"record_num": "0x01", "num_dids": 2, "first_did_hint": "F190", "raw_hex": "01020C00"}],
                "snapshot_raw": "772 10 0E 59 04 80 10 13 89 01 02 0C 00",
                "extended_records": [{"record": "0x01", "hex": "07", "bytes_dec": [7], "first_byte_dec": 7}],
                "extended_raw": "772 07 59 06 80 10 13 89 01 07",
            })
        return {
            "reachable": True,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "tx": "752",
            "rx": "772",
            "session_used": "10 03",
            "availability_mask": "0xFF",
            "ecu_info": [
                {"did": "F190", "label": "VIN guardado en Central", "value": "3N1CP5AD8NL000000", "hex": "334E31..."},
                {"did": "F187", "label": "Número de Pieza (Part Number)", "value": "98820-5R10A", "hex": "393838..."},
                {"did": "F18A", "label": "Proveedor / Fabricante ECU", "value": "BOSCH (SIM)", "hex": "424F534348"},
                {"did": "F197", "label": "Nombre de Sistema ECU", "value": "SRS_ACU_P15 (SIM)", "hex": "535253"},
                {"did": "F194", "label": "Número de Software", "value": "SW_P15_22_V04", "hex": "5357..."},
            ],
            "dtc_count_info": {
                "availability_mask_hex": "0xFF",
                "supported_status_bits": ["TestFailed (Falla activa ahora)", "ConfirmedDTC", "WarningIndicatorRequested (Testigo ON)"],
                "dtc_format_hex": "0x01",
                "dtc_count": len(dtcs),
            },
            "supported_info": {
                "availability_mask_hex": "0xFF",
                "supported_status_bits": ["TestFailed (Falla activa ahora)", "ConfirmedDTC", "WarningIndicatorRequested (Testigo ON)"],
                "supported_dtc_count": 24,
                "b0010_entries": [{"code": "B0010-13", "base_code": "B0010", "status_hex": "0x89"}],
                "b0011_entries": [],
            },
            "snapshot_index": [{"code": "B0010-13", "dtc_hex": "801013", "record_num": "0x01"}],
            "dtcs": dtcs,
            "raw_dtc": "772 07 59 02 FF 80 10 13 89",
            "raw_19_01": f"772 06 59 01 FF 01 00 {len(dtcs):02X}",
            "raw_19_0a": "772 10 0C 59 0A FF 80 10 13 89 ...",
            "raw_19_03": "772 06 59 03 80 10 13 01",
        }

    def discover_can_modules(self) -> dict:
        return {
            "scanned_pairs": 41,
            "found": [
                {"tx": "740", "rx": "760", "ident": {"F190": "3N1CP5AD8NL000000"}, "likely_role": "ABS / VDC (probable)"},
                {"tx": "744", "rx": "764", "ident": {"F197": "HVAC_P15"}, "likely_role": "HVAC o SRS (verificar DIDs/DTCs)"},
                {"tx": "752", "rx": "772", "ident": {"F190": "3N1CP5AD8NL000000", "F187": "98820-5R10A", "F18A": "BOSCH (SIM)"}, "likely_role": "SRS / Airbag (Confirmado por DID)"},
                {"tx": "7E0", "rx": "7E8", "ident": {"F190": "3N1CP5AD8NL000000"}, "likely_role": "ECM (Motor)"},
            ],
        }

    def get_live_data(self) -> dict:
        t = time.time() - self.start_time
        rpm = 720 + int(25 * math.sin(t * 1.7) + random.randint(-12, 12)) if self.engine_running else 0
        coolant = min(90, 68 + int(t * 0.4))
        stft = round(2.3 * math.sin(t * 0.6) + random.uniform(-0.8, 0.8), 1)
        ltft = 4.7
        voltage = 14.18 + round(random.uniform(-0.06, 0.06), 2) if self.engine_running else 12.45

        return {
            "rpm": rpm,
            "speed": 0,
            "coolant_temp": coolant,
            "iat_temp": 29,
            "engine_load": round(21.5 + 1.5 * math.sin(t), 1),
            "throttle_pos": round(12.2 + 0.3 * math.sin(t * 0.8), 1),
            "maf_gs": round(2.45 + 0.15 * math.sin(t * 1.1), 2),
            "map_kpa": 34,
            "timing_advance": round(11.5 + 1.0 * math.cos(t), 1),
            "stft_b1": stft,
            "ltft_b1": ltft,
            "ecu_voltage": voltage,
            "adapter_voltage": round(voltage + 0.05, 2),
            "fuel_level": 64.0,
            "baro_kpa": 101,
            "ambient_temp": 24,
            "runtime_sec": int(t),
        }

    def get_obd_dtcs(self) -> dict:
        stored = [d for d in self.sim_dtcs["ECM"] if "Confirmado" in d["status_text"] or "Activo" in d["status_text"]]
        pending = [d for d in self.sim_dtcs["ECM"] if "Pendiente" in d["status_text"]]
        return {
            "vin": "3N1CP5AD8NL000000",
            "stored": stored,
            "pending": pending,
            "permanent": [],
        }

    def get_obd_readiness(self) -> dict:
        from .obd_protocol import parse_obd_readiness_0101

        has_stored = any("Confirmado" in d["status_text"] or "Activo" in d["status_text"] for d in self.sim_dtcs["ECM"])
        if has_stored:
            return parse_obd_readiness_0101("7E80641018107E504")
        return parse_obd_readiness_0101("7E80641010007E500")

    def scan_all_modules(self) -> list[dict]:
        from .nissan_uds import NISSAN_MODULES

        results = []
        for mod in NISSAN_MODULES:
            mid = mod["id"]
            results.append({
                "id": mid,
                "name": mod["name"],
                "reachable": True,
                "tx": mod["tx"],
                "rx": mod["rx"],
                "dtcs": list(self.sim_dtcs.get(mid, [])),
                "raw": f"{mod['rx']} 59 02 FF ...",
                "notes": mod["notes"],
            })
        return results

    def clear_module(self, module_id: str) -> dict:
        if module_id not in self.sim_dtcs:
            return {"success": False, "message": f"Módulo desconocido: {module_id}"}
        if module_id == "SRS" and self.srs_clear_scenario:
            from .nissan_uds import UDS_NRC_ES
            from .obd_protocol import strip_can_header_and_reassemble

            scen = self.srs_clear_scenario
            if scen == "nrc_22":
                raw = "772037F1422AAAAAAAA"
                return {
                    "success": False,
                    "module": "SRS",
                    "tx": "752",
                    "rx": "772",
                    "raw": raw,
                    "message": f"[SIMULADOR] SRS rechazó borrado: {UDS_NRC_ES['22']}",
                }
            if scen == "nrc_33":
                raw = "772037F1433AAAAAAAA"
                return {
                    "success": False,
                    "module": "SRS",
                    "tx": "752",
                    "rx": "772",
                    "raw": raw,
                    "message": f"[SIMULADOR] SRS rechazó borrado: {UDS_NRC_ES['33']}",
                }
            if scen == "nrc_78_ok":
                raw = "772037F1478AAAAAAAA\n7720154AAAAAAAAAAAA"
                payloads = strip_can_header_and_reassemble(raw, expected_rx="772")
                if any("54" in p for p in payloads):
                    self.sim_dtcs["SRS"] = []
                    return {
                        "success": True,
                        "module": "SRS",
                        "tx": "752",
                        "rx": "772",
                        "raw": raw,
                        "message": "[SIMULADOR] SRS respondió 7F 14 78 (ResponsePending) seguido de 0x54. Códigos borrados.",
                    }
        self.sim_dtcs[module_id] = []
        return {
            "success": True,
            "module": module_id,
            "raw": "54 (SIMULADOR)",
            "message": f"[SIMULADOR] Códigos de {module_id} borrados. En el auto real, si el circuito del Airbag sigue abierto, el testigo volverá a encenderse en ~2 segundos.",
        }

    def clear_obd_mil(self) -> dict:
        self.sim_dtcs["ECM"] = []
        return {
            "success": True,
            "raw": "44 (SIMULADOR)",
            "message": "[SIMULADOR] Check Engine (Modo 04) borrado correctamente.",
        }

    def send_raw(self, cmd: str) -> str:
        c = cmd.strip().upper()
        if c == "ATZ":
            return "ELM327 v1.5 (SIMULADOR NISSAN KICKS 2022)"
        if c == "ATRV":
            return "14.2V"
        if c == "ATDP":
            return "ISO 15765-4 (CAN 11/500)"
        if c == "0100":
            return "7E8 06 41 00 BE 3F A8 13"
        if c == "0902":
            return "7E8 10 14 49 02 01 33 4E 31 43 50 35 41 44 38 4E 4C 30 30 30 30 30 30"
        return f"OK [SIM] ({c})"
