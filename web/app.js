const fmt1 = (v) => (Number.isFinite(v) ? v.toFixed(1) : "-");
const fmt2 = (v) => (Number.isFinite(v) ? v.toFixed(2) : "-");

const ids = {
  status: document.getElementById("statusLine"),
  packets: document.getElementById("packets"),
  bytes: document.getElementById("bytes"),
  uptime: document.getElementById("uptime"),
  lastRx: document.getElementById("lastRx"),
  lastSource: document.getElementById("lastSource"),
  lastKind: document.getElementById("lastKind"),
  metricsGrid: document.getElementById("metricsGrid"),
  kinds: document.getElementById("kinds"),
  preview: document.getElementById("preview"),
  query: document.getElementById("query"),
  reloadBtn: document.getElementById("reloadBtn"),
  keyHint: document.getElementById("keyHint"),
  keysColumns: document.getElementById("keysColumns"),
  recentBody: document.getElementById("recentBody"),
  lastPayload: document.getElementById("lastPayload"),
  trend: document.getElementById("trend"),
};

let inFlight = false;
let lastKeySignature = "";
let lastKeyQuery = "";

function secondsText(v) {
  if (!Number.isFinite(v)) {
    return "-";
  }
  if (v < 1) {
    return `${(v * 1000).toFixed(0)} ms`;
  }
  return `${v.toFixed(1)} s`;
}

function renderMetrics(metrics) {
  const rows = [
    ["Aircraft", metrics.aircraft || "-"],
    ["IAS [kt]", fmt1(Number(metrics.ias_kt))],
    ["TAS [kt]", fmt1(Number(metrics.tas_kt))],
    ["Mach", fmt2(Number(metrics.mach))],
    ["Pitch [deg]", fmt1(Number(metrics.pitch_deg))],
    ["Bank [deg]", fmt1(Number(metrics.bank_deg))],
    ["Yaw [deg]", fmt1(Number(metrics.yaw_deg))],
    ["AoA [deg]", fmt1(Number(metrics.aoa_deg))],
    ["Beta [deg]", fmt1(Number(metrics.beta_deg))],
    ["G", fmt2(Number(metrics.g_load))],
    ["ASL [m]", fmt1(Number(metrics.asl_m))],
    ["Fuel [lb]", fmt1(Number(metrics.fuel_total_lb))],
    ["RPM [%]", fmt1(Number(metrics.rpm_pct))],
    ["LOC norm", fmt2(Number(metrics.adi_loc_norm))],
    ["LOC PWM", fmt1(Number(metrics.adi_loc_pwm_raw))],
    ["GS norm", fmt2(Number(metrics.adi_gs_norm))],
    ["GS PWM", fmt1(Number(metrics.adi_gs_pwm_raw))],
    ["Gear", metrics.gear_state || "UNKNOWN"],
    ["Version", fmt1(Number(metrics.version_num))],
  ];

  ids.metricsGrid.innerHTML = "";
  for (const [name, value] of rows) {
    const div = document.createElement("div");
    div.className = "metric";
    div.innerHTML = `<div class="name">${name}</div><div class="v">${value}</div>`;
    ids.metricsGrid.appendChild(div);
  }
}

function renderKinds(kindCounts) {
  const sorted = Object.entries(kindCounts || {}).sort((a, b) => b[1] - a[1]);
  if (!sorted.length) {
    ids.kinds.textContent = "-";
    return;
  }
  const lines = sorted.map(([k, v]) => `${k.padEnd(20, " ")} : ${v}`);
  ids.kinds.textContent = lines.join("\n");
}

function renderKeys(snapshot, force = false) {
  const keys = snapshot.keys || [];
  ids.keyHint.textContent = `表示 ${keys.length} / 保持 ${snapshot.key_count} keys`;
  const query = ids.query.value.trim();
  const signature = keys.map((row) => row.key).join("\n");
  if (!force && signature === lastKeySignature && query === lastKeyQuery) {
    return;
  }

  const mid = Math.ceil(keys.length / 2);
  const left = keys.slice(0, mid);
  const right = keys.slice(mid);

  const mkColumnHtml = (rows) =>
    rows
      .map(
        (row) => `
          <div class="key-item">
            <div class="key-name">${escapeHtml(row.key)}</div>
            <div class="key-value">${escapeHtml(row.value)}</div>
            <div class="key-meta">${escapeHtml(row.kind)}</div>
          </div>
        `,
      )
      .join("");

  ids.keysColumns.innerHTML = `
    <div class="keys-col">${mkColumnHtml(left)}</div>
    <div class="keys-col">${mkColumnHtml(right)}</div>
  `;

  lastKeySignature = signature;
  lastKeyQuery = query;
}

function renderRecent(snapshot) {
  const packets = snapshot.recent_packets || [];
  ids.recentBody.innerHTML = "";
  for (const pkt of packets.slice(0, 25)) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(pkt.kind || "-")}</td>
      <td>${pkt.bytes || 0}</td>
      <td>${escapeHtml(pkt.source || "-")}</td>
      <td>${escapeHtml(pkt.preview || "")}</td>
    `;
    ids.recentBody.appendChild(tr);
  }
}

function drawTrend(snapshot) {
  const canvas = ids.trend;
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  const history = snapshot.history || [];
  if (!history.length) {
    ctx.fillStyle = "#6a7f99";
    ctx.fillText("No history", 12, 22);
    return;
  }

  const seriesDefs = [
    { key: "ias_kt", color: "#1462ff", label: "IAS" },
    { key: "asl_m", color: "#00a66f", label: "ASL" },
    { key: "g_load", color: "#d87000", label: "G" },
    { key: "rpm_pct", color: "#d33f49", label: "RPM" },
  ];

  let minT = -60;
  let maxT = 0;
  for (const p of history) {
    const t = Number(p.t_sec);
    if (Number.isFinite(t)) {
      minT = Math.min(minT, t);
      maxT = Math.max(maxT, t);
    }
  }
  if (maxT - minT < 1e-6) {
    minT -= 1;
    maxT += 1;
  }

  let minV = Infinity;
  let maxV = -Infinity;
  for (const p of history) {
    for (const def of seriesDefs) {
      const v = Number(p[def.key]);
      if (Number.isFinite(v)) {
        minV = Math.min(minV, v);
        maxV = Math.max(maxV, v);
      }
    }
  }
  if (!Number.isFinite(minV) || !Number.isFinite(maxV)) {
    minV = -1;
    maxV = 1;
  }
  if (Math.abs(maxV - minV) < 1e-9) {
    minV -= 1;
    maxV += 1;
  }

  const padL = 58;
  const padR = 10;
  const padT = 12;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  ctx.strokeStyle = "#d5dfeb";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i += 1) {
    const y = padT + (plotH * i) / 4;
    ctx.beginPath();
    ctx.moveTo(padL, y);
    ctx.lineTo(W - padR, y);
    ctx.stroke();
  }

  ctx.fillStyle = "#4b5a6e";
  ctx.font = "12px sans-serif";
  ctx.fillText(maxV.toFixed(1), 8, padT + 10);
  ctx.fillText(minV.toFixed(1), 8, padT + plotH);
  ctx.fillText(`${minT.toFixed(0)} s`, padL, H - 8);
  ctx.fillText(`${maxT.toFixed(0)} s`, W - 56, H - 8);

  const sx = (t) => padL + ((t - minT) / (maxT - minT)) * plotW;
  const sy = (v) => padT + (1 - (v - minV) / (maxV - minV)) * plotH;

  for (const def of seriesDefs) {
    ctx.strokeStyle = def.color;
    ctx.lineWidth = 1.7;
    ctx.beginPath();
    let started = false;
    for (const p of history) {
      const t = Number(p.t_sec);
      const v = Number(p[def.key]);
      if (!Number.isFinite(t) || !Number.isFinite(v)) {
        continue;
      }
      const x = sx(t);
      const y = sy(v);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else {
        ctx.lineTo(x, y);
      }
    }
    ctx.stroke();
  }

  let lx = padL;
  for (const def of seriesDefs) {
    ctx.fillStyle = def.color;
    ctx.fillRect(lx, 4, 11, 11);
    ctx.fillStyle = "#2a3542";
    ctx.fillText(def.label, lx + 14, 13);
    lx += 74;
  }
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function render(snapshot, forceKeyRender = false) {
  const st = snapshot.stats || {};
  ids.status.textContent = `更新: ${new Date().toLocaleTimeString()} / keys=${snapshot.key_count}`;
  ids.packets.textContent = st.packet_count ?? "-";
  ids.bytes.textContent = st.byte_count ?? "-";
  ids.uptime.textContent = secondsText(Number(st.uptime_sec));
  ids.lastRx.textContent = secondsText(Number(st.last_rx_age_sec));
  ids.lastSource.textContent = st.last_source || "-";
  ids.lastKind.textContent = st.last_kind || "-";

  renderMetrics(snapshot.latest_metrics || {});
  renderKinds(snapshot.kind_counts || {});
  renderKeys(snapshot, forceKeyRender);
  renderRecent(snapshot);
  ids.preview.textContent = snapshot.last_preview || "-";
  ids.lastPayload.textContent = JSON.stringify(snapshot.last_payload || {}, null, 2);
  drawTrend(snapshot);
}

async function fetchSnapshot(forceKeyRender = false) {
  if (inFlight) {
    return;
  }
  inFlight = true;
  try {
    const q = ids.query.value.trim();
    const res = await fetch(`/api/snapshot?q=${encodeURIComponent(q)}&limit=1800`, { cache: "no-store" });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const data = await res.json();
    render(data, forceKeyRender);
  } catch (err) {
    ids.status.textContent = `取得エラー: ${err}`;
  } finally {
    inFlight = false;
  }
}

ids.reloadBtn.addEventListener("click", () => {
  fetchSnapshot(true);
});

ids.query.addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") {
    fetchSnapshot(true);
  }
});

setInterval(() => fetchSnapshot(false), 1000);
fetchSnapshot(true);
