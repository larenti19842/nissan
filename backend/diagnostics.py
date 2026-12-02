"""
Automated diagnostic analyzer for Nissan Kicks 2022 MT (HR16DE).
Evaluates live telemetry + module DTCs and produces actionable recommendations.
"""


def run_automated_diagnostics(live: dict, obd_dtcs: dict, modules: list[dict]) -> dict:
    findings = []
    score = 100

    # 1. Battery & Alternator check
    v = live.get("ecu_voltage") or live.get("adapter_voltage")
    rpm = live.get("rpm", 0) or 0
    if v is not None:
        if rpm > 400:
            if v < 13.2:
                score -= 20
                findings.append({
                    "area": "Sistema de Carga / Alternador",
                    "severity": "warning",
                    "title": f"Voltaje bajo con motor en marcha ({v} V)",
                    "detail": "Con el motor regulando debería estar entre 13.6 V y 14.6 V. Revisar alternador, correa o bornes.",
                })
            elif v > 15.0:
                score -= 20
                findings.append({
                    "area": "Sistema de Carga / Alternador",
                    "severity": "critical",
                    "title": f"Sobretensión detectada ({v} V)",
                    "detail": "Voltaje superior a 15 V puede dañar módulos ECM/BCM/SRS. Revisar regulador de voltaje.",
                })
            else:
                findings.append({
                    "area": "Sistema de Carga / Alternador",
                    "severity": "ok",
                    "title": f"Carga normal ({v} V)",
                    "detail": "Alternador y batería operando dentro del rango esperado (13.6–14.6 V).",
                })
        else:
            if v < 12.1:
                score -= 15
                findings.append({
                    "area": "Batería (Motor Apagado / Contacto)",
                    "severity": "warning",
                    "title": f"Batería baja ({v} V)",
                    "detail": "Batería descargada o envejecida. Voltaje bajo suele disparar falsos errores en Airbag/ABS al dar arranque.",
                })
            else:
                findings.append({
                    "area": "Batería (Contacto)",
                    "severity": "ok",
                    "title": f"Voltaje de reposo saludable ({v} V)",
                    "detail": "Batería en buen estado para diagnóstico.",
                })

    # 2. Coolant temperature check
    ect = live.get("coolant_temp")
    if ect is not None:
        if ect > 105:
            score -= 25
            findings.append({
                "area": "Refrigeración",
                "severity": "critical",
                "title": f"Temperatura alta de refrigerante ({ect} °C)",
                "detail": "Posible sobrecalentamiento. Verificar electroventilador, nivel de refrigerante y termostato.",
            })
        elif ect < 75 and (live.get("runtime_sec") or 0) > 600:
            score -= 10
            findings.append({
                "area": "Refrigeración",
                "severity": "warning",
                "title": f"Motor frío tras >10 min de marcha ({ect} °C)",
                "detail": "Posible termostato trabado abierto.",
            })
        else:
            findings.append({
                "area": "Refrigeración",
                "severity": "ok",
                "title": f"Temperatura de refrigerante normal ({ect} °C)",
                "detail": "Rango normal de operación (hasta ~98 °C).",
            })

    # 3. Fuel Trims (STFT / LTFT)
    stft = live.get("stft_b1")
    ltft = live.get("ltft_b1")
    if stft is not None and ltft is not None:
        total_trim = abs(stft + ltft)
        if total_trim > 15:
            score -= 15
            findings.append({
                "area": "Mezcla Aire/Combustible",
                "severity": "warning",
                "title": f"Desviación importante de mezcla (STFT {stft}%, LTFT {ltft}%)",
                "detail": "Ajuste total > 15%. Posible entrada de aire no medida (fuga de vacío), sensor MAF sucio o baja presión de combustible.",
            })
        else:
            findings.append({
                "area": "Mezcla Aire/Combustible",
                "severity": "ok",
                "title": f"Ajustes de combustible estables (STFT {stft}%, LTFT {ltft}%)",
                "detail": "La inyección compensa dentro de tolerancias normales (±10%).",
            })

    # 4. OBD-II DTCs
    stored = obd_dtcs.get("stored", [])
    pending = obd_dtcs.get("pending", [])
    if stored or pending:
        score -= 15 * len(stored) + 5 * len(pending)
        for d in stored:
            findings.append({
                "area": "Motor (OBD-II Confirmado)",
                "severity": "critical",
                "title": f"{d['code']}: {d['description']}",
                "detail": "Falla confirmada en ECM.",
            })
        for d in pending:
            findings.append({
                "area": "Motor (OBD-II Pendiente)",
                "severity": "warning",
                "title": f"{d['code']}: {d['description']}",
                "detail": "Falla intermitente o en evaluación durante el ciclo de manejo.",
            })

    # 5. Multi-module UDS DTCs (SRS, ABS, BCM, etc.)
    for mod in modules:
        for d in mod.get("dtcs", []):
            sev = "critical" if mod["id"] in ("SRS", "ABS") else "warning"
            score -= 20 if mod["id"] == "SRS" else 10
            extra = ""
            if mod["id"] == "SRS":
                base_code = d.get("base_code", "")
                is_historic = d.get("test_failed") is False
                state_hint = (
                    " Falla histórica/intermitente (TestFailed=0 ahora): exportar Constancia Forense antes de borrar."
                    if is_historic
                    else " Falla ACTIVA (TestFailed=1): borrar el DTC no mantendrá la luz apagada hasta reparar el circuito."
                )
                if base_code in ("B0010", "B0011"):
                    extra = (
                        " Nota Airbag Acompañante: circuito del airbag frontal del pasajero (tablero/detrás de la guantera)."
                        + state_hint
                        + " Revisar conector amarillo/CPA y arnés con batería desconectada mínimo 10 min."
                    )
                elif base_code in ("B0001", "B0002", "B1049", "B1054"):
                    extra = (
                        " Nota Airbag Conductor: revisar cinta espiral (clockspring) y conectores bajo columna de dirección"
                        " (batería desconectada mínimo 10 min)."
                        + state_hint
                    )
                else:
                    extra = " Nota Airbag:" + state_hint
            findings.append({
                "area": mod["name"],
                "severity": sev,
                "title": f"{d['code']}: {d['description']}",
                "detail": f"Estado: {d.get('status_text', 'Almacenado')}.{extra}",
            })

    score = max(0, min(100, score))
    return {
        "health_score": score,
        "status": "Óptimo" if score >= 90 else ("Atención" if score >= 65 else "Requiere Revisión"),
        "findings": findings,
    }
