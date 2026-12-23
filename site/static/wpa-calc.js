/* Labs: the win-probability model running in the browser (Rust -> WASM, no server call per estimate).
   Loads /assets/wpa.wasm (LightGBM evaluator), wpa-model.txt (trees) and wpa-spec.json (how to build a row). */
(function () {
  "use strict";
  var root = document.getElementById("wpa-calc");
  if (!root) return;
  var base = root.getAttribute("data-assets") || "/assets/";
  var out = document.getElementById("wpa-out"), bar = document.getElementById("wpa-bar"), note = document.getElementById("wpa-note");
  var ids = ["minute", "nw", "xp", "lv", "tr", "td"];
  var el = {}; ids.forEach(function (k) { el[k] = { r: document.getElementById("wpa-" + k + "-r"), n: document.getElementById("wpa-" + k) }; });

  function fail(msg) { out.textContent = "n/a"; note.textContent = msg; note.hidden = false; }
  if (!window.WebAssembly) { fail("Your browser has no WebAssembly, so the estimate can't run here."); return; }

  var wasm, spec, ptr = 0, rowLen = 0;
  function load() {
    var get = function (f, t) { return fetch(base + f).then(function (r) { if (!r.ok) throw new Error(f); return r[t](); }); };
    return Promise.all([get("wpa.wasm", "arrayBuffer"), get("wpa-model.txt", "arrayBuffer"), get("wpa-spec.json", "json")]).then(function (a) {
      spec = a[2];
      return WebAssembly.instantiate(a[0], {}).then(function (m) {
        wasm = m.instance.exports;
        var bytes = new Uint8Array(a[1]), p = wasm.wpa_alloc(bytes.length);
        new Uint8Array(wasm.memory.buffer, p, bytes.length).set(bytes);
        var n = wasm.wpa_load(p, bytes.length);
        wasm.wpa_free(p, bytes.length);
        if (n !== spec.n_features) throw new Error("model load");
        rowLen = n; ptr = wasm.wpa_alloc(n * 8 + 8); ptr = (ptr + 7) & ~7;
      });
    });
  }

  function logit(p) { p = Math.min(Math.max(p, 1e-6), 1 - 1e-6); return Math.log(p / (1 - p)); }
  function val(k) { return Number(el[k].n.value) || 0; }

  function estimate() {
    var row = new Float64Array(rowLen), inp = spec.inputs, i;
    for (i = 0; i < spec.default.length; i++) row[spec.default[i][0]] = spec.default[i][1];
    var set = function (name, raw) { row[inp[name][0]] = raw / inp[name][1]; };
    var secs = val("minute") * 60, nw = val("nw") * 1000, xp = val("xp") * 1000, lv = val("lv");
    set("snapshot_time", secs);
    set("networth_total_diff", nw); set("networth_mean_diff", nw / 5); set("radiant_gold_adv_api", nw);
    set("xp_total_diff", xp); set("xp_mean_diff", xp / 5); set("radiant_xp_adv_api", xp);
    set("level_total_diff", lv); set("level_mean_diff", lv / 5);
    set("radiant_towers_destroyed", val("td")); set("dire_towers_destroyed", val("tr"));
    new Float64Array(wasm.memory.buffer, ptr, rowLen).set(row);
    var raw = wasm.wpa_predict(ptr, rowLen);
    var cal = spec.calibration, c = cal.buckets[String(Math.floor(secs / spec.bucket_seconds))] || cal.global;
    return 1 / (1 + Math.exp(-(c[0] * logit(raw) + c[1])));
  }

  function render() {
    var p = estimate();
    if (p !== p) { fail("The model returned no estimate."); return; }
    var pct = Math.round(p * 1000) / 10;
    out.textContent = pct.toFixed(1) + "%";
    bar.style.width = pct + "%";
    bar.parentNode.setAttribute("aria-valuenow", String(Math.round(pct)));
    document.getElementById("wpa-side").textContent = pct >= 50 ? "Radiant favoured" : "Dire favoured";
  }

  ids.forEach(function (k) {
    var r = el[k].r, n = el[k].n;
    r.addEventListener("input", function () { n.value = r.value; render(); });
    n.addEventListener("input", function () { if (n.value !== "") { r.value = n.value; render(); } });
  });

  load().then(function () { root.classList.add("ready"); render(); }, function () { fail("The model files could not be loaded. Reload to try again."); });
})();
