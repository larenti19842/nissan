const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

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
    if (res.status === 502 && path !== "/api/status") {
      fetch("/api/status")
        .then((r) => r.json())
        .then(updateStatusUI)
        .catch(() => {});
    }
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
  if ($("infoVinSource")) {
    $("infoVinSource").textContent = status.vin_source === "manual" ? "[Local]" : status.vin_source === "ecm" ? "[ECM]" : "";
  }
  if (status.vehicle_profile) {
    renderVehicleProfile(status.vehicle_profile);
  }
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
  await stopSrsMonitor();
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

let telRecording = false;
let telLogRows = [];

function recordTelemetrySample(d) {
  if (!telRecording || !d || telLogRows.length >= 10000) return;
  telLogRows.push({
    timestamp: new Date().toISOString(),
    rpm: d.rpm ?? "",
    speed: d.speed ?? "",
    coolant_temp: d.coolant_temp ?? "",
    voltage: d.ecu_voltage ?? d.adapter_voltage ?? "",
    engine_load: d.engine_load ?? "",
    throttle_pos: d.throttle_pos ?? "",
    maf_gs: d.maf_gs ?? "",
    map_kpa: d.map_kpa ?? "",
    timing_advance: d.timing_advance ?? "",
    stft_b1: d.stft_b1 ?? "",
    ltft_b1: d.ltft_b1 ?? "",
    iat_temp: d.iat_temp ?? "",
  });
  if ($("telLogStatus")) {
    $("telLogStatus").textContent = `Grabando: ${telLogRows.length} muestras`;
  }
}

if ($("btnStartTelLog")) {
  $("btnStartTelLog").addEventListener("click", () => {
    telLogRows = [];
    telRecording = true;
    $("btnStartTelLog").classList.add("hidden");
    $("btnStopTelLog").classList.remove("hidden");
    $("telLogStatus").textContent = "Grabando: 0 muestras";
  });
}

if ($("btnStopTelLog")) {
  $("btnStopTelLog").addEventListener("click", () => {
    telRecording = false;
    $("btnStopTelLog").classList.add("hidden");
    $("btnStartTelLog").classList.remove("hidden");
    if (!telLogRows.length) {
      $("telLogStatus").textContent = "Sin muestras grabadas";
      return;
    }
    const headers = Object.keys(telLogRows[0]);
    const csv = [headers.join(","), ...telLogRows.map((r) => headers.map((h) => r[h]).join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `telemetria_kicks_${Date.now()}.csv`;
    a.click();
    $("telLogStatus").textContent = `CSV descargado (${telLogRows.length} filas)`;
  });
}

function renderTelemetry(d) {
  if (!d) return;
  recordTelemetrySample(d);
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
    refreshCanTopology();
    refreshScanHistory();
  } catch (err) {
    alert(err.message);
  } finally {
    $("btnRunAuto").disabled = false;
    $("btnRunAuto").textContent = "Ejecutar Diagnóstico Completo";
  }
});

if ($("btnCheckReadiness")) {
  $("btnCheckReadiness").addEventListener("click", async () => {
    $("btnCheckReadiness").disabled = true;
    $("btnCheckReadiness").textContent = "Consultando 01 01...";
    const out = $("readinessOutput");
    try {
      const r = await api("/api/obd/readiness");
      out.classList.remove("hidden");
      if (!r.ok) {
        out.innerHTML = `<div class="srs-mon-banner active-fault">Sin respuesta válida del ECM a <code>01 01</code> (${escapeHtml(r.raw || "NO DATA")}).</div>`;
        return;
      }
      const badge = r.vtv_ready
        ? `<span class="badge ok">APTO VTV / READY</span>`
        : `<span class="badge fault">PENDIENTE (${r.incomplete_count} incompleto(s)${r.mil_on ? " · MIL ON" : ""})</span>`;
      const rows = (r.monitors || [])
        .map(
          (m) =>
            `<tr><td>${escapeHtml(m.name)}</td><td><span class="badge ${m.ready ? "ok" : "fault"}">${m.ready ? "Completo (Ready)" : "Incompleto"}</span></td></tr>`
        )
        .join("");
      out.innerHTML = `
        <div style="display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin-bottom:8px;">
          ${badge}
          <span class="subtitle">MIL Check Engine: <b>${r.mil_on ? "ENCENDIDA" : "Apagada"}</b> · DTCs emisiones: <b>${r.dtc_count}</b> · Raw: <code>${escapeHtml(r.raw)}</code></span>
        </div>
        <table class="did-table">
          <thead><tr><th>Monitor Soportado (HR16DE)</th><th>Estado</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>`;
    } catch (err) {
      alert(err.message);
    } finally {
      $("btnCheckReadiness").disabled = false;
      $("btnCheckReadiness").textContent = "Consultar Monitores 01 01";
    }
  });
}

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
    refreshCanTopology();
    refreshScanHistory();
  } catch (err) {
    alert(err.message);
  } finally {
    $("btnScanModules").disabled = false;
    $("btnScanModules").textContent = "Escanear Todos los Módulos";
  }
});

// --- SRS Live Monitor (B0010-13 Sequential Poll + Timeline) ---
let srsMonActive = false;
let srsMonTimer = null;
let srsMonErrors = 0;
let srsTargetTx = null;
let srsTargetRx = null;
let srsTimeline = [];
let srsEvents = [];

function getWiggleSummary() {
  if (!srsTimeline.length) return null;
  let transitions = 0;
  for (let i = 1; i < srsTimeline.length; i++) {
    if (srsTimeline[i].testFailed !== srsTimeline[i - 1].testFailed) transitions++;
  }
  const anyFail = srsTimeline.some((p) => p.testFailed);
  const allFail = srsTimeline.every((p) => p.testFailed);
  let classification = "Circuito OK constante";
  if (transitions > 0) classification = `Intermitente (${transitions} transición/es)`;
  else if (allFail && anyFail) classification = "Activa constante (TestFailed = 1)";
  return {
    samples: srsTimeline.length,
    transitions,
    classification,
    events: srsEvents,
  };
}

function drawSrsTimeline() {
  const wrap = $("srsTimelineWrap");
  if (!srsTimeline.length) return;
  wrap.classList.remove("hidden");

  const sum = getWiggleSummary();
  const badge = $("srsClassificationBadge");
  badge.className = "badge " + (sum.transitions > 0 ? "fault" : sum.classification.includes("Activa") ? "fault" : "ok");
  badge.textContent = sum.classification;
  $("srsTimelineStats").textContent = `Muestras: ${sum.samples} · Eventos: ${sum.events.length}`;

  const canvas = $("srsTimelineChart");
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = "#1b2434";
  ctx.beginPath();
  ctx.moveTo(0, h * 0.25);
  ctx.lineTo(w, h * 0.25);
  ctx.moveTo(0, h * 0.75);
  ctx.lineTo(w, h * 0.75);
  ctx.stroke();

  const pts = srsTimeline.slice(-60);
  const offsetIdx = Math.max(0, srsTimeline.length - pts.length);
  if (pts.length > 0) {
    ctx.strokeStyle = "#ef4444";
    ctx.lineWidth = 3;
    ctx.beginPath();
    pts.forEach((p, i) => {
      const x = pts.length === 1 ? w / 2 : (i / (pts.length - 1)) * (w - 20) + 10;
      const y = p.testFailed ? h * 0.25 : h * 0.75;
      if (i === 0) ctx.moveTo(x, y);
      else {
        ctx.lineTo(x, pts[i - 1].testFailed ? h * 0.25 : h * 0.75);
        ctx.lineTo(x, y);
      }
      if (p.event) {
        ctx.fillStyle = "#38bdf8";
        ctx.fillRect(x - 1, 5, 2, h - 10);
      }
    });
    ctx.stroke();
  }

  ctx.fillStyle = "#8b9bb4";
  ctx.font = "11px Segoe UI";
  ctx.fillText("1 = Falla ACTIVA (TestFailed)", 10, 16);
  ctx.fillText("0 = Circuito OK", 10, h - 8);
}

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

  const anyActive = (res.dtcs || []).some((d) => d.test_failed);
  srsTimeline.push({
    ts: new Date().toLocaleTimeString("es-AR"),
    testFailed: anyActive,
    rawStatus: (res.dtcs[0] && res.dtcs[0].status_hex) || "0x00",
    event: null,
  });
  drawSrsTimeline();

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

async function pollSrsMonitorLoop() {
  if (!srsMonActive) return;
  try {
    const qs = srsTargetTx && srsTargetRx ? `?tx=${srsTargetTx}&rx=${srsTargetRx}` : "";
    const res = await api(`/api/nissan/srs/monitor${qs}`);
    srsMonErrors = 0;
    renderSrsMonitorState(res);
  } catch (err) {
    srsMonErrors++;
    if (srsMonErrors >= 3) {
      $("srsMonStatus").className = "srs-mon-banner active-fault";
      $("srsMonStatus").textContent = `Monitor SRS detenido tras 3 errores consecutivos: ${err.message}`;
      await stopSrsMonitor();
      return;
    }
  }
  if (srsMonActive) {
    srsMonTimer = setTimeout(pollSrsMonitorLoop, 1200);
  }
}

async function stopSrsMonitor() {
  srsMonActive = false;
  if (srsMonTimer) {
    clearTimeout(srsMonTimer);
    srsMonTimer = null;
  }
  $("btnStartSrsMon").classList.remove("hidden");
  $("btnStopSrsMon").classList.add("hidden");
  try {
    await api("/api/telemetry/pause", { method: "POST", body: JSON.stringify({ paused: false }) });
  } catch (_) {}
}

$("btnStartSrsMon").addEventListener("click", async () => {
  if (!$("chkSrsSafetyAck").checked) {
    alert("Debes confirmar el aviso de seguridad física SRS (casilla roja arriba) antes de iniciar el Monitor SRS.");
    return;
  }
  srsTimeline = [];
  srsEvents = [];
  srsMonErrors = 0;
  srsMonActive = true;
  $("btnStartSrsMon").classList.add("hidden");
  $("btnStopSrsMon").classList.remove("hidden");
  try {
    await api("/api/telemetry/pause", { method: "POST", body: JSON.stringify({ paused: true }) });
  } catch (_) {}
  await pollSrsMonitorLoop();
});

$("btnStopSrsMon").addEventListener("click", async () => {
  await stopSrsMonitor();
  $("srsMonStatus").className = "srs-mon-banner idle";
  $("srsMonStatus").textContent = "Monitor SRS detenido (telemetría OBD-II reanudada).";
});

document.querySelectorAll(".btn-srs-event").forEach((btn) => {
  btn.addEventListener("click", () => {
    const label = btn.dataset.ev;
    const last = srsTimeline[srsTimeline.length - 1];
    const tf = last ? last.testFailed : null;
    if (last) last.event = label;
    srsEvents.push({ ts: new Date().toLocaleTimeString("es-AR"), label, test_failed: tf });
    drawSrsTimeline();
  });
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
      const dbg = Array.isArray(res.debug_attempts) && res.debug_attempts.length
        ? `<pre style="margin-top:8px;font-size:11px;white-space:pre-wrap;background:var(--surface-2);padding:8px;border-radius:6px;border:1px solid var(--border);">${escapeHtml(JSON.stringify(res.debug_attempts, null, 2))}</pre>`
        : "";
      out.innerHTML = `<div class="srs-mon-banner active-fault">${escapeHtml(res.warning)}</div>${dbg}`;
      return;
    }

    srsTargetTx = res.tx;
    srsTargetRx = res.rx;

    const infoRows = (res.ecu_info || [])
      .map((i) => `<tr><td><code>${i.did}</code></td><td>${i.label}</td><td><strong>${i.value}</strong></td></tr>`)
      .join("");

    const sup = res.supported_info || {};
    const cnt = res.dtc_count_info || {};
    const supHtml = (sup.availability_mask_hex || cnt.availability_mask_hex)
      ? `<div style="margin-top:10px;font-size:12px;color:var(--muted);background:var(--surface-2);padding:10px;border-radius:8px;border:1px solid var(--border);">
          ${cnt.availability_mask_hex ? `<div><b>19 01 FF — Conteo de DTCs en SRS:</b> <b>${cnt.dtc_count}</b> · Máscara: <code>${cnt.availability_mask_hex}</code> (Formato: <code>${cnt.dtc_format_hex}</code>)</div>` : ""}
          ${sup.availability_mask_hex ? `<div><b>19 0A — Máscara de bits soportados:</b> <code>${sup.availability_mask_hex}</code> (${(sup.supported_status_bits || []).join(", ")})</div>` : ""}
          ${sup.availability_mask_hex ? `<div><b>DTCs soportados en SRS:</b> ${sup.supported_dtc_count ?? "—"} · <b>B0011 (Etapa 2) presente en tabla:</b> ${(sup.b0011_entries || []).length ? sup.b0011_entries.map((x) => `${x.code} (${x.status_hex})`).join(", ") : "No reportado"}</div>` : ""}
          <div><b>19 03 — Índice Snapshots:</b> ${(res.snapshot_index || []).length ? res.snapshot_index.map((s) => `${s.code} (Rec ${s.record_num})`).join(", ") : "Sin registros"}</div>
         </div>`
      : "";

    const dtcBlocks = (res.dtcs || [])
      .map((d) => {
        const ext = (d.extended_records || [])
          .map((e) => `Registro ${e.record}: hex <code>${e.hex}</code> (bytes dec: <b>${(e.bytes_dec || []).join(", ")}</b>)`)
          .join("<br/>") || "Sin datos extendidos (19 06 no soportado o vacío)";
        const snap = (d.snapshot_records || [])
          .map(
            (s) =>
              `Rec ${s.record_num || "—"} (DIDs: ${s.num_dids ?? "—"}, primer DID: <code>${s.first_did_hint || "—"}</code>): <code>${s.raw_hex}</code>` +
              (s.did_1000_note ? `<div style="color:var(--blue);margin-top:2px;">${escapeHtml(s.did_1000_note)}</div>` : "")
          )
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

    const warnHtml = res.warning
      ? `<div class="srs-mon-banner active-fault" style="margin-bottom:8px;">${escapeHtml(res.warning)}</div>`
      : "";

    out.innerHTML = `
      ${warnHtml}
      <div style="font-size:12px;color:var(--muted);margin-bottom:6px;">Central SRS en CAN <code>${res.tx} / ${res.rx}</code> · Sesión: <code>${res.session_used}</code> · Máscara 19 02: <code>${res.availability_mask || "—"}</code></div>
      <table class="did-table">
        <thead><tr><th>DID</th><th>Parámetro Central SRS</th><th>Valor</th></tr></thead>
        <tbody>${infoRows || "<tr><td colspan='3'>El módulo no devolvió DIDs F1xx estándar</td></tr>"}</tbody>
      </table>
      ${supHtml}
      ${dtcBlocks}
    `;
    refreshCanTopology();
    refreshScanHistory();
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
  try {
    const res = await fetch("/api/nissan/srs/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ wiggle_summary: getWiggleSummary() }),
    });
    if (!res.ok) throw new Error("Error generando constancia");
    const txt = await res.text();
    const blob = new Blob([txt], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `constancia_forense_srs_kicks_${Date.now()}.txt`;
    a.click();
  } catch (err) {
    alert(err.message);
  }
});

function openPrintablePdfReport() {
  window.open("/api/report/full-html?autoprint=1", "_blank");
}
if ($("btnExportSrsPdf")) {
  $("btnExportSrsPdf").addEventListener("click", openPrintablePdfReport);
}
if ($("btnPrintFullPdfTop")) {
  $("btnPrintFullPdfTop").addEventListener("click", openPrintablePdfReport);
}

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

if ($("chkSrsSafetyAck") && $("chkSrsSafetyAckService")) {
  $("chkSrsSafetyAck").addEventListener("change", () => {
    $("chkSrsSafetyAckService").checked = $("chkSrsSafetyAck").checked;
  });
  $("chkSrsSafetyAckService").addEventListener("change", () => {
    $("chkSrsSafetyAck").checked = $("chkSrsSafetyAckService").checked;
  });
}

$("btnClearSrs").addEventListener("click", async () => {
  const acked =
    ($("chkSrsSafetyAck") && $("chkSrsSafetyAck").checked) ||
    ($("chkSrsSafetyAckService") && $("chkSrsSafetyAckService").checked);
  if (!acked) {
    $("resClearSrs").textContent = "Marca primero la casilla de confirmación de seguridad SRS de arriba.";
    return;
  }
  if (
    !confirm(
      "¿Intentar borrar códigos del módulo Airbag / SRS?\n\n¡ATENCIÓN! Esto también borrará el Freeze Frame (19 04) y contadores (19 06). Asegúrate de haber exportado la Constancia Técnica antes."
    )
  )
    return;
  $("btnClearSrs").disabled = true;
  $("btnClearSrs").textContent = "Enviando 14 FF FF FF al SRS...";
  $("resClearSrs").textContent = "Pausando telemetría y enviando 14 FF FF FF al SRS...";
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
  } finally {
    $("btnClearSrs").disabled = false;
    $("btnClearSrs").textContent = "Intentar Borrar SRS / Airbag";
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

// --- Local Vehicle Profile (Kicks 1.6 Advance MT) ---
function renderVehicleProfile(prof) {
  if (!prof) return;
  if ($("infoVehicle")) {
    $("infoVehicle").textContent = `${prof.model} (P15 · Brasil · HR16DE)`;
  }
  if ($("infoPlateKm")) {
    const plate = prof.plate || "Sin patente";
    const km = prof.odometer_km !== null && prof.odometer_km !== undefined ? `${Number(prof.odometer_km).toLocaleString("es-AR")} km` : "— km";
    $("infoPlateKm").textContent = `${plate} · ${km}`;
  }
  if ($("vpVin") && document.activeElement !== $("vpVin")) $("vpVin").value = prof.vin_chassis || "";
  if ($("vpPlate") && document.activeElement !== $("vpPlate")) $("vpPlate").value = prof.plate || "";
  if ($("vpOdometer") && document.activeElement !== $("vpOdometer")) {
    $("vpOdometer").value = prof.odometer_km !== null && prof.odometer_km !== undefined ? prof.odometer_km : "";
  }
  if ($("vpNotes") && document.activeElement !== $("vpNotes")) $("vpNotes").value = prof.service_notes || "";
}

if ($("btnToggleVehicleProfile")) {
  $("btnToggleVehicleProfile").addEventListener("click", () => {
    $("vehicleProfilePanel").classList.toggle("hidden");
  });
}
if ($("btnCloseVehicleProfile")) {
  $("btnCloseVehicleProfile").addEventListener("click", () => {
    $("vehicleProfilePanel").classList.add("hidden");
  });
}
if ($("vehicleProfileForm")) {
  $("vehicleProfileForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const kmRaw = $("vpOdometer").value.trim();
    const payload = {
      vin_chassis: $("vpVin").value.trim(),
      plate: $("vpPlate").value.trim(),
      odometer_km: kmRaw === "" ? null : parseInt(kmRaw, 10),
      service_notes: $("vpNotes").value.trim(),
    };
    try {
      const saved = await api("/api/vehicle/profile", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      renderVehicleProfile(saved);
      const status = await api("/api/status");
      updateStatusUI(status);
      $("vpSaveMsg").textContent = "Perfil guardado";
      setTimeout(() => {
        if ($("vpSaveMsg")) $("vpSaveMsg").textContent = "";
      }, 2500);
    } catch (err) {
      alert(err.message);
    }
  });
}

// --- CAN Bus Topology SVG ---
let lastTopologyData = null;

function renderTopologyNodeDetail(node) {
  const detail = $("topologyDetail");
  if (!detail || !node) return;
  detail.classList.remove("hidden");
  const statusLabel =
    node.status === "ok"
      ? "OK (0 DTCs)"
      : node.status === "active"
        ? `Falla ACTIVA (${node.active_dtc_count} / ${node.dtc_count} DTC)`
        : node.status === "historic"
          ? `Falla HISTÓRICA (${node.dtc_count} DTC)`
          : "Sin respuesta / No escaneado";
  const dtcList = (node.dtcs || [])
    .map((d) => `<div class="dtc-item"><strong>${escapeHtml(d.code)}</strong> — ${escapeHtml(d.description)} <div style="font-size:11px;color:var(--muted);">${escapeHtml(d.status_text || "")}</div></div>`)
    .join("");
  detail.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
      <strong>${escapeHtml(node.name)} (TX <code>${escapeHtml(node.tx)}</code> · RX <code>${escapeHtml(node.rx)}</code>)</strong>
      <span class="badge ${node.status === "ok" ? "ok" : node.status === "offline" ? "offline" : "fault"}">${escapeHtml(statusLabel)}</span>
    </div>
    <div style="font-size:12px;color:var(--muted);margin-bottom:6px;">${escapeHtml(node.notes || "")}</div>
    ${node.warning ? `<div style="font-size:12px;color:var(--warn);margin-bottom:6px;">${escapeHtml(node.warning)}</div>` : ""}
    ${dtcList || `<div style="font-size:12px;color:var(--muted);">Sin DTCs registrados para este módulo en el último barrido.</div>`}
  `;
}

async function refreshCanTopology() {
  if (!$("canTopologySvg")) return;
  try {
    const topo = await api("/api/nissan/topology");
    lastTopologyData = topo;
    const byId = {};
    (topo.nodes || []).forEach((n) => {
      byId[n.id] = n;
    });
    document.querySelectorAll("#canTopologySvg .topo-node").forEach((g) => {
      const id = g.dataset.modId;
      const node = byId[id];
      g.classList.remove("status-ok", "status-historic", "status-active", "status-offline");
      if (!node) {
        g.classList.add("status-offline");
        return;
      }
      g.classList.add(`status-${node.status}`);
      const st = g.querySelector(".topo-state");
      if (st) {
        if (node.status === "ok") st.textContent = "OK · 0 DTCs";
        else if (node.status === "active") st.textContent = `ACTIVA (${node.dtc_count} DTC)`;
        else if (node.status === "historic") st.textContent = `HISTÓRICA (${node.dtc_count} DTC)`;
        else st.textContent = "Sin respuesta";
      }
    });
  } catch (_) {}
}

document.querySelectorAll("#canTopologySvg .topo-node").forEach((g) => {
  g.addEventListener("click", () => {
    document.querySelectorAll("#canTopologySvg .topo-node").forEach((n) => n.classList.remove("selected"));
    g.classList.add("selected");
    const id = g.dataset.modId;
    const node = lastTopologyData && (lastTopologyData.nodes || []).find((n) => n.id === id);
    if (node) renderTopologyNodeDetail(node);
  });
});

if ($("btnRefreshTopology")) {
  $("btnRefreshTopology").addEventListener("click", () => refreshCanTopology());
}

// --- Read-Only Multi-Provider AI Copilot ---
let aiProfilesMeta = {};
let aiImageDataUrl = null;

function applyAiConfigToUI(cfg) {
  if (!cfg) return;
  aiProfilesMeta = cfg.profiles || aiProfilesMeta;
  if ($("aiProvider")) $("aiProvider").value = cfg.provider || "gemini";
  if ($("aiBaseUrl")) $("aiBaseUrl").value = cfg.base_url || "";
  if ($("aiModel")) $("aiModel").value = cfg.model || "";
  if ($("aiApiKey")) $("aiApiKey").value = "";
  if ($("aiKeyMaskedHint")) {
    $("aiKeyMaskedHint").textContent = cfg.api_key_masked ? `(guardada: ${cfg.api_key_masked})` : "";
  }
  const badge = $("aiKeyStatusBadge");
  if (badge) {
    badge.classList.remove("ok", "offline");
    if (cfg.has_api_key) {
      badge.classList.add("ok");
      badge.textContent = cfg.provider === "ollama" ? "Ollama Offline Listo" : "Clave Configurada";
    } else {
      badge.classList.add("offline");
      badge.textContent = "Falta API Key";
    }
  }
}

async function loadAiConfig() {
  if (!$("aiProvider")) return;
  try {
    const cfg = await api("/api/ai/config");
    applyAiConfigToUI(cfg);
  } catch (_) {}
}

if ($("aiProvider")) {
  $("aiProvider").addEventListener("change", () => {
    const prov = $("aiProvider").value;
    const p = aiProfilesMeta[prov];
    if (p) {
      $("aiBaseUrl").value = p.base_url || "";
      $("aiModel").value = p.default_model || "";
    }
  });
}

if ($("aiConfigForm")) {
  $("aiConfigForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      provider: $("aiProvider").value,
      base_url: $("aiBaseUrl").value.trim(),
      model: $("aiModel").value.trim(),
    };
    const keyVal = $("aiApiKey").value.trim();
    if (keyVal) payload.api_key = keyVal;
    try {
      const saved = await api("/api/ai/config", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      applyAiConfigToUI(saved);
      $("aiConfigMsg").textContent = "Configuración guardada localmente";
      setTimeout(() => {
        if ($("aiConfigMsg")) $("aiConfigMsg").textContent = "";
      }, 2500);
    } catch (err) {
      alert(err.message);
    }
  });
}

if ($("btnListOllama")) {
  $("btnListOllama").addEventListener("click", async () => {
    $("btnListOllama").disabled = true;
    $("aiConfigMsg").textContent = "Consultando Ollama...";
    try {
      const base = encodeURIComponent($("aiBaseUrl").value.trim() || "http://localhost:11434");
      const res = await api(`/api/ai/ollama/models?base_url=${base}`);
      const sel = $("ollamaModelsSelect");
      const models = res.models || [];
      if (!models.length) {
        sel.classList.add("hidden");
        $("aiConfigMsg").textContent = "Ollama respondió sin modelos instalados.";
        return;
      }
      sel.innerHTML = models.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`).join("");
      sel.classList.remove("hidden");
      $("aiModel").value = models[0];
      $("aiConfigMsg").textContent = `${models.length} modelo(s) Ollama detectado(s).`;
    } catch (err) {
      $("aiConfigMsg").textContent = err.message;
    } finally {
      $("btnListOllama").disabled = false;
    }
  });
}

if ($("ollamaModelsSelect")) {
  $("ollamaModelsSelect").addEventListener("change", () => {
    if ($("ollamaModelsSelect").value) {
      $("aiModel").value = $("ollamaModelsSelect").value;
    }
  });
}

if ($("aiImageInput")) {
  $("aiImageInput").addEventListener("change", () => {
    const file = $("aiImageInput").files && $("aiImageInput").files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      aiImageDataUrl = String(reader.result || "");
      $("aiImagePreview").src = aiImageDataUrl;
      $("aiImagePreview").classList.remove("hidden");
      $("btnClearAiImage").classList.remove("hidden");
    };
    reader.readAsDataURL(file);
  });
}

if ($("btnClearAiImage")) {
  $("btnClearAiImage").addEventListener("click", () => {
    aiImageDataUrl = null;
    if ($("aiImageInput")) $("aiImageInput").value = "";
    $("aiImagePreview").src = "";
    $("aiImagePreview").classList.add("hidden");
    $("btnClearAiImage").classList.add("hidden");
  });
}

document.querySelectorAll(".btn-ai-quick").forEach((btn) => {
  btn.addEventListener("click", () => {
    if ($("aiQuestion")) $("aiQuestion").value = btn.dataset.q || "";
  });
});

if ($("btnAskCopilot")) {
  $("btnAskCopilot").addEventListener("click", async () => {
    const q = ($("aiQuestion").value || "").trim();
    if (!q) {
      alert("Escribe una consulta para el Copiloto IA.");
      return;
    }
    const box = $("aiResponseBox");
    $("btnAskCopilot").disabled = true;
    $("aiAskStatus").textContent = "Consultando Copiloto IA (Read-Only)...";
    box.classList.remove("hidden", "error");
    try {
      const res = await api("/api/ai/analyze", {
        method: "POST",
        body: JSON.stringify({
          question: q,
          include_last_srs: $("chkAiCtxSrs") ? $("chkAiCtxSrs").checked : true,
          include_last_modules: $("chkAiCtxModules") ? $("chkAiCtxModules").checked : true,
          include_telemetry: $("chkAiCtxTelemetry") ? $("chkAiCtxTelemetry").checked : true,
          image_data_url: aiImageDataUrl,
        }),
      });
      if (!res.ok) {
        box.classList.add("error");
        box.innerHTML = escapeHtml(res.error || "No se pudo obtener respuesta del Copiloto IA.");
      } else {
        const header = `<div style="font-size:11.5px;color:var(--blue);margin-bottom:8px;">Proveedor: <b>${escapeHtml(res.provider)}</b> · Modelo: <code>${escapeHtml(res.model)}</code> · SOLO LECTURA</div>`;
        box.innerHTML = header + escapeHtml(res.answer || "");
      }
    } catch (err) {
      box.classList.add("error");
      box.innerHTML = escapeHtml(err.message);
    } finally {
      $("btnAskCopilot").disabled = false;
      $("aiAskStatus").textContent = "";
    }
  });
}

// --- Scan History Viewer (SQLite) ---
async function loadHistoryCaptureToDiff(scanId, targetInputId) {
  try {
    const item = await api(`/api/history/scans/${scanId}`);
    const dtcs = (item.payload && item.payload.dtcs) || [];
    const hex = dtcs.length ? dtcs[0].snapshot_raw || dtcs[0].extended_raw || "" : "";
    if (!hex) {
      alert("Esta captura SRS no tiene trama 19 04 ni 19 06 almacenada.");
      return;
    }
    $(targetInputId).value = hex;
  } catch (err) {
    alert(err.message);
  }
}
window.loadHistoryCaptureToDiff = loadHistoryCaptureToDiff;

async function renameScanHistoryItem(scanId, currentSummary) {
  const next = prompt("Nueva etiqueta / nota para esta captura:", currentSummary || "");
  if (next === null) return;
  try {
    await api(`/api/history/scans/${scanId}`, {
      method: "PATCH",
      body: JSON.stringify({ summary: next }),
    });
    refreshScanHistory();
  } catch (err) {
    alert(err.message);
  }
}
window.renameScanHistoryItem = renameScanHistoryItem;

async function deleteScanHistoryItem(scanId) {
  if (!confirm(`¿Eliminar permanentemente la captura #${scanId} del historial local?`)) return;
  try {
    await api(`/api/history/scans/${scanId}`, { method: "DELETE" });
    refreshScanHistory();
  } catch (err) {
    alert(err.message);
  }
}
window.deleteScanHistoryItem = deleteScanHistoryItem;

async function refreshScanHistory() {
  const host = $("scanHistoryList");
  if (!host) return;
  try {
    const res = await api("/api/history/scans?limit=15");
    const scans = res.scans || [];
    if (!scans.length) {
      host.innerHTML = `<div class="subtitle">Sin capturas guardadas todavía.</div>`;
      return;
    }
    const rows = scans
      .map((s) => {
        const diffBtns =
          s.kind === "srs_deep"
            ? `<button class="btn btn-ghost btn-sm" type="button" onclick="loadHistoryCaptureToDiff(${s.id}, 'diffHexA')">Diff A</button>
               <button class="btn btn-ghost btn-sm" type="button" onclick="loadHistoryCaptureToDiff(${s.id}, 'diffHexB')">Diff B</button>`
            : "";
        const editBtn = `<button class="btn btn-ghost btn-sm" type="button" onclick="renameScanHistoryItem(${s.id}, ${JSON.stringify(s.summary || "").replace(/"/g, "&quot;")})">Etiquetar</button>`;
        const delBtn = `<button class="btn btn-ghost btn-sm" type="button" onclick="deleteScanHistoryItem(${s.id})">Borrar</button>`;
        return `<tr>
          <td>#${s.id}</td>
          <td>${escapeHtml(s.created_at)}</td>
          <td><code>${escapeHtml(s.kind)}</code></td>
          <td>${escapeHtml(s.summary)}</td>
          <td style="white-space:nowrap;">${diffBtns} ${editBtn} ${delBtn}</td>
        </tr>`;
      })
      .join("");
    host.innerHTML = `
      <table class="did-table">
        <thead><tr><th>ID</th><th>Fecha</th><th>Tipo</th><th>Resumen</th><th>Acciones</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  } catch (_) {}
}

if ($("btnRefreshHistory")) {
  $("btnRefreshHistory").addEventListener("click", () => refreshScanHistory());
}

// Init on load
loadAiConfig();
refreshCanTopology();
refreshScanHistory();
api("/api/vehicle/profile")
  .then((p) => renderVehicleProfile(p))
  .catch(() => {});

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
