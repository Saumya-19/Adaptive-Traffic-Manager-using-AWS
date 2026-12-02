"use strict";
/*
  Dashboard for the Adaptive Traffic Manager.

  It only READS from the manager's API (backend/app.py) and displays the result.
  It never decides or changes anything: the Traffic Manager decides, AWS acts.

  API used:
    GET /api/history   the last 30 readings (to fill the charts when the page opens)
    GET /api/traffic   the latest reading (polled every few seconds)

  If your API runs somewhere else, change API_BASE below.
*/

const API_BASE = (typeof window !== "undefined" && window.API_BASE) || "http://127.0.0.1:5000";
const POLL_MS = 3000;        // how often to ask for the latest reading
const MAX_POINTS = 60;       // readings kept on the charts
const MAX_LOG = 100;         // rows kept in the action log
const NO_ACTION = "No action required";

const CHART_FALLBACKS = [    // tried in order if the first <script> tag in index.html did not load Chart.js
  "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js",
  "https://cdn.jsdelivr.net/npm/chart.js",
];

// Status bands drawn behind the pressure line: [from, to, colour, label]
const BANDS = [
  [0.00, 0.40, "rgba(21,128,61,0.13)",  "NORMAL"],
  [0.40, 0.65, "rgba(161,98,7,0.17)",   "ELEVATED"],
  [0.65, 0.85, "rgba(194,65,12,0.17)",  "HIGH"],
  [0.85, 1.00, "rgba(185,28,28,0.17)",  "CRITICAL"],
];

const $ = (id) => document.getElementById(id);

const state = {
  lastKey: null,
  lastMinute: -1,
  labels: [], pressure: [], healthy: [], total: [],
  log: [],
};
let pressureChart = null;
let serversChart = null;
let chartsAvailable = false;

/* ------------------------------------------------------------------ helpers */

function statusClass(status) {
  const s = String(status || "").toLowerCase();
  return ["normal", "elevated", "high", "critical"].includes(s) ? s : "";
}

function shortTime(r) {
  // live readings carry "2026-11-15 17:10:15" -> "17:10:15"; simulation readings carry "min 7"
  const t = String(r.time || "");
  const m = t.match(/(\d{2}:\d{2}:\d{2})$/);
  return m ? m[1] : (t || `min ${r.minute}`);
}

function num(x, digits = 1) {
  const n = Number(x);
  return Number.isFinite(n) ? n.toFixed(digits) : "–";
}

function resetSeries() {
  state.lastKey = null;
  state.lastMinute = -1;
  state.labels = []; state.pressure = []; state.healthy = []; state.total = [];
  state.log = [];
}

/* Takes one reading into the stored series. Returns true if it was new. */
function ingest(r) {
  if (typeof r.minute === "number" && r.minute < state.lastMinute) {
    resetSeries();                       // the simulation looped, or the manager was restarted
  }
  const key = `${r.time}|${r.minute}`;
  if (key === state.lastKey) return false;
  state.lastKey = key;
  state.lastMinute = typeof r.minute === "number" ? r.minute : state.lastMinute;

  state.labels.push(shortTime(r));
  state.pressure.push(Number(r.pressure));
  state.healthy.push(Number(r.instances));
  state.total.push(Number(r.instances) + Number(r.launching || 0));
  for (const k of ["labels", "pressure", "healthy", "total"]) {
    if (state[k].length > MAX_POINTS) state[k].shift();
  }

  if (r.action && r.action !== NO_ACTION) {
    state.log.unshift({
      time: shortTime(r), status: r.status, action: r.action,
      diagnosis: r.diagnosis, reason: r.reason,
    });
    if (state.log.length > MAX_LOG) state.log.pop();
  }
  return true;
}

/* ------------------------------------------------------------------ rendering */

function setLevel(card, level) {
  card.className = "card metric" + (level ? " " + level : "");
}

function renderLive(r) {
  // status banner
  const cls = statusClass(r.status);
  $("statusBanner").className = "banner " + cls;
  $("statusText").textContent = r.status || "–";
  $("pressureValue").textContent = num(r.pressure, 2);
  const subs = {
    NORMAL: "The site is comfortable. No extra capacity needed.",
    ELEVATED: "Load is building. The manager is watching closely.",
    HIGH: "The servers are under heavy load. The manager adds capacity.",
    CRITICAL: "The servers are overwhelmed. The manager acts urgently.",
  };
  $("statusSub").textContent = subs[r.status] || "";

  // metric cards
  $("valRps").textContent = num(r.requests_per_sec, 1);
  $("valCpu").textContent = num(r.cpu, 1) + " %";
  $("valLat").textContent = num(r.latency, 0) + " ms";
  $("valErr").textContent = num(r.error_rate, 2) + " %";
  $("valSrv").textContent = String(r.instances);
  $("capSrv").textContent = r.launching > 0 ? `+ ${r.launching} launching` : "all running servers";
  setLevel($("cardRps"), "");
  setLevel($("cardCpu"), r.cpu >= 85 ? "bad" : r.cpu >= 70 ? "warn" : "");
  setLevel($("cardLat"), r.latency >= 800 ? "bad" : r.latency >= 400 ? "warn" : "");
  setLevel($("cardErr"), r.error_rate >= 5 ? "bad" : r.error_rate >= 1 ? "warn" : "");
  setLevel($("cardSrv"), "");

  // decision
  $("decDiagnosis").textContent = r.diagnosis || "–";
  $("decAction").textContent = r.action || "–";
  $("decReason").textContent = r.reason || "–";

  // badges
  const live = r.mode === "live";
  $("modeBadge").textContent = live ? "mode: live AWS" : `mode: simulation (${r.scenario})`;
  $("modeBadge").className = "badge " + (live ? "badge-green" : "badge-grey");
  if (r.dry_run === true) {
    $("actionBadge").textContent = "dry run: decisions are not executed";
    $("actionBadge").className = "badge badge-amber";
  } else if (r.dry_run === false) {
    $("actionBadge").textContent = "live: actions are executed on AWS";
    $("actionBadge").className = "badge badge-red";
  } else {
    $("actionBadge").textContent = "simulation: no AWS involved";
    $("actionBadge").className = "badge badge-grey";
  }
  $("updated").textContent = "Last updated " + new Date().toLocaleTimeString();
}

function renderLog() {
  const body = $("logBody");
  body.textContent = "";
  if (state.log.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 5; td.className = "empty";
    td.textContent = "No actions yet. The manager acts only when pressure or a failure calls for it.";
    tr.appendChild(td); body.appendChild(tr);
    return;
  }
  for (const e of state.log) {
    const tr = document.createElement("tr");
    const cells = [
      ["time", e.time],
      ["", e.status],          // replaced by a coloured pill below
      ["action", e.action],
      ["", e.diagnosis],
      ["", e.reason],
    ];
    cells.forEach(([cls, text], i) => {
      const td = document.createElement("td");
      if (cls) td.className = cls;
      if (i === 1) {
        const pill = document.createElement("span");
        pill.className = "pill " + statusClass(e.status);
        pill.textContent = e.status;
        td.appendChild(pill);
      } else {
        td.textContent = text;          // textContent, never innerHTML: values come from the API
      }
      tr.appendChild(td);
    });
    body.appendChild(tr);
  }
}

function renderSeries() {
  if (chartsAvailable && pressureChart && serversChart) {
    pressureChart.data.labels = state.labels;
    pressureChart.data.datasets[0].data = state.pressure;
    pressureChart.update("none");
    serversChart.data.labels = state.labels;
    serversChart.data.datasets[0].data = state.healthy;
    serversChart.data.datasets[1].data = state.total;
    serversChart.update("none");
  }
  renderLog();
}

function setConn(ok, text) {
  const b = $("connBadge");
  b.textContent = ok ? "connected" : (text || "disconnected");
  b.className = "badge " + (ok ? "badge-green" : "badge-red");
}

/* ------------------------------------------------------------------ charts */

// Draws the four coloured status bands (with labels) behind the pressure line.
const bandsPlugin = {
  id: "statusBands",
  beforeDatasetsDraw(chart) {
    const { ctx, chartArea, scales } = chart;
    if (!chartArea || !scales.y) return;
    const { left, right } = chartArea;
    ctx.save();
    for (const [lo, hi, colour, label] of BANDS) {
      const yTop = scales.y.getPixelForValue(hi);
      const yBottom = scales.y.getPixelForValue(lo);
      ctx.fillStyle = colour;
      ctx.fillRect(left, yTop, right - left, yBottom - yTop);
      ctx.fillStyle = "rgba(15,23,42,0.55)";
      ctx.font = "600 10px system-ui, sans-serif";
      ctx.textAlign = "right";
      ctx.textBaseline = "top";
      ctx.fillText(label, right - 6, yTop + 4);
    }
    ctx.restore();
  },
};

function loadScript(url) {
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = url;
    s.onload = resolve;
    s.onerror = () => reject(new Error("could not load " + url));
    document.head.appendChild(s);
  });
}

async function ensureChartLib() {
  if (typeof Chart !== "undefined") return true;
  for (const url of CHART_FALLBACKS) {
    try { await loadScript(url); } catch (e) { /* try the next one */ }
    if (typeof Chart !== "undefined") return true;
  }
  return false;
}

function createCharts() {
  const common = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    interaction: { mode: "index", intersect: false },
    scales: { x: { ticks: { maxTicksLimit: 8, maxRotation: 0 }, grid: { display: false } } },
  };
  pressureChart = new Chart($("pressureChart"), {
    type: "line",
    data: {
      labels: [],
      datasets: [{
        label: "Pressure", data: [], borderColor: "#0f172a", borderWidth: 2.5,
        pointRadius: 2, pointBackgroundColor: "#0f172a", tension: 0.25, fill: false,
      }],
    },
    options: {
      ...common,
      scales: { ...common.scales, y: { min: 0, max: 1, ticks: { stepSize: 0.2 }, title: { display: true, text: "Pressure score" } } },
      plugins: { legend: { display: false } },
    },
    plugins: [bandsPlugin],
  });
  serversChart = new Chart($("serversChart"), {
    type: "line",
    data: {
      labels: [],
      datasets: [
        { label: "Healthy servers", data: [], borderColor: "#0f766e", borderWidth: 2.5, stepped: true, pointRadius: 0, fill: false },
        { label: "Including launching", data: [], borderColor: "#64748b", borderWidth: 2, borderDash: [6, 4], stepped: true, pointRadius: 0, fill: false },
      ],
    },
    options: {
      ...common,
      scales: { ...common.scales, y: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 }, title: { display: true, text: "Servers" } } },
      plugins: { legend: { position: "bottom", labels: { boxWidth: 18 } } },
    },
  });
}

/* ------------------------------------------------------------------ talking to the API */

async function getJSON(path) {
  const res = await fetch(API_BASE + path, { cache: "no-store" });
  let body = null;
  try { body = await res.json(); } catch (e) { /* not JSON */ }
  return { ok: res.ok, status: res.status, body };
}

async function loadHistory() {
  try {
    const { ok, body } = await getJSON("/api/history");
    if (ok && Array.isArray(body)) body.forEach(ingest);
  } catch (e) { /* the first poll will show the connection problem */ }
}

async function poll() {
  try {
    const { ok, status, body } = await getJSON("/api/traffic");
    if (!ok) {
      setConn(false, status === 503 ? "waiting for first reading" : "API error " + status);
      if (status === 503 && body && body.note) $("statusSub").textContent = body.note;
      return;
    }
    setConn(true);
    const isNew = ingest(body);
    renderLive(body);
    if (isNew) renderSeries();
  } catch (e) {
    setConn(false, "cannot reach the manager");
    $("statusSub").textContent = "Start the manager with: python app.py   (or: python app.py --live)";
  }
}

async function start() {
  chartsAvailable = await ensureChartLib();
  if (chartsAvailable) {
    createCharts();
  } else {
    $("pressureNote").textContent = "The chart library could not be loaded (check your internet connection). The rest of the dashboard still works.";
    $("serversNote").textContent = "";
  }
  await loadHistory();
  renderSeries();
  await poll();
  setInterval(poll, POLL_MS);
}

if (typeof module !== "undefined") {
  module.exports = { ingest, state, shortTime, statusClass, resetSeries, renderLive, renderLog, renderSeries, poll, start, loadHistory };
}
if (typeof window !== "undefined" && !window.__NO_AUTOSTART__) {
  start();
}
