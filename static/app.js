const $ = (id) => document.getElementById(id);

let ws = null;
const chartHistory = { rpm: [], stft: [] };
const MAX_POINTS = 60;

// --- Tab Navigation ---
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// --- Connection Mode Toggle ---
$("connMode").addEventListener("change", () => {
  const isWifi = $("connMode").value === "wifi";
  $("wifiHost").disabled = !isWifi;
  $("wifiPort").disabled = !isWifi;
});

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Error en el servidor");
  }
  return data;
}

function updateStatusUI(status) {
  const pill = $("statusPill");
  pill.classList.remove("online", "sim", "offline");
  if (!status.connected) {
    pill.classList.add("offline");
    $("statusText").textContent = "Desconectado";
    $("btnConnect").classList.remove("hidden");
    $("btnDisconnect").classList.add("hidden");
  } else if (status.mode === "simulator") {
    pill.classList.add("sim");
    $("statusText").textContent = "Simulador Activo";
    $("btnConnect").classList.add("hidden");
    $("btnDisconnect").classList.remove("hidden");
  } else {
    pill.classList.add("online");
    $("statusText").textContent = `WiFi ${status.host}:${status.port}`;
    $("btnConnect").classList.add("hidden");
    $("btnDisconnect").classList.remove("hidden");
  }

  $("infoVin").textContent = status.vin || "—";
  $("infoAdapter").textContent = status.adapter_version || "—";
  $("infoProtocol").textContent = status.protocol || "—";
  if (status.mode === "simulator") {
    $("btnSimToggleSrs").classList.remove("hidden");
  } else {
    $("btnSimToggleSrs").classList.add("hidden");
  }
}

$("btnConnect").addEventListener("click", async () => {
  const mode = $("connMode").value;
  const host = $("wifiHost").value.trim() || "192.168.0.10";
  const port = parseInt($("wifiPort").value, 10) || 35000;
  $("btnConnect").disabled = true;
  $("btnConnect").textContent = "Conectando...";
  try {
    await api("/api/connect", {
      method: "POST",
      body: JSON.stringify({ mode, host, port }),
    });
    const status = await api("/api/status");
    updateStatusUI(status);
    startTelemetryWS();
  } catch (err) {
    alert(`Error de conexión: ${err.message}`);
  } finally {
    $("btnConnect").disabled = false;
    $("btnConnect").textContent = "Conectar";
  }
});

$("btnDisconnect").addEventListener("click", async () => {
  stopSrsMonitor();
  await api("/api/disconnect", { method: "POST" });
  if (ws) ws.close();
  const status = await api("/api/status");
  updateStatusUI(status);
});

// --- Gauges & Telemetry ---
function setGauge(arcId, value, min, max) {
  const arc = $(arcId);
  if (!arc || value === undefined || value === null) return;
  const pct = Math.max(0, Math.min(1, (value - min) / (max - min)));
  const totalLen = 220;
  arc.style.strokeDashoffset = totalLen - pct * totalLen;
}

function renderTelemetry(d) {
  if (!d) return;
  $("val-rpm").textContent = d.rpm ?? "—";
  setGauge("arc-rpm", d.rpm ?? 0, 0, 7000);

  $("val-speed").textContent = d.speed ?? "—";
  setGauge("arc-speed", d.speed ?? 0, 0, 200);

  $("val-coolant").textContent = d.coolant_temp !== undefined ? `${d.coolant_temp}` : "—";
  setGauge("arc-coolant", d.coolant_temp ?? 0, 0, 120);

  const volt = d.ecu_voltage ?? d.adapter_voltage;
  $("val-voltage").textContent = volt !== undefined ? `${volt.toFixed(2)}` : "—";
  setGauge("arc-voltage", volt ?? 0, 10, 16);

  $("m-load").textContent = d.engine_load !== undefined ? `${d.engine_load} %` : "—";
  $("m-tps").textContent = d.throttle_pos !== undefined ? `${d.throttle_pos} %` : "—";
  $("m-maf").textContent = d.maf_gs !== undefined ? `${d.maf_gs} g/s` : "—";
  $("m-map").textContent = d.map_kpa !== undefined ? `${d.map_kpa} kPa` : "—";
  $("m-timing").textContent = d.timing_advance !== undefined ? `${d.timing_advance} °` : "—";
  $("m-stft").textContent = d.stft_b1 !== undefined ? `${d.stft_b1} %` : "—";
  $("m-ltft").textContent = d.ltft_b1 !== undefined ? `${d.ltft_b1} %` : "—";
  $("m-iat").textContent = d.iat_temp !== undefined ? `${d.iat_temp} °C` : "—";
  $("m-baro").textContent = d.baro_kpa !== undefined ? `${d.baro_kpa} kPa` : "—";
  $("m-fuel").textContent = d.fuel_level !== undefined ? `${d.fuel_level} %` : "—";
  $("m-amb").textContent = d.ambient_temp !== undefined ? `${d.ambient_temp} °C` : "—";
  $("m-runtime").textContent = d.runtime_sec !== undefined ? `${d.runtime_sec} s` : "—";

  if (d.rpm !== undefined) {
    chartHistory.rpm.push(d.rpm);
    if (chartHistory.rpm.length > MAX_POINTS) chartHistory.rpm.shift();
  }
  if (d.stft_b1 !== undefined) {
    chartHistory.stft.push(d.stft_b1);
    if (chartHistory.stft.length > MAX_POINTS) chartHistory.stft.shift();
  }
  drawChart();
}

function drawChart() {
  const canvas = $("liveChart");
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Grid
  ctx.strokeStyle = "#1b2434";
  ctx.lineWidth = 1;
  for (let y = 25; y < h; y += 40) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

  // RPM Line (0 - 7000)
  if (chartHistory.rpm.length > 1) {
    ctx.strokeStyle = "#c3002f";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    chartHistory.rpm.forEach((v, i) => {
      const x = (i / (MAX_POINTS - 1)) * w;
      const y = h - Math.min(1, v / 7000) * (h - 20) - 10;
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.stroke();
  }

  // STFT Line (-25 to +25)
  if (chartHistory.stft.length > 1) {
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.beginPath();
    chartHistory.stft.forEach((v, i) => {
      const x = (i / (MAX_POINTS - 1)) * w;
      const norm = (v + 25) / 50;
      const y = h - Math.max(0, Math.min(1, norm)) * (h - 20) - 10;
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.stroke();
  }

  ctx.fillStyle = "#e6edf7";
  ctx.font = "12px Segoe UI";
  ctx.fillText("Rojo: RPM (0–7000)   |   Celeste: STFT (-25% a +25%)", 12, 18);
}

function startTelemetryWS() {
  if (ws) ws.close();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/telemetry`);
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.connected && msg.data) {
      renderTelemetry(msg.data);
    } else if (msg.error) {
      api("/api/status").then(updateStatusUI).catch(() => {});
    }
  };
}

// --- Automated Diagnostics ---
$("btnRunAuto").addEventListener("click", async () => {
  $("btnRunAuto").disabled = true;
  $("btnRunAuto").textContent = "Analizando vehículo...";
  try {
    const res = await api("/api/diagnostics/auto", { method: "POST" });
    $("autoResults").classList.remove("hidden");
    const r = res.report;
    $("scoreVal").textContent = r.health_score;
    $("scoreStatus").textContent = `Estado General: ${r.status}`;
    $("scoreSummary").textContent = `Se analizaron ${r.findings.length} puntos entre sensores en vivo y módulos CAN.`;

    const circle = $("scoreCircle");
    circle.style.borderColor =
      r.health_score >= 90 ? "var(--green)" : r.health_score >= 65 ? "var(--warn)" : "var(--danger)";

    $("findingsList").innerHTML = r.findings
      .map(
        (f) => `
        <div class="finding ${f.severity}">
          <div class="finding-area">${f.area}</div>
          <div class="finding-title">${f.title}</div>
          <div class="finding-detail">${f.detail}</div>
        </div>`
      )
      .join("");

    renderModules(res.modules);
  } catch (err) {
    alert(err.message);
  } finally {
    $("btnRunAuto").disabled = false;
    $("btnRunAuto").textContent = "Ejecutar Diagnóstico Completo";
  }
});

// --- Modules & OBD-II DTCs ---
$("btnScanObd").addEventListener("click", async () => {
  $("btnScanObd").disabled = true;
  try {
    const data = await api("/api/obd/dtcs");
    $("obdDtcBox").classList.remove("hidden");
    const renderList = (title, items) =>
      `<p style="margin:8px 0 4px;"><strong>${title}:</strong> ${
        items.length ? "" : "Sin códigos"
      }</p>` +
      items.map((d) => `<div class="dtc-item"><strong>${d.code}</strong> — ${d.description}</div>`).join("");

    $("obdDtcContent").innerHTML =
      renderList("Confirmados (Modo 03)", data.stored) +
      renderList("Pendientes (Modo 07)", data.pending) +
      renderList("Permanentes (Modo 0A)", data.permanent);

    if (data.vin) $("infoVin").textContent = data.vin;
  } catch (err) {
    alert(err.message);
  } finally {
    $("btnScanObd").disabled = false;
  }
});

function renderModules(modules) {
  $("modulesGrid").innerHTML = modules
    .map((m) => {
      let badge = `<span class="badge offline">Sin respuesta</span>`;
      if (m.reachable && m.dtcs.length === 0) badge = `<span class="badge ok">OK (0 fallas)</span>`;
      if (m.reachable && m.dtcs.length > 0) badge = `<span class="badge fault">${m.dtcs.length} falla(s)</span>`;

      const dtcsHtml = m.dtcs
        .map(
          (d) => `
          <div class="dtc-item">
            <strong>${d.code}</strong> — ${d.description}
            <div style="color:var(--muted);font-size:11px;margin-top:2px;">${d.status_text || ""}</div>
          </div>`
        )
        .join("");

      const warnHtml = m.warning ? `<div style="font-size:12px;color:var(--warn);">${m.warning}</div>` : "";
      const clearBtn = m.reachable
        ? `<button class="btn btn-danger" style="margin-top:6px;" onclick="clearModule('${m.id}')">Intentar Borrar ${m.id}</button>`
        : "";

      return `
        <div class="module-card">
          <div class="module-top">
            <strong>${m.name}</strong>
            ${badge}
          </div>
          <div style="font-size:11px;color:var(--muted);">CAN TX: <code>${m.tx}</code> · RX: <code>${m.rx}</code></div>
          <div style="font-size:12px;color:var(--muted);">${m.notes}</div>
          ${dtcsHtml}
          ${warnHtml}
          ${clearBtn}
        </div>`;
    })
    .join("");
}

window.clearModule = async (modId) => {
  const extraWarn =
    modId === "SRS"
      ? "\n\n¡ATENCIÓN! Esto también borrará el Freeze Frame (19 04) y contadores (19 06). Asegúrate de haber exportado la Constancia Técnica antes."
      : "";
  if (!confirm(`¿Seguro que deseas intentar borrar los códigos de falla del módulo ${modId}?${extraWarn}`)) return;
  try {
    const params = new URLSearchParams();
    if (modId === "SRS") {
      params.set("confirm_srs_clear", "true");
      if (srsTargetTx && srsTargetRx) {
        params.set("tx", srsTargetTx);
        params.set("rx", srsTargetRx);
      }
    }
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await api(`/api/nissan/modules/${modId}/clear${qs}`, { method: "POST" });
    alert(res.message);
    $("btnScanModules").click();
  } catch (err) {
    alert(err.message);
  }
};

$("btnScanModules").addEventListener("click", async () => {
  $("btnScanModules").disabled = true;
  $("btnScanModules").textContent = "Escaneando módulos CAN...";
  try {
    const data = await api("/api/nissan/modules");
    renderModules(data.modules);
  } catch (err) {
    alert(err.message);
  } finally {
    $("btnScanModules").disabled = false;
    $("btnScanModules").textContent = "Escanear Todos los Módulos";
  }
});

// --- SRS Live Monitor (B0010-13 Wiggle Test) ---
let srsMonTimer = null;
let srsTargetTx = null;
let srsTargetRx = null;

function renderSrsMonitorState(res) {
  const banner = $("srsMonStatus");
  const details = $("srsMonDetails");
  banner.classList.remove("idle", "active-fault", "circuit-ok");

  if (!res.reachable) {
    banner.classList.add("active-fault");
    banner.textContent = res.warning || "Sin respuesta del módulo SRS.";
    details.innerHTML = "";
    return;
  }

  if (res.dtcs.length === 0) {
    banner.classList.add("circuit-ok");
    banner.textContent = `SRS (${res.tx}/${res.rx}): SIN FALLAS — Circuito OK y memoria limpia.`;
    details.innerHTML = "";
    return;
  }

  if (res.circuit_ok_now) {
    banner.classList.add("circuit-ok");
    banner.innerHTML = `CIRCUITO OK AHORA (<code>TestFailed = 0</code>) — Falla solo histórica. ¡Ahora puedes presionar Borrar SRS para apagar el testigo! <button class="btn btn-primary" style="margin-left:10px;" onclick="clearModule('SRS')">Borrar SRS Ahora</button>`;
  } else {
    banner.classList.add("active-fault");
    banner.textContent = `FALLA ACTIVA AHORA (TestFailed = 1) — El circuito sigue abierto. Si borras ahora, el testigo volverá a prenderse.`;
  }

  details.innerHTML = res.dtcs
    .map(
      (d) => `
      <div class="dtc-item">
        <strong>${d.code}</strong> — ${d.description}
        <div style="color:var(--muted);font-size:11px;margin-top:2px;">CAN ${res.tx}/${res.rx} · Status: <code>${d.status_hex || ""}</code> (${d.status_text || ""})</div>
      </div>`
    )
    .join("");
}

async function pollSrsMonitorOnce() {
  try {
    const qs = srsTargetTx && srsTargetRx ? `?tx=${srsTargetTx}&rx=${srsTargetRx}` : "";
    const res = await api(`/api/nissan/srs/monitor${qs}`);
    renderSrsMonitorState(res);
  } catch (err) {
    $("srsMonStatus").className = "srs-mon-banner active-fault";
    $("srsMonStatus").textContent = `Error en monitor SRS: ${err.message}`;
    stopSrsMonitor();
  }
}

function stopSrsMonitor() {
  if (srsMonTimer) {
    clearInterval(srsMonTimer);
    srsMonTimer = null;
  }
  $("btnStartSrsMon").classList.remove("hidden");
  $("btnStopSrsMon").classList.add("hidden");
}

$("btnStartSrsMon").addEventListener("click", async () => {
  if (!$("chkSrsSafetyAck").checked) {
    alert("Debes confirmar el aviso de seguridad física SRS (casilla roja arriba) antes de iniciar el Monitor SRS.");
    return;
  }
  $("btnStartSrsMon").classList.add("hidden");
  $("btnStopSrsMon").classList.remove("hidden");
  await pollSrsMonitorOnce();
  srsMonTimer = setInterval(pollSrsMonitorOnce, 1200);
});

$("btnStopSrsMon").addEventListener("click", () => {
  stopSrsMonitor();
  $("srsMonStatus").className = "srs-mon-banner idle";
  $("srsMonStatus").textContent = "Monitor SRS detenido.";
});

window.selectSrsTarget = async (tx, rx) => {
  srsTargetTx = tx;
  srsTargetRx = rx;
  try {
    await api("/api/nissan/can/profile", {
      method: "POST",
      body: JSON.stringify({ srs_tx: tx, srs_rx: rx }),
    });
  } catch (_) {}
  $("srsMonStatus").className = "srs-mon-banner circuit-ok";
  $("srsMonStatus").textContent = `Objetivo SRS fijado y guardado en CAN TX=${tx} / RX=${rx}. Ya puedes usar Monitor SRS o Inspección Profunda.`;
};

$("btnDiscoverCan").addEventListener("click", async () => {
  $("btnDiscoverCan").disabled = true;
  $("btnDiscoverCan").textContent = "Descubriendo bus CAN...";
  try {
    const res = await api("/api/nissan/can/discover", { method: "POST" });
    const out = $("canDiscoverOutput");
    out.classList.remove("hidden");
    const rows = (res.found || [])
      .map((m) => {
        const idents = Object.entries(m.ident || {})
          .map(([k, v]) => `<code>${k}</code>: ${v}`)
          .join("<br/>") || "Respondió 3E 00";
        return `<tr>
          <td><code>${m.tx} / ${m.rx}</code></td>
          <td>${m.likely_role}</td>
          <td>${idents}</td>
          <td><button class="btn btn-secondary" onclick="selectSrsTarget('${m.tx}','${m.rx}')">Fijar como SRS</button></td>
        </tr>`;
      })
      .join("");
    out.innerHTML = `
      <p style="margin-top:10px;font-size:12.5px;color:var(--muted);">Se escanearon ${res.scanned_pairs} pares CAN (solo lectura 22 F1xx / 3E 00). Módulos activos: <b>${(res.found || []).length}</b></p>
      <table class="did-table">
        <thead><tr><th>CAN TX/RX</th><th>Rol Probable</th><th>Identificación ECU (DIDs)</th><th>Acción</th></tr></thead>
        <tbody>${rows || "<tr><td colspan='4'>Ningún módulo respondió. Verifica contacto ON.</td></tr>"}</tbody>
      </table>`;
  } catch (err) {
    alert(err.message);
  } finally {
    $("btnDiscoverCan").disabled = false;
    $("btnDiscoverCan").textContent = "Descubrir Bus CAN (Solo Lectura)";
  }
});

$("btnSimToggleSrs").addEventListener("click", async () => {
  try {
    const res = await api("/api/nissan/srs/sim-toggle", { method: "POST" });
    renderSrsMonitorState(res);
  } catch (err) {
    alert(err.message);
  }
});

let lastDeepSrsReport = null;

$("btnDeepSrs").addEventListener("click", async () => {
  $("btnDeepSrs").disabled = true;
  $("btnDeepSrs").textContent = "Leyendo central SRS...";
  try {
    const qs = srsTargetTx && srsTargetRx ? `?tx=${srsTargetTx}&rx=${srsTargetRx}` : "";
    const res = await api(`/api/nissan/srs/deep-inspect${qs}`, { method: "POST" });
    lastDeepSrsReport = res;
    const out = $("srsDeepOutput");
    out.classList.remove("hidden");

    if (!res.reachable) {
      out.innerHTML = `<div class="srs-mon-banner active-fault">${res.warning}</div>`;
      return;
    }

    srsTargetTx = res.tx;
    srsTargetRx = res.rx;

    const infoRows = (res.ecu_info || [])
      .map((i) => `<tr><td><code>${i.did}</code></td><td>${i.label}</td><td><strong>${i.value}</strong></td></tr>`)
      .join("");

    const sup = res.supported_info || {};
    const supHtml = sup.availability_mask_hex
      ? `<div style="margin-top:10px;font-size:12px;color:var(--muted);background:var(--surface-2);padding:10px;border-radius:8px;border:1px solid var(--border);">
          <div><b>19 0A — Máscara de bits soportados:</b> <code>${sup.availability_mask_hex}</code> (${(sup.supported_status_bits || []).join(", ")})</div>
          <div><b>DTCs soportados en SRS:</b> ${sup.supported_dtc_count ?? "—"} · <b>B0011 (Etapa 2) presente en tabla:</b> ${(sup.b0011_entries || []).length ? sup.b0011_entries.map((x) => `${x.code} (${x.status_hex})`).join(", ") : "No reportado"}</div>
         </div>`
      : "";

    const dtcBlocks = (res.dtcs || [])
      .map((d) => {
        const ext = (d.extended_records || [])
          .map((e) => `Registro ${e.record}: hex <code>${e.hex}</code> (bytes dec: <b>${(e.bytes_dec || []).join(", ")}</b>)`)
          .join("<br/>") || "Sin datos extendidos (19 06 no soportado o vacío)";
        const snap = (d.snapshot_records || [])
          .map((s) => `Rec ${s.record_num || "—"} (DIDs: ${s.num_dids ?? "—"}, primer DID: <code>${s.first_did_hint || "—"}</code>): <code>${s.raw_hex}</code>`)
          .join("<br/>") || "Sin Snapshot (19 04 no soportado o vacío)";
        return `
          <div class="dtc-item" style="margin-top:8px;">
            <strong>${d.code}</strong> — ${d.description}
            <div style="font-size:11.5px;color:var(--muted);margin-top:4px;">
              <div><b>Estado:</b> ${d.status_text} (<code>${d.status_hex}</code>)</div>
              <div><b>Freeze Frame / Snapshot (19 04):</b> ${snap}</div>
              <div><b>Datos Extendidos (19 06):</b> ${ext}</div>
            </div>
          </div>`;
      })
      .join("") || `<div class="srs-mon-banner circuit-ok" style="margin-top:8px;">Sin DTCs registrados en SRS.</div>`;

    out.innerHTML = `
      <div style="font-size:12px;color:var(--muted);margin-bottom:6px;">Central SRS en CAN <code>${res.tx} / ${res.rx}</code> · Sesión: <code>${res.session_used}</code> · Máscara 19 02: <code>${res.availability_mask || "—"}</code></div>
      <table class="did-table">
        <thead><tr><th>DID</th><th>Parámetro Central SRS</th><th>Valor</th></tr></thead>
        <tbody>${infoRows || "<tr><td colspan='3'>El módulo no devolvió DIDs F1xx estándar</td></tr>"}</tbody>
      </table>
      ${supHtml}
      ${dtcBlocks}
    `;
  } catch (err) {
    alert(err.message);
  } finally {
    $("btnDeepSrs").disabled = false;
    $("btnDeepSrs").textContent = "Inspección Profunda SRS";
  }
});

$("btnExportSrsReport").addEventListener("click", async () => {
  if (!lastDeepSrsReport) {
    await $("btnDeepSrs").click();
  }
  const r = lastDeepSrsReport;
  if (!r || !r.reachable) {
    alert("Conecta el scanner y ejecuta primero la Inspección Profunda SRS.");
    return;
  }
  const sup = r.supported_info || {};
  const lines = [
    "================================================================",
    "CONSTANCIA TÉCNICA FORENSE SRS / AIRBAG — NISSAN KICKS 2022 MT",
    "================================================================",
    `Fecha y hora captura: ${r.timestamp || new Date().toLocaleString("es-AR")}`,
    `VIN Vehículo (OBD): ${$("infoVin").textContent}`,
    `Módulo SRS CAN: TX ${r.tx} / RX ${r.rx} (Sesión ${r.session_used || "10 03"})`,
    `Máscara de Estado (19 02 / 19 0A): ${r.availability_mask || sup.availability_mask_hex || "—"}`,
    "",
    "--- IDENTIFICACIÓN DE CENTRAL SRS (UDS 0x22 F1xx) ---",
    ...(r.ecu_info || []).map((i) => `${i.did} | ${i.label}: ${i.value} (hex: ${i.hex})`),
    "",
    "--- CÓDIGOS DE FALLA DETECTADOS (UDS 0x19) ---",
    ...(r.dtcs || []).flatMap((d) => [
      `Código: ${d.code}`,
      `Descripción: ${d.description}`,
      `Estado: ${d.status_text} (${d.status_hex})`,
      `Trama cruda 19 04 (Snapshot): ${d.snapshot_raw || "No disponible"}`,
      `Trama cruda 19 06 (Extended Data): ${d.extended_raw || "No disponible"}`,
      "",
    ]),
    "--- EVIDENCIA CRUDA ADICIONAL (19 02 / 19 0A / 19 03) ---",
    `Raw 19 02: ${r.raw_dtc || "—"}`,
    `Raw 19 0A: ${r.raw_19_0a || "—"}`,
    `Raw 19 03: ${r.raw_19_03 || "—"}`,
    "",
    "--- SOLICITUD TÉCNICA PARA CONCESIONARIO / TALLER OFICIAL ---",
    "1. Dejar constancia escrita del código B0010(13) y de su reincidencia tras la intervención anterior.",
    "2. Entregar copia de la orden de reparación previa (qué pieza/conector se intervino).",
    "3. Diagnosticar circuito del airbag frontal del acompañante (Etapa 1): conector amarillo detrás de la guantera, retención de pines y traba CPA, arnés hasta central SRS bajo procedimiento de seguridad Nissan (batería desconectada >= 3-10 min).",
    "4. Aislar falla con simulador calibrado (~2.0-2.2 Ohm) si corresponde (nunca medir con multímetro directo sobre el inflador).",
    "5. Borrar código solo después de reparar la causa física y verificar en múltiples ciclos de contacto + prueba de ruta.",
  ];
  const blob = new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `constancia_forense_srs_kicks_${Date.now()}.txt`;
  a.click();
});

$("btnExportSrsJson").addEventListener("click", async () => {
  try {
    const data = await api("/api/nissan/srs/export?fmt=json");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `srs_capture_${Date.now()}.json`;
    a.click();
  } catch (err) {
    alert(err.message);
  }
});

$("btnExportSrsCsv").addEventListener("click", async () => {
  try {
    const res = await fetch("/api/nissan/srs/export?fmt=csv");
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Error exportando CSV");
    }
    const text = await res.text();
    const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `srs_capture_${Date.now()}.csv`;
    a.click();
  } catch (err) {
    alert(err.message);
  }
});

function loadLast1906To(inputId) {
  if (!lastDeepSrsReport || !lastDeepSrsReport.dtcs || !lastDeepSrsReport.dtcs.length) {
    alert("Ejecuta primero 'Inspección Profunda SRS'.");
    return;
  }
  const extRaw = lastDeepSrsReport.dtcs[0].extended_raw || lastDeepSrsReport.dtcs[0].snapshot_raw || "";
  $(inputId).value = extRaw;
}

$("btnSaveDiffA").addEventListener("click", () => loadLast1906To("diffHexA"));
$("btnSaveDiffB").addEventListener("click", () => loadLast1906To("diffHexB"));

$("btnRunDiff").addEventListener("click", async () => {
  const hexA = $("diffHexA").value.trim();
  const hexB = $("diffHexB").value.trim();
  if (!hexA || !hexB) {
    alert("Ingresa ambas cadenas hexadecimales (A y B).");
    return;
  }
  try {
    const res = await api("/api/nissan/srs/diff", {
      method: "POST",
      body: JSON.stringify({ hex_a: hexA, hex_b: hexB }),
    });
    const out = $("diffOutput");
    out.classList.remove("hidden");
    const rows = (res.rows || [])
      .map(
        (r) => `<tr style="${r.changed ? "background:rgba(245,158,11,0.14);" : ""}">
          <td>${r.offset}</td>
          <td><code>${r.hex_a}</code></td>
          <td><code>${r.hex_b}</code></td>
          <td>${r.dec_a ?? "—"} → ${r.dec_b ?? "—"}</td>
          <td><b>${r.delta !== null ? (r.delta > 0 ? "+" + r.delta : r.delta) : "—"}</b></td>
          <td><code>${r.xor_hex}</code> (${(r.changed_bits || []).join(", ") || "sin cambios"})</td>
        </tr>`
      )
      .join("");
    out.innerHTML = `
      <p style="margin-top:10px;font-size:12.5px;color:var(--muted);">Longitudes: A=${res.len_a}B, B=${res.len_b}B · Offsets modificados: <b>${res.changed_count}</b></p>
      <table class="did-table">
        <thead><tr><th>Offset</th><th>Hex A</th><th>Hex B</th><th>Decimal</th><th>Delta</th><th>XOR / Bits</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  } catch (err) {
    alert(err.message);
  }
});

// --- Service & Resets ---
$("btnClearMil").addEventListener("click", async () => {
  if (!confirm("¿Confirmas borrar los códigos de Motor (Check Engine Modo 04)?")) return;
  try {
    const res = await api("/api/obd/clear", { method: "POST" });
    $("resClearMil").textContent = `${res.message}\nRespuesta cruda: ${res.raw || "—"}`;
  } catch (err) {
    $("resClearMil").textContent = `Error: ${err.message}`;
  }
});

$("btnClearSrs").addEventListener("click", async () => {
  if (!$("chkSrsSafetyAck").checked) {
    alert("Marca primero la casilla de confirmación de seguridad física SRS en la pestaña 'Módulos y Airbag'.");
    return;
  }
  if (
    !confirm(
      "¿Intentar borrar códigos del módulo Airbag / SRS?\n\n¡ATENCIÓN! Esto también borrará el Freeze Frame (19 04) y contadores (19 06). Asegúrate de haber exportado la Constancia Técnica antes."
    )
  )
    return;
  try {
    const params = new URLSearchParams({ confirm_srs_clear: "true" });
    if (srsTargetTx && srsTargetRx) {
      params.set("tx", srsTargetTx);
      params.set("rx", srsTargetRx);
    }
    const res = await api(`/api/nissan/modules/SRS/clear?${params.toString()}`, { method: "POST" });
    $("resClearSrs").textContent = `${res.message}\nRespuesta cruda: ${res.raw || "—"}`;
  } catch (err) {
    $("resClearSrs").textContent = `Error: ${err.message}`;
  }
});

document.querySelectorAll(".btn-clear-mod").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const mod = btn.dataset.mod;
    if (!confirm(`¿Intentar borrar códigos del módulo ${mod}?`)) return;
    try {
      const res = await api(`/api/nissan/modules/${mod}/clear`, { method: "POST" });
      $("resClearMod").textContent = `[${mod}] ${res.message}\nRaw: ${res.raw || "—"}`;
    } catch (err) {
      $("resClearMod").textContent = `Error: ${err.message}`;
    }
  });
});

// --- Raw Console ---
function appendConsole(line) {
  const box = $("consoleLog");
  box.textContent += line + "\n";
  box.scrollTop = box.scrollHeight;
}

async function runConsoleCommand(cmd) {
  appendConsole(`> ${cmd}`);
  try {
    const res = await api("/api/raw", {
      method: "POST",
      body: JSON.stringify({
        command: cmd,
        advanced_unlock: $("chkAdvancedConsole") ? $("chkAdvancedConsole").checked : false,
      }),
    });
    appendConsole(res.response || "(sin respuesta)");
  } catch (err) {
    appendConsole(`ERROR: ${err.message}`);
  }
}

$("consoleForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const cmd = $("consoleInput").value.trim();
  if (!cmd) return;
  $("consoleInput").value = "";
  await runConsoleCommand(cmd);
});

document.querySelectorAll(".btn-qcmd").forEach((btn) => {
  btn.addEventListener("click", () => runConsoleCommand(btn.dataset.cmd));
});

// Init on load
api("/api/nissan/can/profile")
  .then((p) => {
    if (p && p.srs_tx && p.srs_rx) {
      srsTargetTx = p.srs_tx;
      srsTargetRx = p.srs_rx;
    }
  })
  .catch(() => {});

api("/api/status").then((s) => {
  updateStatusUI(s);
  if (s.connected) startTelemetryWS();
});
