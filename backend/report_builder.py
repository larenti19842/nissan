"""
Builds the formal forensic technical report (.txt) for Nissan dealership / workshop,
explicitly comparing ECM vs SRS VIN, full 8-bit UDS status, wiggle-test timeline,
and separating [VERIFICADO] readings from [NO VERIFICADO] unknowns.
"""

from datetime import datetime
from html import escape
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


def build_forensic_html_report(
    vehicle_profile: Optional[dict],
    srs_capture: Optional[dict] = None,
    modules_scan: Optional[list[dict]] = None,
    live_telemetry: Optional[dict] = None,
    autoprint: bool = False,
) -> str:
    """Build a standalone A4 printable HTML technical report (ready to print / Save as PDF)."""
    vp = vehicle_profile or {}
    vp_model = escape(str(vp.get("model") or "Nissan Kicks 1.6 Advance MT 2022"))
    vp_platform = escape(str(vp.get("platform") or "P15 · Brasil · HR16DE 1.6L"))
    vp_vin = escape(str(vp.get("vin_chassis") or "No cargado"))
    vp_plate = escape(str(vp.get("plate") or "—"))
    km_val = vp.get("odometer_km")
    vp_km = escape(f"{km_val:,} km".replace(",", ".")) if km_val is not None else "—"
    vp_notes = escape(str(vp.get("service_notes") or "Sin notas"))
    now_str = escape(datetime.now().isoformat(timespec="seconds"))

    # 1. Telemetry section
    live = live_telemetry or {}
    if live:
        volt = live.get("ecu_voltage") or live.get("adapter_voltage")
        telem_html = f"""
        <div class="kpi-grid">
          <div class="kpi"><span>Batería / Alternador</span><strong>{escape(str(volt if volt is not None else "—"))} V</strong></div>
          <div class="kpi"><span>Refrigerante (ECT)</span><strong>{escape(str(live.get("coolant_temp", "—")))} °C</strong></div>
          <div class="kpi"><span>RPM</span><strong>{escape(str(live.get("rpm", "—")))}</strong></div>
          <div class="kpi"><span>STFT / LTFT B1</span><strong>{escape(str(live.get("stft_b1", "—")))}% / {escape(str(live.get("ltft_b1", "—")))}%</strong></div>
        </div>"""
    else:
        telem_html = '<p class="muted">Sin telemetría en vivo reciente (informe generado desde datos locales guardados).</p>'

    # 2. CAN Modules table
    mods = modules_scan or []
    if mods:
        mod_rows = []
        for m in mods:
            dtcs = m.get("dtcs") or []
            if not m.get("reachable"):
                st_cls, st_txt = "st-off", "Sin respuesta"
            elif not dtcs:
                st_cls, st_txt = "st-ok", "OK (0 DTCs)"
            elif any(d.get("test_failed", True) for d in dtcs):
                st_cls, st_txt = "st-act", f"Activa ({len(dtcs)})"
            else:
                st_cls, st_txt = "st-hist", f"Histórica ({len(dtcs)})"
            codes_str = ", ".join(escape(str(d.get("code", ""))) for d in dtcs) or "—"
            mod_rows.append(
                f"<tr>"
                f"<td><b>{escape(str(m.get('id', '')))}</b> — {escape(str(m.get('name', '')))}</td>"
                f"<td><code>{escape(str(m.get('tx', '—')))} / {escape(str(m.get('rx', '—')))}</code></td>"
                f"<td><span class='pill {st_cls}'>{escape(st_txt)}</span></td>"
                f"<td>{codes_str}</td>"
                f"</tr>"
            )
        modules_html = f"""
        <table>
          <thead><tr><th>Módulo CAN</th><th>TX / RX</th><th>Estado</th><th>DTCs</th></tr></thead>
          <tbody>{''.join(mod_rows)}</tbody>
        </table>"""
    else:
        modules_html = '<p class="muted">Sin barrido multi-módulo registrado todavía.</p>'

    # 3. SRS Deep Inspection section
    cap = srs_capture or {}
    if cap:
        ecm_vin = str(cap.get("ecm_vin") or "No leído")
        srs_vin_entry = next((i for i in cap.get("ecu_info", []) if i.get("did") == "F190"), None)
        srs_vin = str(srs_vin_entry.get("value")) if srs_vin_entry else "No leído"
        did_rows = "".join(
            f"<tr><td><code>{escape(str(i.get('did', '')))}</code></td>"
            f"<td>{escape(str(i.get('label', '')))}</td>"
            f"<td><b>{escape(str(i.get('value', '')))}</b></td></tr>"
            for i in cap.get("ecu_info", [])
        ) or "<tr><td colspan='3' class='muted'>Sin DIDs F1xx leídos</td></tr>"

        dtc_cards = []
        for d in cap.get("dtcs", []):
            snaps_html = "".join(
                f"<div>Rec {escape(str(s.get('record_num', '—')))} (DIDs: {escape(str(s.get('num_dids', '—')))}): "
                f"<code>{escape(str(s.get('raw_hex', '')))}</code>"
                + (f"<br/><span class='inferred'>{escape(str(s.get('did_1000_note')))}</span>" if s.get("did_1000_note") else "")
                + "</div>"
                for s in (d.get("snapshot_records") or [])
            ) or "No disponible"
            exts_html = "".join(
                f"<div>Rec {escape(str(e.get('record', '—')))}: <code>{escape(str(e.get('hex', '')))}</code></div>"
                for e in (d.get("extended_records") or [])
            ) or "No soportado / vacío"
            bits = ", ".join(escape(str(b)) for b in (d.get("status_bits") or [])) or escape(str(d.get("status_text", "")))
            dtc_cards.append(f"""
            <div class="dtc-box">
              <div><b>{escape(str(d.get('code', '')))}</b> — {escape(str(d.get('description', '')))}</div>
              <div class="small"><b>Status:</b> {escape(str(d.get('status_hex', '')))} · {bits}</div>
              <div class="small"><b>Freeze Frame (19 04):</b> {snaps_html}</div>
              <div class="small"><b>Datos Extendidos (19 06):</b> {exts_html}</div>
            </div>""")
        dtcs_section = "".join(dtc_cards) or '<p class="ok-note">Sin DTCs registrados en SRS al momento de esta captura.</p>'

        srs_html = f"""
        <p class="small">
          <b>Canal CAN:</b> <code>{escape(str(cap.get('tx', '—')))} / {escape(str(cap.get('rx', '—')))}</code> ·
          <b>Sesión:</b> <code>{escape(str(cap.get('session_used', '—')))}</code> ·
          <b>Máscara 19 02:</b> <code>{escape(str(cap.get('availability_mask', '—')))}</code> ·
          <b>Fecha captura:</b> {escape(str(cap.get('timestamp', '—')))}<br/>
          <b>VIN Motor (OBD 0902):</b> {escape(ecm_vin)} · <b>VIN SRS (22 F190):</b> {escape(srs_vin)}
        </p>
        <table>
          <thead><tr><th>DID</th><th>Parámetro Central SRS</th><th>Valor</th></tr></thead>
          <tbody>{did_rows}</tbody>
        </table>
        {dtcs_section}
        <div class="raw-box small">
          <b>Evidencia hex cruda [VERIFICADO]:</b><br/>
          Raw 19 02: <code>{escape(str(cap.get('raw_dtc') or '—'))}</code><br/>
          Raw 19 01: <code>{escape(str(cap.get('raw_19_01') or '—'))}</code> ·
          Raw 19 0A: <code>{escape(str(cap.get('raw_19_0a') or '—'))}</code> ·
          Raw 19 03: <code>{escape(str(cap.get('raw_19_03') or '—'))}</code>
        </div>"""
    else:
        srs_html = '<p class="muted">Sin captura de Inspección Profunda SRS registrada todavía.</p>'

    print_script = '<script>window.addEventListener("load", function(){ setTimeout(function(){ window.print(); }, 250); });</script>' if autoprint else ""

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <title>Informe Técnico PDF — Nissan Kicks 1.6 Advance MT 2022</title>
  <style>
    @page {{ size: A4; margin: 14mm; }}
    * {{ box-sizing: border-box; }}
    body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #111827; margin: 0; padding: 20px; background: #f3f4f6; line-height: 1.45; }}
    .sheet {{ max-width: 900px; margin: 0 auto; background: #fff; padding: 24px 28px; border: 1px solid #d1d5db; border-radius: 6px; }}
    .toolbar {{ max-width: 900px; margin: 0 auto 12px; display: flex; justify-content: space-between; align-items: center; gap: 10px; }}
    .btn-print {{ background: #c3002f; color: #fff; border: none; padding: 9px 16px; border-radius: 6px; font-weight: 700; cursor: pointer; font-size: 13px; }}
    .header {{ border-bottom: 3px solid #c3002f; padding-bottom: 10px; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: flex-end; gap: 12px; }}
    .header h1 {{ margin: 0; font-size: 18px; color: #111827; }}
    .header .sub {{ font-size: 12px; color: #4b5563; margin-top: 2px; }}
    h2 {{ font-size: 14px; margin: 16px 0 8px; padding-bottom: 3px; border-bottom: 1px solid #e5e7eb; color: #1f2937; text-transform: uppercase; letter-spacing: 0.4px; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 10px; font-size: 12px; }}
    th, td {{ border: 1px solid #d1d5db; padding: 6px 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f9fafb; font-weight: 700; }}
    code {{ background: #f3f4f6; padding: 1px 4px; border-radius: 3px; font-family: Consolas, monospace; font-size: 11px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 10px; }}
    .kpi {{ border: 1px solid #d1d5db; border-radius: 5px; padding: 8px; background: #f9fafb; }}
    .kpi span {{ display: block; font-size: 11px; color: #6b7280; }}
    .kpi strong {{ font-size: 14px; }}
    .pill {{ display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .st-ok {{ background: #dcfce7; color: #166534; }}
    .st-hist {{ background: #fef3c7; color: #92400e; }}
    .st-act {{ background: #fee2e2; color: #991b1b; }}
    .st-off {{ background: #e5e7eb; color: #374151; }}
    .dtc-box {{ border: 1px solid #fca5a5; background: #fef2f2; border-radius: 5px; padding: 9px 11px; margin: 8px 0; }}
    .raw-box {{ background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 5px; padding: 8px 10px; margin-top: 8px; word-break: break-all; }}
    .safety-box {{ border: 2px solid #b91c1c; background: #fef2f2; border-radius: 5px; padding: 10px 12px; font-size: 12px; margin-top: 10px; }}
    .safety-box ul, .unverified-box ul {{ margin: 4px 0 0; padding-left: 18px; }}
    .unverified-box {{ border: 1px solid #d1d5db; background: #f9fafb; border-radius: 5px; padding: 10px 12px; font-size: 12px; margin-top: 10px; }}
    .inferred {{ color: #1d4ed8; font-weight: 600; }}
    .ok-note {{ color: #166534; font-weight: 600; font-size: 12.5px; }}
    .small {{ font-size: 12px; }}
    .muted {{ color: #6b7280; font-size: 12px; }}
    @media print {{
      body {{ background: #fff; padding: 0; }}
      .no-print {{ display: none !important; }}
      .sheet {{ border: none; padding: 0; max-width: 100%; }}
      h2, .dtc-box, .safety-box, .unverified-box {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar no-print">
    <span class="muted">Vista previa A4 — elegí <b>Guardar como PDF</b> en el diálogo de impresión.</span>
    <button class="btn-print" onclick="window.print()">Imprimir / Guardar como PDF</button>
  </div>
  <div class="sheet">
    <div class="header">
      <div>
        <h1>INFORME TÉCNICO DE DIAGNÓSTICO AUTOMOTRIZ</h1>
        <div class="sub">{vp_model} ({vp_platform})</div>
      </div>
      <div class="small" style="text-align:right;">
        <b>Emitido:</b> {now_str}<br/>
        <b>Bus:</b> CAN 11-bit 500 kbps (ISO 15765-4 / UDS)
      </div>
    </div>

    <h2>1. Perfil Local del Vehículo [PERFIL LOCAL]</h2>
    <table>
      <tbody>
        <tr><th>VIN Chasis</th><td><code>{vp_vin}</code></td><th>Patente</th><td><b>{vp_plate}</b></td></tr>
        <tr><th>Kilometraje</th><td>{vp_km}</td><th>Notas de Servicio</th><td>{vp_notes}</td></tr>
      </tbody>
    </table>

    <h2>2. Telemetría Reciente</h2>
    {telem_html}

    <h2>3. Topología y Estado de Módulos CAN</h2>
    {modules_html}

    <h2>4. Inspección Forense Central SRS / Airbag (752 / 772)</h2>
    {srs_html}

    <div class="unverified-box">
      <b>Puntos [NO VERIFICADO] (no asumidos sin ESM oficial por VIN):</b>
      <ul>
        <li>Resistencia en Ohmios en vivo del lazo AS1 (no existe DID UDS 0x22 público verificado para Bosch Kicks P15).</li>
        <li>Mapeo interno propietario completo de bytes en tramas <code>19 04</code> / <code>19 06</code> (solo se decodifican campos estándar o etiquetados <code>[INFERIDO]</code>).</li>
        <li>Cantidad exacta de conectores intermedios del mazo del tablero en Kicks 2022 Mercosur (requiere inspección física / ESM).</li>
      </ul>
    </div>

    <div class="safety-box">
      <b>Reglas Obligatorias de Seguridad Física SRS (Airbag):</b>
      <ul>
        <li>Llave en <code>OFF</code> y desconectar borne negativo (<code>-</code>) de la batería 12 V; esperar <b>mínimo 10 minutos</b> antes de tocar conectores amarillos.</li>
        <li><b>PROHIBIDO</b> medir continuidad o resistencia con multímetro directamente sobre los pines del inflador (squib).</li>
        <li><b>PROHIBIDO</b> enchufar o desenchufar conectores SRS con la batería conectada o circular con resistencia de prueba (2.2 Ω) instalada.</li>
        <li>Mantener cara y cuerpo fuera de la zona de despliegue al reconectar la batería y poner contacto por primera vez.</li>
      </ul>
    </div>
  </div>
  {print_script}
</body>
</html>"""

