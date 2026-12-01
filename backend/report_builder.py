"""
Builds the formal forensic technical report (.txt) for Nissan dealership / workshop,
explicitly comparing ECM vs SRS VIN, full 8-bit UDS status, wiggle-test timeline,
and separating [VERIFICADO] readings from [NO VERIFICADO] unknowns.
"""

from datetime import datetime
from typing import Optional


def build_forensic_txt_report(capture: dict, wiggle_summary: Optional[dict] = None) -> str:
    ecm_vin = capture.get("ecm_vin") or "No leído"
    srs_vin_entry = next((i for i in capture.get("ecu_info", []) if i.get("did") == "F190"), None)
    srs_vin = srs_vin_entry.get("value") if srs_vin_entry else "No leído (DID F190 no respondido)"

    if ecm_vin != "No leído" and srs_vin_entry:
        vin_cmp = "COINCIDE" if ecm_vin.strip().upper() == str(srs_vin).strip().upper() else "DIFIERE (¡ATENCIÓN!)"
    else:
        vin_cmp = "No verificable (falta uno de los VIN)"

    vp = capture.get("vehicle_profile") or {}
    vp_model = vp.get("model") or "Nissan Kicks 1.6 Advance MT 2022"
    vp_platform = vp.get("platform") or "P15 · Brasil · HR16DE"
    vp_vin = vp.get("vin_chassis") or "No cargado"
    vp_plate = vp.get("plate") or "—"
    vp_km = f"{vp['odometer_km']:,} km".replace(",", ".") if vp.get("odometer_km") is not None else "—"

    sup = capture.get("supported_info") or {}
    lines = [
        "======================================================================",
        "CONSTANCIA TÉCNICA FORENSE SRS / AIRBAG — NISSAN KICKS 1.6 ADVANCE MT 2022",
        "======================================================================",
        f"Vehículo: {vp_model} ({vp_platform})",
        f"VIN Chasis [PERFIL LOCAL]: {vp_vin} | Patente: {vp_plate} | Odómetro: {vp_km}",
        f"Fecha y hora captura: {capture.get('timestamp') or datetime.now().isoformat(timespec='seconds')}",
        f"Canal CAN SRS que respondió: TX {capture.get('tx', '—')} / RX {capture.get('rx', '—')} (Sesión {capture.get('session_used', '—')})",
        f"Voltaje batería/ECU: {capture.get('battery_voltage', '—')} V | Estado ignición: {capture.get('ignition_state', '—')}",
        f"VIN Motor (OBD 09 02): {ecm_vin}",
        f"VIN Central SRS (22 F1 90): {srs_vin}",
        f"Comparación VIN ECM vs SRS: {vin_cmp}",
        "",
        "--- [VERIFICADO] IDENTIFICACIÓN CENTRAL SRS (UDS 0x22 F1xx) ---",
        *[
            f"  {i.get('did')} | {i.get('label')}: {i.get('value')} (hex: {i.get('hex')})"
            for i in capture.get("ecu_info", [])
        ],
        "",
        "--- [VERIFICADO] MÁSCARA Y SOPORTE DE DTCs (UDS 0x19 0x02 / 0x0A) ---",
        f"  Availability Mask: {capture.get('availability_mask') or sup.get('availability_mask_hex') or '—'}",
        f"  Bits de estado implementados: {', '.join(sup.get('supported_status_bits', [])) or '—'}",
        f"  B0011 (Etapa 2 acompañante) en tabla 19 0A: {len(sup.get('b0011_entries', []))} entrada(s)",
        "",
        "--- [VERIFICADO] CÓDIGOS DE FALLA DETECTADOS (UDS 0x19) ---",
    ]

    for d in capture.get("dtcs", []):
        lines.extend([
            f"  Código: {d.get('code')}",
            f"  Descripción: {d.get('description')}",
            f"  Status Byte: {d.get('status_hex')} (efectivo: {d.get('status_effective_hex', d.get('status_hex'))})",
            f"  8 Bits de Estado: {', '.join(d.get('status_bits', [])) or d.get('status_text')}",
            f"  Trama cruda 19 04 (Snapshot): {d.get('snapshot_raw') or 'No disponible'}",
            f"  Trama cruda 19 06 (Extended Data): {d.get('extended_raw') or 'No disponible'}",
            "",
        ])

    lines.extend([
        "--- [VERIFICADO] EVIDENCIA CRUDA ADICIONAL ---",
        f"  Raw 19 01 (Conteo DTC): {capture.get('raw_19_01') or '—'}",
        f"  Raw 19 02: {capture.get('raw_dtc') or '—'}",
        f"  Raw 19 0A: {capture.get('raw_19_0a') or '—'}",
        f"  Raw 19 03 (Snapshot Index): {capture.get('raw_19_03') or '—'}",
        f"  Raw ECM VIN (09 02): {capture.get('raw_ecm_vin') or ('OK: ' + ecm_vin if ecm_vin != 'No leído' else '—')}",
        "",
    ])

    if wiggle_summary:
        lines.extend([
            "--- [VERIFICADO EN SESIÓN] RESUMEN MONITOR / WIGGLE TEST (TestFailed) ---",
            f"  Muestras tomadas: {wiggle_summary.get('samples', 0)} | Transiciones: {wiggle_summary.get('transitions', 0)}",
            f"  Clasificación observada: {wiggle_summary.get('classification', '—')}",
        ])
        for ev in wiggle_summary.get("events", []):
            lines.append(f"  Evento físico marcado [{ev.get('ts', '')}]: {ev.get('label', '')} (TestFailed={ev.get('test_failed')})")
        lines.append("")

    lines.extend([
        "--- PUNTOS [NO VERIFICADO] (NO ASUMIDOS SIN ESM / CAPTURA ADICIONAL) ---",
        "  - Resistencia en Ohmios en vivo del lazo AS1 (no existe DID UDS 0x22 público verificado para Bosch Kicks P15).",
        "  - Mapeo interno propietario de bytes en tramas 19 04 / 19 06 (se adjunta hex crudo sin suposiciones).",
        "  - Cantidad exacta de conectores intermedios del mazo tablero en Kicks 2022 Mercosur (requiere ESM por VIN).",
        "  - Boletines técnicos internos Nissan Argentina (verificar por VIN en concesionario y nissan.com.ar/clientes/recall-airbags.html).",
        "",
        "--- SOLICITUD TÉCNICA PARA CONCESIONARIO / TALLER OFICIAL ---",
        "  1. Dejar constancia escrita de la persistencia/reaparición del código B0010(13) tras la intervención previa.",
        "  2. Entregar copia de la orden de reparación anterior (qué conector, pin o pieza se intervino).",
        "  3. Diagnosticar circuito del airbag frontal del acompañante (Etapa 1): conector amarillo detrás de la guantera, retención de pines y traba CPA, continuidad/aislamiento de arnés hasta central SRS (batería desconectada >= 3-10 min).",
        "  4. Aislar falla con simulador de resistencia calibrado (~2.0-2.2 Ohm) si corresponde (NUNCA medir el inflador con multímetro).",
        "  5. Borrar el código solo después de reparar la causa física y validar tras múltiples ciclos de ignición + prueba de ruta.",
    ])

    return "\n".join(lines)
