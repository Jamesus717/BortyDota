// DotaWPA Lab: reads the pipeline's output files through server.py and draws them.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const api = async (path, opts) => {
  const res = await fetch(path, opts);
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || res.statusText);
  return body;
};
const pct = (v, d = 1) => (v == null || isNaN(v) ? "–" : `${(v * 100).toFixed(d)}%`);
const signedPts = (v, d = 1) => (v == null || isNaN(v) ? "–" : `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(d)} pts`);
const num = (v, d = 3) => (v == null || isNaN(v) ? "–" : Number(v).toFixed(d));
const int = (v) => (v == null ? "–" : Number(v).toLocaleString());
const ago = (t) => {
  if (!t) return "not run yet";
  const s = Date.now() / 1000 - t;
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------- theme + chart defaults ----------
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const alpha = (hex, a) => {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
};

function applyChartDefaults() {
  Chart.defaults.font.family = 'system-ui, -apple-system, "Segoe UI", sans-serif';
  Chart.defaults.font.size = 12;
  Chart.defaults.color = css("--muted");
  Chart.defaults.borderColor = css("--grid");
  Chart.defaults.plugins.legend.labels.boxWidth = 10;
  Chart.defaults.plugins.legend.labels.boxHeight = 10;
  Chart.defaults.plugins.legend.labels.color = css("--ink-2");
  Chart.defaults.plugins.tooltip.backgroundColor = css("--ink");
  Chart.defaults.plugins.tooltip.titleColor = css("--surface");
  Chart.defaults.plugins.tooltip.bodyColor = css("--surface");
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 8;
  Chart.defaults.plugins.tooltip.displayColors = false;
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.animation.duration = 250;
}

try {
  const saved = localStorage.getItem("wpa-theme");
  if (saved) document.documentElement.dataset.theme = saved;
} catch (_) { /* storage blocked: follow the OS */ }

$("#theme").addEventListener("click", () => {
  const dark = document.documentElement.dataset.theme
    ? document.documentElement.dataset.theme === "dark"
    : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("wpa-theme", document.documentElement.dataset.theme); } catch (_) {}
  redrawAll();
});

const charts = {};
function draw(id, config) {
  charts[id]?.destroy();
  const canvas = document.getElementById(id);
  const box = canvas.parentElement;
  $(".empty", box)?.remove();
  canvas.style.display = "";
  charts[id] = new Chart(canvas, config);
}
function emptyChart(id, message) {
  charts[id]?.destroy();
  delete charts[id];
  const canvas = document.getElementById(id);
  canvas.style.display = "none";
  const box = canvas.parentElement;
  let el = $(".empty", box);
  if (!el) { el = document.createElement("div"); el.className = "empty"; box.appendChild(el); }
  el.textContent = message;
}
const axis = (title, extra = {}) => ({
  title: { display: !!title, text: title, color: css("--muted") },
  grid: { color: css("--grid") },
  border: { color: css("--axis") },
  ticks: { color: css("--muted") },
  ...extra,
});

// Draws 95% interval whiskers for bar datasets that carry `ci: [[lo, hi], ...]`.
const whiskers = {
  id: "whiskers",
  afterDatasetsDraw(chart) {
    const { ctx } = chart;
    chart.data.datasets.forEach((ds, i) => {
      if (!ds.ci) return;
      const meta = chart.getDatasetMeta(i);
      const horizontal = chart.options.indexAxis === "y";
      const scale = horizontal ? chart.scales.x : chart.scales.y;
      ctx.save();
      ctx.strokeStyle = css("--ink-2");
      ctx.lineWidth = 1.5;
      meta.data.forEach((bar, j) => {
        const ci = ds.ci[j];
        if (!ci || ci[0] == null || ci[1] == null) return;
        const a = scale.getPixelForValue(ci[0]);
        const b = scale.getPixelForValue(ci[1]);
        const c = horizontal ? bar.y : bar.x;
        ctx.beginPath();
        if (horizontal) {
          ctx.moveTo(a, c); ctx.lineTo(b, c);
          ctx.moveTo(a, c - 4); ctx.lineTo(a, c + 4);
          ctx.moveTo(b, c - 4); ctx.lineTo(b, c + 4);
        } else {
          ctx.moveTo(c, a); ctx.lineTo(c, b);
          ctx.moveTo(c - 4, a); ctx.lineTo(c + 4, a);
          ctx.moveTo(c - 4, b); ctx.lineTo(c + 4, b);
        }
        ctx.stroke();
      });
      ctx.restore();
    });
  },
};

// ---------- tabs ----------
$$(".tabs button").forEach((btn) =>
  btn.addEventListener("click", () => {
    $$(".tabs button").forEach((b) => b.setAttribute("aria-selected", b === btn));
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${btn.dataset.tab}`));
    try { localStorage.setItem("wpa-tab", btn.dataset.tab); } catch (_) {}
    loadTab(btn.dataset.tab);
  })
);
function loadTab(tab) {
  if (tab === "pipeline") loadOverview();
  if (tab === "model") loadModel();
  if (tab === "items") loadItems();
}
const activeTab = () => $(".tabs button[aria-selected='true']").dataset.tab;
function redrawAll() { applyChartDefaults(); loadTab(activeTab()); }

// ---------- pipeline ----------
let overviewData = null;

function tile(label, value, note = "") {
  return `<div class="tile"><div class="label">${esc(label)}</div><div class="value">${value}</div><div class="note">${esc(note)}</div></div>`;
}

async function loadOverview() {
  overviewData = await api("/api/overview");
  const o = overviewData;
  const reasons = o.manifest_reasons || {};
  const total = Object.values(reasons).reduce((a, b) => a + b, 0);
  const usage = o.api_usage || {};
  $("#tiles").innerHTML = [
    tile("Matches downloaded", int(o.artifacts.matches.count), `${int(total)} checked by the filter`),
    tile("Accepted", int(reasons.accepted || 0), total ? `${pct((reasons.accepted || 0) / total, 0)} of checked` : ""),
    tile("Snapshot rows", int(o.snapshot_rows), "one per match-minute"),
    tile("API calls this month", int(usage.requests), o.has_api_key ? "keyed: $0.01 per 100 calls" : "local count"),
    o.has_api_key
      ? tile("API key", "Set", "from .env · up to 3,000 calls/min")
      : tile("Free calls left today", int(o.free_calls_left_today),
          o.free_calls_checked_at ? `of 3,000/day · checked ${ago(Date.parse(o.free_calls_checked_at) / 1000)}` : "run a pull to check"),
  ].join("");

  $$(".dot[data-art]").forEach((d) => d.classList.toggle("ok", !!o.artifacts[d.dataset.art]?.exists));
  $$(".when[data-art]").forEach((w) => (w.textContent = ago(o.artifacts[w.dataset.art]?.modified)));

  const entries = Object.entries(reasons).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return emptyChart("chart-reasons", "No matches pulled yet.");
  draw("chart-reasons", {
    type: "bar",
    data: {
      labels: entries.map(([k]) => k.replaceAll("_", " ")),
      datasets: [{
        data: entries.map(([, v]) => v),
        backgroundColor: entries.map(([k]) => (k === "accepted" ? css("--good") : css("--series-1"))),
        borderRadius: 4, borderSkipped: "start", barThickness: 14,
      }],
    },
    options: {
      indexAxis: "y",
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => `${int(c.raw)} matches (${pct(c.raw / total, 0)})` } } },
      scales: { x: axis("matches", { beginAtZero: true }), y: axis("", { grid: { display: false } }) },
    },
  });
}

function stepParams(el) {
  const params = {};
  $$("input, select", el).forEach((i) => (params[i.name] = i.value));
  return params;
}

async function runStep(step, params) {
  try {
    await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ step, params }) });
    logLines = 0;
    $("#log").textContent = "";
    pollJob();
  } catch (e) {
    alert(e.message);
  }
}
$$(".step .run").forEach((b) => b.addEventListener("click", () => {
  const step = b.closest(".step");
  runStep(step.dataset.step, stepParams(step));
}));
$$(".run-all").forEach((b) => b.addEventListener("click", () => {
  // Sequences take the options shown on their own step cards.
  const params = {};
  $$(".step", b.previousElementSibling).forEach((s) => Object.assign(params, stepParams(s)));
  runStep(b.dataset.seq, params);
}));
$("#stop").addEventListener("click", () => api("/api/stop", { method: "POST" }));

let logLines = 0;
let polling = false;
async function pollJob() {
  if (polling) return;
  polling = true;
  try {
    for (;;) {
      const job = await api(`/api/job?since=${logLines}`);
      const log = $("#log");
      if (job.lines.length) {
        const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
        log.textContent += (log.textContent ? "\n" : "") + job.lines.join("\n");
        logLines = job.line_count;
        if (atBottom) log.scrollTop = log.scrollHeight;
      }
      const running = job.status === "running";
      const status = $("#job-status");
      status.className = `pill ${job.status}`;
      status.textContent = running ? `running · ${job.current?.replaceAll("_", " ")}` : job.status;
      $("#stop").disabled = !running;
      $$(".run, .run-all").forEach((b) => (b.disabled = running));
      $$(".step").forEach((s) => s.classList.toggle("running", running && s.dataset.step === job.current));
      const bar = $(".bar");
      if (running && job.steps.length) {
        const done = job.steps.indexOf(job.current);
        const within = job.progress != null ? job.progress / 100 : null;
        bar.classList.toggle("indeterminate", within == null && job.steps.length === 1);
        $("#job-bar").style.width = `${((done + (within ?? 0.5)) / job.steps.length) * 100}%`;
      } else {
        bar.classList.remove("indeterminate");
        $("#job-bar").style.width = job.status === "done" ? "100%" : "0";
      }
      if (!running) break;
      await new Promise((r) => setTimeout(r, 1000));
    }
  } finally {
    polling = false;
    loadOverview();
  }
}

// ---------- model ----------
const MODEL_LABELS = {
  logistic_baseline: "Logistic baseline",
  lightgbm_raw: "LightGBM (raw)",
  lightgbm_calibrated_global: "LightGBM calibrated",
  lightgbm_calibrated_time_bucket: "LightGBM calibrated per 10 min",
  crossfit: "Cross-fit, all matches",
};
const METRICS = [
  ["log_loss", "Log loss", (v) => num(v)],
  ["brier_score", "Brier", (v) => num(v)],
  ["accuracy", "Accuracy", (v) => pct(v)],
  ["roc_auc", "ROC AUC", (v) => num(v)],
  ["ece_20", "ECE", (v) => num(v)],
];
let metricsCache = {};

async function loadModel() {
  const file = $("#model-file").value;
  const [{ data: m }, { data: audit }, slopes] = await Promise.all([
    api(`/api/json/${file}`), api("/api/json/model_audit"), api("/api/calibrators"),
  ]);
  metricsCache = m;
  if (!m) {
    $("#model-tiles").innerHTML = "";
    $("#model-table").innerHTML = "";
    emptyChart("chart-acc", "No model yet. Run “Train model” on the Pipeline tab.");
    emptyChart("chart-logloss", "No model yet.");
  } else {
    const variants = Object.keys(m.metrics || {});
    const sel = $("#model-variant");
    const keep = sel.value;
    sel.innerHTML = variants.map((v) => `<option value="${v}">${esc(MODEL_LABELS[v] || v)}</option>`).join("");
    sel.value = variants.includes(keep) ? keep : variants.includes("lightgbm_calibrated_global") ? "lightgbm_calibrated_global" : variants[0];
    renderModel();
  }
  renderAudit(audit, slopes[file === "metrics" ? "model" : "wpa_model"]);
}

function renderModel() {
  const m = metricsCache;
  if (!m) return;
  const variant = $("#model-variant").value;
  const balanced = $("#balanced").checked;
  const headline = (balanced ? m.match_balanced_metrics : m.metrics)?.[variant] || {};
  const split = m.split_matches || {};
  const count = (k) => (Array.isArray(split[k]) ? split[k].length : split[k]);
  $("#model-tiles").innerHTML = [
    tile("Accuracy", pct(headline.accuracy), "test matches"),
    tile("Log loss", num(headline.log_loss), "lower is better"),
    tile("Calibration error", num(headline.ece_20), "ECE, lower is better"),
    tile("ROC AUC", num(headline.roc_auc), "0.5 = coin flip"),
    tile("Matches", `${int(count("train"))} / ${int(count("calibration"))} / ${int(count("test"))}`, "train / calibrate / test"),
  ].join("");

  // Per-minute charts: one model, two separate charts (never a dual axis).
  const byMinute = (balanced ? m.match_balanced_metrics_by_minute : m.metrics_by_minute)?.[variant] || [];
  const minutes = byMinute.map((r) => r.minute);
  const lineDs = (key) => [{
    label: MODEL_LABELS[variant] || variant,
    data: byMinute.map((r) => r[key]),
    borderColor: css("--series-1"), backgroundColor: css("--series-1"),
    borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, tension: 0.25,
  }];
  const minuteTooltip = (fmt) => ({
    mode: "index", intersect: false,
    callbacks: {
      title: (items) => `Minute ${items[0].label}`,
      label: (c) => fmt(c.raw),
      afterLabel: (c) => `${int(byMinute[c.dataIndex].matches)} matches`,
    },
  });
  if (!byMinute.length) {
    emptyChart("chart-acc", "No per-minute metrics in this file.");
    emptyChart("chart-logloss", "No per-minute metrics in this file.");
  } else {
    draw("chart-acc", {
      type: "line", data: { labels: minutes, datasets: lineDs("accuracy") },
      options: {
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: minuteTooltip((v) => `Accuracy ${pct(v)}`) },
        scales: { x: axis("game minute"), y: axis("accuracy", { suggestedMin: 0.5, suggestedMax: 1, ticks: { callback: (v) => pct(v, 0), color: css("--muted") } }) },
      },
    });
    draw("chart-logloss", {
      type: "line", data: { labels: minutes, datasets: lineDs("log_loss") },
      options: {
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: minuteTooltip((v) => `Log loss ${num(v)}`) },
        scales: { x: axis("game minute"), y: axis("log loss", { beginAtZero: true }) },
      },
    });
  }

  // Comparison table across variants, with bootstrap intervals when present.
  const source = balanced ? m.match_balanced_metrics : m.metrics;
  const ci = m.match_bootstrap_95_ci || {};
  const rows = Object.entries(source || {}).map(([v, vals]) => {
    const cells = METRICS.map(([k, , f]) => {
      const range = ci[v]?.[k];
      const r = Array.isArray(range) && range[0] != null ? `<div class="ci">${f(range[0])}–${f(range[1])}</div>` : "";
      return `<td>${f(vals?.[k])}${r}</td>`;
    }).join("");
    return `<tr><td>${esc(MODEL_LABELS[v] || v)}</td>${cells}</tr>`;
  });
  $("#model-table").innerHTML = `<thead><tr><th>Model</th>${METRICS.map(([, l]) => `<th>${l}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody>`;
}

// A calibrator with slope <= 0 turns high raw win % into low: it flips predictions.
function slopeCheck(slopes) {
  if (!slopes) return null;
  if (slopes.error) return ["Calibration never flips predictions", false, slopes.error];
  const bad = Object.entries(slopes).filter(([, v]) => !(v > 0));
  return ["Calibration never flips predictions", !bad.length,
    bad.length ? `flips ${bad.map(([k]) => k).join(", ")}` : `${Object.keys(slopes).length} calibrators`];
}

function renderAudit(audit, slopes) {
  const list = $("#audit-list");
  const slope = slopeCheck(slopes);
  if (!audit) {
    list.innerHTML = (slope ? auditItem(slope) : "") + `<li class="empty">No audit yet. Run “Audit model”.</li>`;
    return;
  }
  const inv = audit.invariants || {};
  const shuffle = audit.label_shuffle || {};
  const checks = [
    ["No match in two splits", inv.split_overlap === false, inv.split_overlap],
    ["Test set is all newer games", inv.future_test_cutoff_respected === true, inv.future_test_cutoff_respected],
    ["No duplicate snapshots", inv.duplicate_snapshot_rows === 0, inv.duplicate_snapshot_rows],
    ["Labels consistent within a match", inv.inconsistent_match_labels === 0, inv.inconsistent_match_labels],
    ["No result-like features", Array.isArray(inv.forbidden_features) && !inv.forbidden_features.length, (inv.forbidden_features || []).join(", ") || "none"],
    ["No future inventory used", inv.negative_inventory_ages === 0, inv.negative_inventory_ages],
    ["Buildings never come back", inv.structural_monotonicity_violations === 0, inv.structural_monotonicity_violations],
    ["Shuffled labels ≈ coin flip", shuffle.mean_roc_auc != null && Math.abs(shuffle.mean_roc_auc - 0.5) <= 0.05, shuffle.mean_roc_auc != null ? `AUC ${num(shuffle.mean_roc_auc)}` : "–"],
  ];
  if (slope) checks.push(slope);
  list.innerHTML = checks.map(auditItem).join("");
}
const auditItem = ([label, ok, val]) =>
  `<li class="${ok ? "pass" : "fail"}"><span class="icon">${ok ? "✓" : "✗"}</span><span>${esc(label)}</span><span class="val">${ok ? "pass" : "check"} · ${esc(val)}</span></li>`;
$("#model-file").addEventListener("change", loadModel);
$("#model-variant").addEventListener("change", renderModel);
$("#balanced").addEventListener("change", renderModel);

// ---------- items ----------
let results = null;
let scored = [];
let heroes = {};
let tableSort = { key: "match_balanced_delta_w", dir: -1 };

async function loadItems() {
  const [{ data }, s, h, cfg] = await Promise.all([api("/api/json/results"), api("/api/scored"), api("/api/heroes"), api("/api/config")]);
  results = data;
  scored = s.rows || [];
  heroes = h;
  const heroSel = $("#hero");
  const keep = heroSel.value;
  const ids = [...new Set((results?.by_hero || []).map((r) => String(r.hero_id)))];
  ids.sort((a, b) => (heroes[a] || a).localeCompare(heroes[b] || b));
  // The Phase 1 focus heroes (config/phase1.json) go first.
  const focusNames = new Set(cfg.focus_heroes || []);
  const focus = ids.filter((id) => focusNames.has(heroes[id]));
  const rest = ids.filter((id) => !focusNames.has(heroes[id]));
  const opt = (id) => `<option value="${id}">${esc(heroes[id] || `Hero ${id}`)}</option>`;
  heroSel.innerHTML = `<option value="">All heroes</option>`
    + (focus.length ? `<optgroup label="Focus heroes">${focus.map(opt).join("")}</optgroup>` : "")
    + `<optgroup label="Other heroes">${rest.map(opt).join("")}</optgroup>`;
  heroSel.value = ids.includes(keep) ? keep : "";
  renderItems();
}

function currentRecords() {
  if (!results) return [];
  const hero = $("#hero").value;
  let recs = hero ? results.by_hero.filter((r) => String(r.hero_id) === hero) : results.overall;
  if ($("#supported-only").checked) recs = recs.filter((r) => r.supported);
  return recs;
}
const dwOf = (r) => r.match_balanced_delta_w ?? r.mean_delta_w;

function renderItems() {
  if (!results) {
    $("#items-meta").textContent = "";
    ["chart-dw", "chart-scatter", "chart-ctx"].forEach((id) => emptyChart(id, "No results yet. Run the WPA steps on the Pipeline tab."));
    renderCalibration();
    renderHistogram();
    $("#items-table").innerHTML = "";
    return;
  }
  const recs = currentRecords();
  $("#items-meta").textContent = `${int(results.action_count)} buys · ${int(results.match_count)} matches · “enough buys” = ${int(results.minimum_actions)}+`;

  // Ranking: best and worst N, diverging colour by sign, exploratory rows faded.
  const sorted = [...recs].sort((a, b) => dwOf(b) - dwOf(a));
  const n = Number($("#top-n").value);
  const shown = sorted.length > n * 2 ? [...sorted.slice(0, n), ...sorted.slice(-n)] : sorted;
  if (!shown.length) emptyChart("chart-dw", "No items match these filters.");
  else {
    const pos = css("--series-1"), neg = css("--neg");
    draw("chart-dw", {
      type: "bar",
      data: {
        labels: shown.map((r) => r.item_name || r.item_key),
        datasets: [{
          data: shown.map(dwOf),
          ci: shown.map((r) => r.delta_w_bootstrap_95_ci),
          backgroundColor: shown.map((r) => alpha(dwOf(r) >= 0 ? pos : neg, r.supported ? 1 : 0.4)),
          borderRadius: 4, borderSkipped: "start", barThickness: 12,
        }],
      },
      plugins: [whiskers],
      options: {
        indexAxis: "y",
        onClick: (_, els) => { if (els[0]) { $("#ctx-item").value = shown[els[0].index].item_key; renderContext(); } },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: {
            title: (i) => i[0].label,
            label: (c) => {
              const r = shown[c.dataIndex];
              const ci = r.delta_w_bootstrap_95_ci || [];
              return [`ΔW ${signedPts(dwOf(r), 2)}`, ci[0] != null ? `95% range ${signedPts(ci[0], 1)} to ${signedPts(ci[1], 1)}` : "",
                `Win rate ${pct(r.win_rate)}`, `${int(r.sample_size)} buys in ${int(r.match_count)} matches`, r.supported ? "" : "Exploratory: too few buys"].filter(Boolean);
            },
          } },
        },
        scales: {
          x: axis("ΔW (win % points)", { ticks: { callback: (v) => `${(v * 100).toFixed(1)}`, color: css("--muted") } }),
          y: axis("", { grid: { display: false }, ticks: { autoSkip: false, color: css("--ink-2") } }),
        },
      },
    });
  }

  // Win rate vs ΔW: the "why win rate lies" chart. One series, so no legend.
  if (!recs.length) emptyChart("chart-scatter", "No items match these filters.");
  else draw("chart-scatter", {
    type: "scatter",
    data: { datasets: [{
      data: recs.map((r) => ({ x: r.win_rate, y: dwOf(r), r })),
      backgroundColor: recs.map((r) => alpha(css("--series-1"), r.supported ? 0.9 : 0.35)),
      borderColor: css("--surface"), borderWidth: 2,
      pointRadius: recs.map((r) => Math.max(4, Math.min(12, Math.sqrt(r.sample_size)))), pointHoverRadius: 9,
    }] },
    options: {
      plugins: { legend: { display: false }, tooltip: { callbacks: {
        title: (i) => i[0].raw.r.item_name || i[0].raw.r.item_key,
        label: (c) => [`Win rate ${pct(c.raw.x)}`, `ΔW ${signedPts(c.raw.y, 2)}`, `${int(c.raw.r.sample_size)} buys`],
      } } },
      scales: {
        x: axis("raw win rate", { ticks: { callback: (v) => pct(v, 0), color: css("--muted") } }),
        y: axis("ΔW (win % points)", { ticks: { callback: (v) => (v * 100).toFixed(1), color: css("--muted") } }),
      },
    },
  });

  // Context item picker follows the current list.
  const ctxSel = $("#ctx-item");
  const keep = ctxSel.value;
  ctxSel.innerHTML = sorted.map((r) => `<option value="${esc(r.item_key)}">${esc(r.item_name || r.item_key)}</option>`).join("");
  if (sorted.some((r) => r.item_key === keep)) ctxSel.value = keep;
  renderContext();
  renderCalibration();
  renderHistogram();
  renderTable(recs);
}

function renderContext() {
  if (!results) return;
  const hero = $("#hero").value;
  const item = $("#ctx-item").value;
  const order = ["0-10m", "10-20m", "20-30m", "30m+", "losing", "even", "favored"];
  const label = { losing: "when losing", even: "when even", favored: "when ahead" };
  const recs = (results.by_context || []).filter((r) =>
    r.item_key === item && (hero ? String(r.hero_id) === hero : true));
  // With "All heroes", pool hero rows by buy-weighted average.
  const pooled = {};
  recs.forEach((r) => {
    const p = (pooled[r.context_value] ||= { sum: 0, n: 0, supported: false });
    p.sum += r.mean_delta_w * r.sample_size;
    p.n += r.sample_size;
    p.ci = hero ? r.delta_w_bootstrap_95_ci : null;
    p.supported ||= r.supported;
  });
  const keys = order.filter((k) => pooled[k]);
  if (!keys.length) return emptyChart("chart-ctx", "No context rows for this item.");
  const vals = keys.map((k) => pooled[k].sum / pooled[k].n);
  draw("chart-ctx", {
    type: "bar",
    data: { labels: keys.map((k) => label[k] || k), datasets: [{
      data: vals, ci: keys.map((k) => pooled[k].ci),
      backgroundColor: vals.map((v, i) => alpha(v >= 0 ? css("--series-1") : css("--neg"), pooled[keys[i]].supported ? 1 : 0.4)),
      borderRadius: 4, borderSkipped: "start", maxBarThickness: 36,
    }] },
    plugins: [whiskers],
    options: {
      plugins: { legend: { display: false }, tooltip: { callbacks: {
        label: (c) => [`ΔW ${signedPts(c.raw, 2)}`, `${int(pooled[keys[c.dataIndex]].n)} buys`],
      } } },
      scales: {
        x: axis("", { grid: { display: false } }),
        y: axis("ΔW (win % points)", { ticks: { callback: (v) => (v * 100).toFixed(1), color: css("--muted") } }),
      },
    },
  });
}

function filteredScored() {
  const hero = $("#hero").value;
  return hero ? scored.filter((r) => String(r.hero_id) === hero) : scored;
}

function renderCalibration() {
  const rows = filteredScored().filter((r) => r.p_team_start !== "" && r.p_team_start != null);
  if (rows.length < 20) return emptyChart("chart-calib", "Needs scored buys. Run “Score ΔW”.");
  const bins = Array.from({ length: 10 }, () => ({ p: 0, w: 0, n: 0 }));
  rows.forEach((r) => {
    const p = Number(r.p_team_start);
    const b = bins[Math.min(9, Math.floor(p * 10))];
    b.p += p; b.w += r.buyer_win; b.n += 1;
  });
  const pts = bins.filter((b) => b.n).map((b) => ({ x: b.p / b.n, y: b.w / b.n, n: b.n }));
  draw("chart-calib", {
    type: "scatter",
    data: { datasets: [
      { label: "Perfect", type: "line", data: [{ x: 0, y: 0 }, { x: 1, y: 1 }], borderColor: css("--axis"), borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0 },
      { label: "Model", type: "line", data: pts, borderColor: css("--series-1"), backgroundColor: css("--series-1"),
        borderWidth: 2, pointRadius: pts.map((p) => Math.max(4, Math.min(10, Math.sqrt(p.n)))), pointBorderColor: css("--surface"), pointBorderWidth: 2 },
    ] },
    options: {
      plugins: {
        legend: { display: true, position: "bottom" },
        tooltip: { filter: (c) => c.datasetIndex === 1, callbacks: {
          label: (c) => [`Predicted ${pct(c.raw.x)}`, `Actually won ${pct(c.raw.y)}`, `${int(c.raw.n)} buys`],
        } },
      },
      scales: {
        x: axis("predicted win % at purchase", { min: 0, max: 1, ticks: { callback: (v) => pct(v, 0), color: css("--muted") } }),
        y: axis("actual win rate", { min: 0, max: 1, ticks: { callback: (v) => pct(v, 0), color: css("--muted") } }),
      },
    },
  });
}

function renderHistogram() {
  const vals = filteredScored().map((r) => Number(r.delta_w)).filter((v) => !isNaN(v));
  if (vals.length < 20) return emptyChart("chart-hist", "Needs scored buys. Run “Score ΔW”.");
  const width = 0.05; // 5 win % points per bin
  const lo = Math.max(-0.6, Math.floor(Math.min(...vals) / width) * width);
  const hi = Math.min(0.6, Math.ceil(Math.max(...vals) / width) * width);
  const n = Math.max(1, Math.round((hi - lo) / width));
  const counts = new Array(n).fill(0);
  vals.forEach((v) => counts[Math.min(n - 1, Math.max(0, Math.floor((v - lo) / width)))]++);
  const centers = counts.map((_, i) => lo + (i + 0.5) * width);
  draw("chart-hist", {
    type: "bar",
    data: { labels: centers.map((c) => (c * 100).toFixed(0)), datasets: [{
      data: counts,
      backgroundColor: centers.map((c) => (Math.abs(c) < width / 2 ? css("--neutral") : c > 0 ? css("--series-1") : css("--neg"))),
      borderRadius: 3, borderSkipped: "start", categoryPercentage: 1, barPercentage: 0.92,
    }] },
    options: {
      plugins: { legend: { display: false }, tooltip: { callbacks: {
        title: (i) => { const c = centers[i[0].dataIndex]; return `ΔW ${signedPts(c - width / 2, 0)} to ${signedPts(c + width / 2, 0)}`; },
        label: (c) => `${int(c.raw)} buys (${pct(c.raw / vals.length, 1)})`,
      } } },
      scales: { x: axis("ΔW per buy (win % points)", { grid: { display: false } }), y: axis("buys", { beginAtZero: true }) },
    },
  });
}

const TABLE_COLS = [
  ["item_name", "Item", (r) => esc(r.item_name || r.item_key)],
  ["match_balanced_delta_w", "ΔW", (r) => {
    const ci = r.delta_w_bootstrap_95_ci || [];
    return `${signedPts(dwOf(r), 2)}${ci[0] != null ? `<div class="ci">${signedPts(ci[0], 1)} to ${signedPts(ci[1], 1)}</div>` : ""}`;
  }],
  ["win_rate", "Win rate", (r) => pct(r.win_rate)],
  ["mean_initial_win_probability", "Win % at buy", (r) => pct(r.mean_initial_win_probability)],
  ["sample_size", "Buys", (r) => int(r.sample_size)],
  ["match_count", "Matches", (r) => int(r.match_count)],
  ["rank", "Rank", (r) => (r.rank ?? "–")],
  ["supported", "Status", (r) => `<span class="tag">${r.supported ? "enough buys" : "exploratory"}</span>`],
];
function renderTable(recs) {
  const { key, dir } = tableSort;
  const val = (r) => (key === "match_balanced_delta_w" ? dwOf(r) : r[key]);
  const rows = [...recs].sort((a, b) => {
    const x = val(a), y = val(b);
    if (x == null) return 1;
    if (y == null) return -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * dir;
  });
  $("#items-table").innerHTML =
    `<thead><tr>${TABLE_COLS.map(([k, l]) => `<th data-k="${k}">${l}${k === key ? (dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead>` +
    `<tbody>${rows.map((r) => `<tr>${TABLE_COLS.map(([, , f]) => `<td>${f(r)}</td>`).join("")}</tr>`).join("")}</tbody>`;
  $$("#items-table th").forEach((th) => th.addEventListener("click", () => {
    tableSort = { key: th.dataset.k, dir: tableSort.key === th.dataset.k ? -tableSort.dir : -1 };
    renderTable(recs);
  }));
}

["#hero", "#top-n", "#supported-only"].forEach((s) => $(s).addEventListener("change", renderItems));
$("#ctx-item").addEventListener("change", renderContext);

// ---------- start ----------
applyChartDefaults();
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", redrawAll);
let startTab = "pipeline";
try { startTab = localStorage.getItem("wpa-tab") || "pipeline"; } catch (_) {}
($(`.tabs button[data-tab="${startTab}"]`) || $(".tabs button")).click();
pollJob();
setInterval(() => { if (activeTab() === "pipeline" && !polling) loadOverview(); }, 10000);
