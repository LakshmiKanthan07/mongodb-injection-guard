"use strict";
// Every number shown comes from the API. All request content is inserted as text, never as HTML.
const $ = (s) => document.querySelector(s);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
const show = (target, ...nodes) => $(target).replaceChildren(...nodes);
const empty = (text) => el("p", { className: "empty", textContent: text });
const num = (v, d = 3) => (typeof v === "number" ? v.toFixed(d) : "–");

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || `request failed (${response.status})`);
  }
  return response.json();
}

function table(target, headers, rows, message = "No data yet.") {
  if (!rows.length) return show(target, empty(message));
  show(target, el("table", {},
    el("thead", {}, el("tr", {}, ...headers.map((h) => el("th", { scope: "col", textContent: h })))),
    el("tbody", {}, ...rows.map((r) => el("tr", {}, ...r.map((c) => el("td", {}, c instanceof Node ? c : String(c))))))));
}

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function plot(target, traces, layout = {}) {
  const axis = { gridcolor: css("--line"), zerolinecolor: css("--line"), automargin: true };
  show(target);
  Plotly.newPlot($(target), traces, {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { color: css("--text"), family: "Segoe UI, system-ui" },
    margin: { t: 10, r: 10, b: 40, l: 50 }, legend: { orientation: "h", x: 0, y: 1.02, yanchor: "bottom" }, bargap: 0.3, bargroupgap: 0.08,
    ...layout, xaxis: { ...axis, ...layout.xaxis }, yaxis: { ...axis, ...layout.yaxis },
  }, { responsive: true, displayModeBar: false });
}
const bar = (name, x, y, slot, extra = {}) => ({ type: "bar", name, x, y, marker: { color: css(`--series-${slot}`), cornerradius: 4 }, ...extra });
const line = (name, x, y, slot, extra = {}) => ({ type: "scatter", mode: "lines+markers", name, x, y, line: { color: css(`--series-${slot}`), width: 2 }, marker: { size: 8 }, ...extra });

const NAMES = {
  baseline_flag_everything: "Flag everything", E1_rules_payload: "Rules, payload", rules_context: "Rules, context",
  E2_rf_payload: "Random Forest, payload", E3_rf_context: "Random Forest, context",
  E4_xgb_payload: "XGBoost, payload", E5_xgb_context: "XGBoost, context", E6_hybrid: "Hybrid",
};
const OUTCOMES = { allowed: "Allowed", blocked_by_detector: "Blocked by detector", rejected_by_schema: "Rejected by format check" };

async function overview() {
  const data = await api("/api/overview");
  $("#status").textContent = data.model_loaded ? "● model loaded, database connected" : "▲ model missing: rules only";
  const blocked = data.total - (data.counts.allowed || 0);
  const tile = (label, value) => el("div", { className: "tile" }, el("span", { className: "muted", textContent: label }), el("b", { textContent: value }));
  show("#tiles", tile("Requests analysed", data.total), tile("Allowed", data.counts.allowed || 0),
    tile("Refused", blocked), tile("Active model", data.model));
  if (!data.total) return show("#chart-outcomes", empty("No requests yet. Send one from Live detection."));
  const keys = Object.keys(OUTCOMES);
  plot("#chart-outcomes", [bar("Requests", keys.map((k) => data.counts[k] || 0), keys.map((k) => OUTCOMES[k]), 1,
    { orientation: "h", text: keys.map((k) => data.counts[k] || 0), textposition: "auto" })], { showlegend: false, yaxis: { autorange: "reversed" } });
}

const PRESETS = {
  "/login": [["Normal sign-in", { username: "asha", password: "demo-pass-1" }], ["$ne bypass", { username: "asha", password: { $ne: null } }],
    ["$regex probe", { username: { $regex: ".*" }, password: { $gt: "" } }], ["Encoded bypass", { username: "asha", password: "password%5B%24ne%5D=1" }]],
  "/search": [["Age filter", { filters: { age: { $gt: 20 } } }], ["Text search", { query: "where to buy" }],
    ["$where injection", { filters: { $where: "sleep(5000)" } }]],
  "/profile/update": [["Rename (sign in first)", { user_id: "1000", name: "Asha K" }], ["Change someone else", { user_id: "1001", name: "Mallory" }], ["Operator in id", { user_id: { $ne: "" }, name: "x" }]],
  "/products/filter": [["Price range", { category: "books", price_range: { $lte: 10 } }], ["Operator in category", { category: { $ne: null } }]],
};

function setupLive() {
  const endpoint = $("#live-endpoint"), preset = $("#live-preset"), body = $("#live-body");
  endpoint.append(...Object.keys(PRESETS).map((p) => el("option", { textContent: p })));
  const fill = () => { body.value = JSON.stringify(PRESETS[endpoint.value][preset.selectedIndex][1], null, 2); };
  const presets = () => { preset.replaceChildren(...PRESETS[endpoint.value].map(([n]) => el("option", { textContent: n }))); fill(); };
  endpoint.onchange = presets; preset.onchange = fill; presets();
  $("#live-send").onclick = async (event) => {
    event.target.disabled = true;
    try {
      const started = performance.now();
      const response = await fetch(endpoint.value, { method: endpoint.value === "/profile/update" ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" }, body: body.value });
      const ms = performance.now() - started;
      const answer = await response.text();
      const log = (await api("/api/logs"))[0];
      const match = log && answer.includes(log.request_id || "\u0000") ? log : null;
      // The app refuses before the handler with "request blocked" or a format error; 401 and ownership 403 come after inspection.
      const refused = response.status === 400 || (response.status === 403 && answer.includes("request blocked"));
      const detail = response.ok || response.status === 401 || log?.outcome === "allowed" ? log : match;
      show("#live-result",
        el("p", { className: `verdict ${refused ? "bad" : "good"}`, textContent: `${refused ? "✕ Refused" : response.status === 401 ? "✓ Passed inspection, sign-in needed" : response.status === 403 ? "✓ Passed inspection, not your account" : "✓ Passed inspection"} · HTTP ${response.status} · ${ms.toFixed(1)} ms round trip` }),
        detail ? el("p", { textContent: `Model score ${num(detail.score)} · inspected in ${num(detail.latency_ms, 1)} ms` }) : null,
        detail && detail.reasons.length ? el("ul", { className: "reasons" }, ...detail.reasons.map((r) => el("li", { textContent: r }))) : null,
        el("pre", { textContent: answer }));
      overview();
    } catch (error) { show("#live-result", el("p", { className: "verdict bad", textContent: error.message })); }
    event.target.disabled = false;
  };
}

function setupContext() {
  $("#ctx-run").onclick = async () => {
    try {
      const data = await api("/api/context-demo", { method: "POST", headers: { "Content-Type": "application/json" }, body: $("#ctx-body").value });
      show("#ctx-result", ...data.results.map((r) => {
        const refused = r.blocked || r.schema_errors.length > 0;
        const why = [...new Set([...r.reasons, ...r.schema_errors])];
        const expects = Object.entries(r.schema).map(([k, v]) => `${k}: ${typeof v === "string" ? v : `object (${v.operators.join(" ")})`}`).join("\n");
        return el("div", { className: "card" }, el("h2", { textContent: `${r.method} ${r.endpoint}` }),
          el("p", { className: `verdict ${refused ? "bad" : "good"}`, textContent: r.blocked ? "✕ Blocked by detector" : refused ? "✕ Rejected by format check" : "✓ Allowed" }),
          el("p", { className: "muted", textContent: `Model score ${num(r.score)}` }),
          why.length ? el("ul", { className: "reasons" }, ...why.map((w) => el("li", { textContent: w }))) : el("p", { textContent: "Nothing unusual for this endpoint." }),
          el("p", { className: "muted", textContent: "Expects" }), el("pre", { textContent: expects }));
      }));
    } catch (error) { show("#ctx-result", empty(error.message)); }
  };
}

const TEXT_NAMES = { E9_ngram_payload: "n-grams, payload", E10_ngram_context: "n-grams, context",
  E11_combined_payload: "n-grams + structure, payload", E12_combined_context: "n-grams + structure, context" };

async function models() {
  const [data, text, combined] = await Promise.all(["detectors", "text_baseline", "combined"].map((n) => api(`/api/metrics/${n}`)));
  if (!data) return show("#chart-f1", empty("Run src.evaluation.run_detectors first."));
  const keys = Object.keys(NAMES).filter((k) => data.results[k]);
  const x = keys.map((k) => NAMES[k]);
  const series = (metric, part) => keys.map((k) => data.results[k][part][metric][0]);
  const spread = (metric, part) => ({ type: "data", array: keys.map((k) => data.results[k][part][metric][1]), thickness: 1 });
  for (const [target, metric] of [["#chart-f1", "f1"], ["#chart-fpr", "fpr"]]) {
    plot(target, [bar("All test rows", x, series(metric, "all"), 1, { error_y: spread(metric, "all") }),
      bar("Original dataset rows only", x, series(metric, "original"), 2, { error_y: spread(metric, "original") })],
    { barmode: "group", yaxis: { range: [0, 1.05] } });
  }
  table("#table-models", ["Detector", "Precision", "Recall", "F1", "FPR", "F1 (original)", "FPR (original)"],
    keys.map((k) => { const r = data.results[k]; return [NAMES[k], ...["precision", "recall", "f1", "fpr"].map((m) => num(r.all[m][0])), num(r.original.f1[0]), num(r.original.fpr[0])]; }));
  show("#confusion", ...keys.filter((k) => k !== "baseline_flag_everything").map((k) => {
    const box = el("div", { className: "card" }, el("h2", { textContent: NAMES[k] }), el("div", { id: `cm-${k}`, className: "scroll" }));
    return box;
  }));
  for (const k of keys.filter((n) => n !== "baseline_flag_everything")) {
    const c = data.results[k].confusion_by_seed[0];
    table(`#cm-${k}`, ["", "Flagged", "Passed"], [["Attack", c.tp, c.fn], ["Benign", c.fp, c.tn]]);
  }
  const imp = Object.entries(data.permutation_importance);
  plot("#chart-importance", [bar("Drop in validation F1 when shuffled", imp.map((e) => e[1]), imp.map((e) => e[0]), 1, { orientation: "h" })],
    { showlegend: false, margin: { l: 150, b: 40, t: 10 }, yaxis: { autorange: "reversed" }, xaxis: { title: { text: "drop in F1" } } });
  table("#table-text", ["Detector", "F1", "FPR", "F1 (original)", "FPR (original)"],
    text ? Object.entries({ ...text.results, ...combined?.results }).map(([n, r]) => [TEXT_NAMES[n] || n, num(r.all.f1[0]), num(r.all.fpr[0]), num(r.original.f1[0]), num(r.original.fpr[0])]) : [],
    "Run src.evaluation.run_text_baseline first.");
}

const FAMILIES = ["substitution", "combination", "nesting", "encoding", "js_form", "schema_conforming", "combinations"];
async function robust() {
  const data = await api("/api/metrics/adversarial");
  if (!data) return show("#chart-robust", empty("Run src.evaluation.run_adversarial first."));
  const select = $("#robust-detector"), r = data.results;
  if (!select.options.length) {
    select.append(...Object.keys(r.E7_no_augmentation).map((k) => el("option", { value: k, textContent: NAMES[k] })));
    select.value = "E5_xgb_context"; select.onchange = robust;
  }
  const k = select.value, get = (cond, f, p = "recall_") => r[cond][k][p + f]?.[0] ?? null;
  const labels = FAMILIES.map((f) => f.replace("_", " "));
  const rows = [["No augmentation", "E7_no_augmentation"], ["Augmented, family seen", "E8_all_families"], ["Augmented, family held out", "E8_leave_one_family_out"]];
  plot("#chart-robust", rows.map(([name, cond], i) => bar(name, labels, FAMILIES.map((f) => get(cond, f)), i + 1)), { barmode: "group", yaxis: { range: [0, 1.05], title: { text: "recall" } } });
  table("#table-robust", ["Variant family", "Unmutated parents", ...rows.map((x) => x[0]), "Decoding only"],
    FAMILIES.map((f, i) => [labels[i], num(get("E7_no_augmentation", f, "parent_recall_"), 2), ...rows.map((x) => num(get(x[1], f), 2)), num(get("canonicalised_no_augmentation", f), 2)]));
  table("#table-templates", ["Attack template", "Recall, no augmentation", "Recall, augmented", "Seeds tested"],
    Object.entries(data.hybrid_recall_on_unseen_conforming_templates).map(([t, v]) => [t, num(v.no_augmentation, 2), num(v.augmented, 2), v.seeds_tested]));
}

async function bigdata() {
  const data = await api("/api/metrics/spark");
  if (!data || !Object.keys(data.sizes).length) return show("#chart-time", empty("Run src.bigdata.benchmark first."));
  const m = data.machine;
  $("#spark-note").textContent = `${m.mode}. ${m.processor}, ${m.logical_cores} logical cores, ${m.ram_gb} GB RAM. Median of ${data.repeats} runs.`;
  const sizes = Object.keys(data.sizes).map(Number).sort((a, b) => a - b);
  const get = (engine, key) => sizes.map((n) => data.sizes[n][engine][key]);
  const median = (engine) => sizes.map((n) => data.sizes[n][engine].total_seconds[0]);
  const logX = { type: "log", tickvals: sizes, ticktext: sizes.map((n) => `${n / 1000}k`), title: { text: "log records" } };
  plot("#chart-time", [line("PySpark (all cores)", sizes, median("spark"), 1), line("pandas (one process)", sizes, median("pandas"), 2)], { xaxis: logX, yaxis: { title: { text: "seconds" } } });
  plot("#chart-throughput", [line("PySpark (all cores)", sizes, get("spark", "records_per_second"), 1), line("pandas (one process)", sizes, get("pandas", "records_per_second"), 2)], { xaxis: logX, yaxis: { title: { text: "records per second" }, rangemode: "tozero" } });
  const cores = Object.keys(data.speedup).map(Number).sort((a, b) => a - b);
  if (cores.length) {
    const base = data.speedup[cores[0]].total_seconds[0];
    plot("#chart-speedup", [line("Measured", cores, cores.map((c) => base / data.speedup[c].total_seconds[0]), 1), line("Ideal", cores, cores.map((c) => c / cores[0]), 2, { line: { dash: "dot", color: css("--series-2") } })],
      { xaxis: { title: { text: "cores" }, tickvals: cores }, yaxis: { title: { text: "speed-up over 1 core" } } });
  }
  const q = data.quality_by_training_size;
  if (q) plot("#chart-quality", [line("F1, payload only", q.map((r) => r.training_rows), q.map((r) => r.payload.f1), 1), line("F1, with context", q.map((r) => r.training_rows), q.map((r) => r.context.f1), 2)],
    { xaxis: { type: "log", title: { text: "training rows from the log" } }, yaxis: { range: [0, 1.05] } });
  const hours = data.sizes[sizes.at(-1)].aggregates.by_hour;
  plot("#chart-hours", [bar("Allowed", hours.map((h) => h.hour), hours.map((h) => h.requests - h.blocked), 1), bar("Flagged", hours.map((h) => h.hour), hours.map((h) => h.blocked), 2)], { barmode: "stack", xaxis: { title: { text: "hour (timestamps are synthetic)" } } });
  table("#table-spark", ["Records", "Spark s (min–max)", "pandas s (min–max)", "Spark rec/s", "pandas rec/s", "Spark peak MB", "Invalid", "Duplicate"],
    sizes.map((n) => { const s = data.sizes[n].spark, p = data.sizes[n].pandas, t = (e) => `${e.total_seconds[0]} (${e.total_seconds[1]}–${e.total_seconds[2]})`;
      return [n.toLocaleString(), t(s), t(p), s.records_per_second.toLocaleString(), p.records_per_second.toLocaleString(), s.peak_memory_mb, s.rows_invalid, s.rows_duplicate]; }));
}

async function logs() {
  const rows = await api("/api/logs");
  table("#table-logs", ["Time", "Endpoint", "Outcome", "Score", "Reasons", "Body (passwords hidden)", "Model", "ms"],
    rows.map((r) => [new Date(r.time.endsWith("Z") || r.time.includes("+") ? r.time : `${r.time}Z`).toLocaleTimeString(), `${r.method} ${r.endpoint}`,
      el("span", { className: `verdict ${r.outcome === "allowed" ? "good" : "bad"}`, textContent: OUTCOMES[r.outcome] }),
      num(r.score), r.reasons.join("; "), el("code", { textContent: r.params }), r.model_version, num(r.latency_ms, 1)]),
    "No requests logged yet.");
}

const LOADERS = { overview, models, robust, bigdata, logs };
function open(id) {
  document.querySelectorAll("main > section").forEach((s) => { s.hidden = s.id !== id; });
  document.querySelectorAll("nav button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.id === id)));
  history.replaceState(null, "", `#${id}`);
  LOADERS[id]?.().catch((error) => { $("#status").textContent = `▲ ${error.message}`; });
}

document.querySelectorAll("main > section").forEach((s) => {
  const button = el("button", { textContent: s.dataset.title, role: "tab", onclick: () => open(s.id) });
  button.dataset.id = s.id;
  $("nav").append(button);
});
$("#logs-refresh").onclick = logs;
setupLive();
setupContext();
open(document.getElementById(location.hash.slice(1)) ? location.hash.slice(1) : "overview");
overview().catch(() => {});
