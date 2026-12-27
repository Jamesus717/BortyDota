/* Item tier list maker (/tier-list/make/). No backend: the list lives in the URL hash.
   Hash: #t=<title>&S=<ids>&A=<ids>... where ids are item ids in base 36 joined by "." (ids from constants.json).
   Mouse/pen: drag a tile onto a row (or before another tile). Touch/keyboard: tap/press a tile, then a row. */
(() => {
  const root = document.querySelector("[data-tiermaker]");
  const dataEl = document.getElementById("tm-data");
  if (!root || !dataEl) return;
  const D = JSON.parse(dataEl.textContent);
  const TIERS = D.tiers;
  const byId = new Map(D.items.map(it => [it[0], it]));
  const $ = sel => root.querySelector(sel);
  const rowsEl = $("[data-tm-rows]"), pool = $("[data-tm-pool]"), search = $("[data-tm-search]");
  const titleIn = $("[data-tm-title]"), status = $("[data-tm-status]");
  const linkWrap = $("[data-tm-linkwrap]"), linkIn = $("[data-tm-link]");
  const empty = () => Object.fromEntries(TIERS.map(t => [t, []]));
  let rows = empty();
  let selected = null;
  let justDragged = false;

  const say = msg => { status.textContent = msg; };
  const name = id => (byId.get(id) || [0, "item"])[1];

  // --- rows -------------------------------------------------------------------
  const zones = {};
  for (const t of TIERS) {
    const row = document.createElement("div");
    row.className = `tm-row tl-${t}`;
    row.dataset.tier = t;
    const label = document.createElement("button");
    label.type = "button";
    label.className = "tm-label";
    label.innerHTML = `<b>${t}</b><span class="tm-hint">Place here</span>`;
    label.setAttribute("aria-label", `Tier ${t}: place the selected item here`);
    label.addEventListener("click", () => place(t));
    const zone = document.createElement("div");
    zone.className = "tm-zone";
    zone.setAttribute("role", "group");
    zone.setAttribute("aria-label", `Tier ${t} items`);
    zone.addEventListener("click", e => { if (e.target === zone) place(t); });
    row.append(label, zone);
    rowsEl.append(row);
    zones[t] = zone;
  }
  pool.addEventListener("click", e => { if (e.target === pool) place(""); });

  // a sticky bar while an item is picked, so phones don't have to scroll back up to the rows
  const dock = document.createElement("div");
  dock.className = "tm-dock";
  dock.hidden = true;
  dock.setAttribute("role", "group");
  dock.setAttribute("aria-label", "Place the picked item");
  const dockName = document.createElement("span");
  dockName.className = "tm-dock-n";
  dock.append(dockName);
  for (const t of [...TIERS, ""]) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = t ? `tm-dock-b tl-${t}` : "tm-dock-b tm-dock-x";
    b.textContent = t || "Back";
    b.setAttribute("aria-label", t ? `Place in ${t}` : "Put back in items");
    b.addEventListener("click", () => place(t));
    dock.append(b);
  }
  root.append(dock);

  // --- state <-> hash ---------------------------------------------------------
  function encode() {
    const p = new URLSearchParams();
    const title = titleIn.value.trim();
    if (title) p.set("t", title);
    for (const t of TIERS) if (rows[t].length) p.set(t, rows[t].map(id => id.toString(36)).join("."));
    return p.toString();
  }
  function decode(hash) {
    const p = new URLSearchParams(hash.replace(/^#/, ""));
    const seen = new Set();
    rows = empty();
    for (const t of TIERS) {
      for (const s of (p.get(t) || "").split(".")) {
        const id = parseInt(s, 36);
        if (byId.has(id) && !seen.has(id)) { rows[t].push(id); seen.add(id); }
      }
    }
    titleIn.value = (p.get("t") || "").slice(0, 60);
  }
  function save() {
    const h = encode();
    try { history.replaceState(null, "", h ? `#${h}` : location.pathname); } catch (_) { /* file:// or sandbox */ }
    linkWrap.hidden = true;
  }

  // --- render -----------------------------------------------------------------
  function tile(id) {
    const it = byId.get(id);
    const b = document.createElement("button");
    b.type = "button";
    b.className = "tm-item";
    b.dataset.id = id;
    b.setAttribute("aria-pressed", String(id === selected));
    const img = document.createElement("img");
    img.src = it[2]; img.alt = ""; img.width = 44; img.height = 32; img.draggable = false; img.loading = "lazy";
    const s = document.createElement("span");
    s.textContent = it[1];
    b.append(img, s);
    return b;
  }
  function render() {
    for (const t of TIERS) zones[t].replaceChildren(...rows[t].map(tile));
    const used = new Set(TIERS.flatMap(t => rows[t]));
    const q = search.value.trim().toLowerCase();
    const left = D.items.filter(it => !used.has(it[0]));
    const shown = left.filter(it => !q || it[1].toLowerCase().includes(q));
    pool.replaceChildren(...shown.map(it => tile(it[0])));
    if (!shown.length) {
      const p = document.createElement("p");
      p.className = "tm-empty";
      p.textContent = left.length ? "No items match your search." : "Every item is placed.";
      pool.append(p);
    }
    root.classList.toggle("tm-picking", selected !== null);
    dock.hidden = selected === null;
    if (selected !== null) dockName.textContent = name(selected);
  }
  function move(id, tier, beforeId) {
    for (const t of TIERS) rows[t] = rows[t].filter(x => x !== id);
    if (!tier) return;
    const i = beforeId == null ? -1 : rows[tier].indexOf(beforeId);
    if (i >= 0) rows[tier].splice(i, 0, id); else rows[tier].push(id);
  }
  function place(tier) {
    if (selected === null) { say("Pick an item first, then a row."); return; }
    const id = selected;
    move(id, tier);
    selected = null;
    render(); save();
    say(tier ? `${name(id)} placed in ${tier}.` : `${name(id)} moved back to the items.`);
    const el = root.querySelector(`.tm-item[data-id="${id}"]`);
    if (el) el.focus({ preventScroll: true });
  }

  // tap / click / keyboard: select, then place
  root.addEventListener("click", e => {
    const b = e.target.closest(".tm-item");
    if (!b || justDragged) return;
    const id = Number(b.dataset.id);
    selected = selected === id ? null : id;
    render();
    const again = root.querySelector(`.tm-item[data-id="${id}"]`);
    if (again) again.focus({ preventScroll: true });
    say(selected === null ? "" : `${name(id)} picked. Now tap a row letter (S to D), or the items area to put it back.`);
  });
  root.addEventListener("keydown", e => {
    if (e.key === "Escape" && selected !== null) {
      const id = selected;
      selected = null; render(); say("");
      root.querySelector(`.tm-item[data-id="${id}"]`)?.focus({ preventScroll: true });   // render() replaced the tile
    }
    const b = e.target.closest && e.target.closest(".tm-item");
    if (b && selected !== null && /^[sabcdSABCD]$/.test(e.key)) { e.preventDefault(); place(e.key.toUpperCase()); }
  });

  // mouse/pen drag (touch uses tap so the page can still scroll)
  let drag = null;
  root.addEventListener("pointerdown", e => {
    const b = e.target.closest(".tm-item");
    if (!b || e.pointerType === "touch" || e.button !== 0) return;
    drag = { id: Number(b.dataset.id), x: e.clientX, y: e.clientY, el: b, ghost: null };
  });
  window.addEventListener("pointermove", e => {
    if (!drag) return;
    if (!drag.ghost) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6) return;
      drag.ghost = drag.el.cloneNode(true);
      drag.ghost.classList.add("tm-ghost");
      drag.ghost.setAttribute("aria-hidden", "true");
      document.body.append(drag.ghost);
      drag.el.classList.add("tm-dragging");
    }
    drag.ghost.style.transform = `translate(${e.clientX - 30}px, ${e.clientY - 24}px)`;
    const over = document.elementFromPoint(e.clientX, e.clientY);
    root.querySelectorAll(".tm-over").forEach(x => x.classList.remove("tm-over"));
    const target = over && over.closest(".tm-row, .tm-pool");
    if (target && root.contains(target)) target.classList.add("tm-over");
  });
  window.addEventListener("pointerup", e => {
    if (!drag) return;
    const d = drag;
    drag = null;
    if (!d.ghost) return;
    d.ghost.remove();
    root.querySelectorAll(".tm-over").forEach(x => x.classList.remove("tm-over"));
    const over = document.elementFromPoint(e.clientX, e.clientY);
    const target = over && over.closest(".tm-row, .tm-pool");
    if (target && root.contains(target)) {
      const before = over.closest(".tm-item");
      const beforeId = before && Number(before.dataset.id) !== d.id && !before.closest(".tm-pool") ? Number(before.dataset.id) : null;
      move(d.id, target.dataset.tier, beforeId);
      selected = null;
      save();
      say(target.dataset.tier ? `${name(d.id)} placed in ${target.dataset.tier}.` : `${name(d.id)} moved back to the items.`);
    }
    render();
    justDragged = true;
    setTimeout(() => { justDragged = false; }, 0);
  });

  // --- tools ------------------------------------------------------------------
  search.addEventListener("input", render);
  titleIn.addEventListener("input", save);
  $("[data-tm-fill]").addEventListener("click", () => {
    const has = TIERS.some(t => rows[t].length);
    if (has && !confirm("Replace your list with our tiers?")) return;
    rows = empty();
    for (const t of TIERS) rows[t] = (D.ours[t] || []).filter(id => byId.has(id));
    selected = null; render(); save();
    say("Loaded our tiers. Move anything you disagree with.");
  });
  $("[data-tm-clear]").addEventListener("click", () => {
    if (TIERS.some(t => rows[t].length) && !confirm("Clear your whole list?")) return;
    rows = empty(); selected = null; render(); save(); say("Cleared.");
  });
  $("[data-tm-share]").addEventListener("click", async () => {
    save();
    const url = location.href;
    linkIn.value = url;
    linkWrap.hidden = false;
    try {
      await navigator.clipboard.writeText(url);
      say("Link copied. Anyone who opens it sees your list.");
    } catch (_) {
      linkIn.focus(); linkIn.select();
      say("Copy the link below to share your list.");
    }
  });
  $("[data-tm-png]").addEventListener("click", () => download());

  // --- download as image -------------------------------------------------------
  // Some item icons may still come from Valve's CDN, which doesn't allow other sites to draw them into an image,
  // so the image uses item names on coloured tiles.
  function download() {
    const W = 1200, PAD = 24, LABEL = 96, TW = 164, TH = 40, GAP = 8;
    const perRow = Math.floor((W - PAD * 2 - LABEL - GAP) / (TW + GAP));
    const heights = TIERS.map(t => Math.max(1, Math.ceil(rows[t].length / perRow)) * (TH + GAP) + GAP);
    const title = titleIn.value.trim() || "My item tier list";
    const H = PAD + 56 + heights.reduce((a, b) => a + b + GAP, 0) + 40;
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const g = c.getContext("2d");
    const fill = { S: "#e8b54a", A: "#c9a24f", B: "#8f8a7a", C: "#5e594b", D: "#ff6a3d" };
    g.fillStyle = "#000"; g.fillRect(0, 0, W, H);
    g.fillStyle = "#f6f4ec"; g.font = "700 30px system-ui, sans-serif"; g.textBaseline = "middle";
    g.fillText(title.slice(0, 60), PAD, PAD + 22);
    let y = PAD + 56;
    TIERS.forEach((t, i) => {
      const h = heights[i];
      g.fillStyle = "#15140f"; g.fillRect(PAD, y, W - PAD * 2, h);
      g.fillStyle = fill[t] || "#5e594b"; g.fillRect(PAD, y, LABEL, h);
      g.fillStyle = "#000"; g.font = "800 40px system-ui, sans-serif"; g.textAlign = "center";
      g.fillText(t, PAD + LABEL / 2, y + h / 2);
      g.textAlign = "left"; g.font = "500 16px system-ui, sans-serif";
      rows[t].forEach((id, k) => {
        const x = PAD + LABEL + GAP + (k % perRow) * (TW + GAP);
        const ty = y + GAP + Math.floor(k / perRow) * (TH + GAP);
        g.fillStyle = "#211f17"; g.fillRect(x, ty, TW, TH);
        g.fillStyle = "#f6f4ec";
        let label = name(id);
        while (g.measureText(label).width > TW - 16 && label.length > 3) label = label.slice(0, -2) + "…";
        g.fillText(label, x + 8, ty + TH / 2);
      });
      y += h + GAP;
    });
    g.fillStyle = "#bdb8a8"; g.font = "400 15px system-ui, sans-serif";
    const brand = document.querySelector('meta[name="application-name"]')?.content || "BortyDota";
    g.fillText(`Made on ${brand} · ${location.host}/tier-list/make/`, PAD, H - 22);
    c.toBlob(blob => {
      if (!blob) { say("Sorry, this browser couldn't make the image."); return; }
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${title.replace(/[^\w-]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "tier-list"}.png`;
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      say("Image downloaded.");
    }, "image/png");
  }

  // --- start --------------------------------------------------------------------
  decode(location.hash);
  root.hidden = false;
  render();
  if (TIERS.some(t => rows[t].length)) say("Showing a shared tier list. Change anything, then share your own link.");
  window.addEventListener("hashchange", () => { decode(location.hash); selected = null; render(); });
})();
