/* The /counter/ picker. Loads after site.js, which holds the helpers it shares. */

"use strict";

/* Counter picks: up to 5 enemy heroes, best combined matchups from /assets/compare-data.json (aggregates only).
   Same rule as counter_scores() in build_site.py: average the per-enemy edges, need data on at least half the picks. */
document.querySelectorAll("[data-counter]").forEach(form => {
  const out = document.querySelector("[data-counter-result]");
  const ROWS = 10;
  let data = null;
  const el = (tag, text, cls) => { const x = document.createElement(tag); if (text != null) x.textContent = text; if (cls) x.className = cls; return x; };
  const sg = signedNum;
  const VERDICT = { helps: "Clearly good", hurts: "Clearly bad", unsure: "Not sure yet" };
  function scores(enemies) {
    const need = Math.floor((enemies.length + 1) / 2), res = [];
    for (const hid in data.heroes) {
      const H = data.heroes[hid];
      if (enemies.includes(hid) || H[3] == null) continue;
      const rows = enemies.map(e => data.h2h[`${hid}|${e}`]).filter(Boolean);
      if (!rows.length || rows.length < need) continue;
      const avg = i => rows.reduce((t, r) => t + r[i], 0) / rows.length - H[3];
      const edge = Math.round(avg(1) * 10) / 10, lo = avg(2), hi = avg(3);
      res.push({ id: hid, name: H[0], slug: H[1], edge, lo: Math.round(lo * 10) / 10, hi: Math.round(hi * 10) / 10, k: rows.length, n: rows.reduce((t, r) => t + r[0], 0), v: lo > 0 ? "helps" : hi < 0 ? "hurts" : "unsure" });
    }
    return res.sort((a, b) => b.edge - a.edge || (a.id < b.id ? -1 : 1));
  }
  const box = document.querySelector("[data-pool]"), only = box.querySelector("[data-pool-only]");
  let pool = [], shown = null;   // shown: the enemies of the result on screen
  let heroes = new Map();        // portraits and nicknames, from the page's own hero list
  const picks = [];              // the enemy heroes picked in the form
  const icon = id => heroes.has(id) ? [heroRow(heroes.get(id))[0]] : [];
  const draftHref = () => "/draft/" + (picks.length ? `?vs=${picks.map(id => data.heroes[id][1]).join(",")}` : "");
  const linkDraft = () => document.querySelectorAll('.hp-go a[href^="/draft/"]').forEach(a => a.setAttribute("href", draftHref()));   // /draft/ gets the picks
  /* The choices live in this history entry: reload, Back and Forward bring them back, a menu link starts fresh. */
  const tab = typeof history === "undefined" ? null : history;
  const keep = () => {
    try { tab?.replaceState({ ...tab.state, counter: { vs: [...picks], shown, only: only.checked, open: !!fold?.open } }, ""); }
    catch { /* the browser refused (Safari, too many calls): the page works, this choice is not kept */ }
  };
  const fold = box.querySelector("details");   // My heroes, open or shut: its height decides where everything below sits
  /* Kept choices are drawn after the data arrives: hold the section unseen till then, and the scroll where it was. */
  const unseen = on => { if (form.parentNode) form.parentNode.style.visibility = on ? "hidden" : ""; };
  if (tab?.state?.counter) { unseen(true); if (document.body) document.body.style.overflowAnchor = "none"; }
  function restore() {
    const kept = tab?.state?.counter || {};
    const ids = list => Array.isArray(list) ? [...new Set(list)].filter(id => heroes.has(id)).slice(0, 5) : [];
    only.checked = kept.only === true;
    if (fold) { fold.open = kept.open === true; fold.addEventListener("toggle", keep); }
    picks.push(...ids(kept.vs));
    if (ids(kept.shown).length) draw(ids(kept.shown));
  }
  function draw(enemies) {
    shown = enemies;
    out.replaceChildren();
    if (!enemies.length) { out.append(el("p", "Pick at least one enemy hero.")); return; }
    if (only.checked && !pool.length) { out.append(el("p", "Your hero list is empty. Add heroes under My heroes, or switch off Only my heroes.")); return; }
    const names = enemies.map(e => data.heroes[e][0]).join(", ");
    const all = scores(enemies), res = only.checked ? all.filter(r => pool.includes(r.id)) : all.slice(0, ROWS);
    out.append(el("h2", only.checked ? `Your heroes against ${names}` : `Best against ${names}`));
    if (res.length) drawRanked(res, enemies);
    else if (!only.checked) out.append(el("p", `Not sure yet. We need ${data.min}+ games against at least half of these enemies for any hero, and no hero has that.`));
    else out.append(el("p", "None of your heroes can be ranked against these enemies."));
    if (only.checked) drawLeftOut(res, enemies);
  }
  function drawLeftOut(res, enemies) {
    const named = ids => ids.map(id => data.heroes[id][0]).join(", ");
    const taken = pool.filter(id => enemies.includes(id));
    const thin = pool.filter(id => !enemies.includes(id) && !res.some(r => r.id === id));
    if (taken.length) out.append(el("p", `On the enemy team, so left out: ${named(taken)}.`));
    if (thin.length) out.append(el("h3", "Not enough games"), el("p", `${named(thin)}. We need ${data.min}+ games overall and against at least half of these enemies.`));
  }
  function drawRanked(res, enemies) {
    /* Answer first: the top 3 clear counters with edge, range and games. Only "Clearly good" heroes are called counters. */
    const good = res.filter(r => r.v === "helps").slice(0, 3), box = el("div", null, "qa"), list = el("ol", null, "qa-list");
    box.append(el("h3", good.length ? "Best picks" : "No clear counter yet", "qa-h"));
    const top = good.length ? good : res.slice(0, 3);
    for (const r of top) {
      const li = el("li"), a = el("a", r.name, "name");
      a.href = `/heroes/${r.slug}/matchups/`;
      li.append(...icon(r.id), a, el("b", sg(r.edge), "num"), el("span", `range ${sg(r.lo)} to ${sg(r.hi)}`, "range"), el("span", `${r.n.toLocaleString()} games`, "qa-n num"),
        el("span", VERDICT[r.v], `v ${r.v}`));
      list.append(li);
    }
    box.append(list);
    if (good.length) box.append(el("p", "Edge = points more often the hero wins against these enemies than usual. Win rate, not ΔW.", "qa-note"));
    else if (top.every(r => r.v === "unsure")) box.append(el("p", "These are the closest, but every range still includes 0.", "qa-note"));
    const go = el("p", null, "hp-go"), draft = el("a", "Pick your hero and their 5: get your items", "btn primary");
    draft.setAttribute("href", draftHref());
    go.append(draft);
    out.append(box, go);
    const [clear, unsure] = clearFirst(res);
    if (clear.length) out.append(resultTable(clear, enemies.length));
    if (unsure.length) out.append(el("h3", "Too close to call"), resultTable(unsure, enemies.length));
  }
  function resultTable(rows, picked) {
    const table = el("table"), head = el("tr"), body = el("tbody");
    ["Hero", "Combined edge (likely range)", "Enemies counted", "Verdict"].forEach(t => { const th = el("th", t); th.scope = "col"; head.append(th); });
    const thead = el("thead"); thead.append(head);
    for (const r of rows) {
      const tr = el("tr", null, r.v), a = el("a", r.name, "name"), td = el("td"), verdict = el("td"), tag = el("span", VERDICT[r.v], `v ${r.v}`);
      a.href = `/heroes/${r.slug}/matchups/`;
      a.prepend?.(...icon(r.id));
      td.append(a);
      verdict.append(tag);
      tr.append(td, el("td", `${sg(r.edge)} (${sg(r.lo)} to ${sg(r.hi)})`, "r"), el("td", `${r.k} of ${picked}`, "r"), verdict);
      ["Hero", "Combined edge (likely range)", "Enemies counted", "Verdict"].forEach((l, i) => { tr.children[i].dataset.l = l; });
      body.append(tr);
    }
    table.append(thead, body);
    const wrap = el("div", null, "table-wrap pair"); wrap.append(table);
    return wrap;
  }
  /* Enemy picks: one search box; each pick is a chip with its portrait. */
  function setUpPicker() {
    const input = form.querySelector("input"), chips = form.querySelector("[data-enemy-chips]"), MAX = 5;
    function show() {
      chips.replaceChildren(...picks.map(id => {
        const hero = heroes.get(id), chip = el("span", null, "chip"), x = el("button", "×", "x");
        x.type = "button";
        x.setAttribute("aria-label", `Remove ${hero.name}`);
        x.addEventListener("click", () => { picks.splice(picks.indexOf(id), 1); combo.said.textContent = ""; show(); keep(); input.focus(); });
        chip.append(...heroRow(hero), x);
        return chip;
      }));
      form.querySelector("[data-enemy-count]").textContent = `${picks.length} of ${MAX}` + (picks.length >= MAX ? ". Remove one to change." : "");
      input.disabled = picks.length >= MAX;
      linkDraft();
    }
    combo(input, form.querySelector("ul"), {
      options: text => searchMatches([...heroes.values()].filter(h => !picks.includes(h.id)), text),
      draw: heroRow,
      empty: "No hero by that name",
      picked: () => picks.map(id => heroes.get(id)), pickedAs: "picked",
      choose: hero => {
        input.value = "";
        picks.push(hero.id);
        show();
        keep();
        if (!input.disabled) return;
        form.querySelector("button[type=submit]").focus();
        combo.said.textContent = `${MAX} of ${MAX} picked. Remove one to change it.`;   // after focus(): the input's blur empties it
      },
    });
    restore();
    show();
  }
  /* The My heroes box. Portraits and nicknames come from the page's own hero list. */
  function setUpPool() {
    const heroes = new Map();
    for (const a of document.querySelectorAll("[data-hero-list] a")) {
      const id = a.dataset.id;
      if (data.heroes[id]) heroes.set(id, { id, name: data.heroes[id][0], img: a.querySelector("img").getAttribute("src"), aliases: a.dataset.alias ? a.dataset.alias.split("|") : [] });
    }
    const input = box.querySelector("input[type=search]"), chips = box.querySelector("[data-pool-chips]");
    const clear = box.querySelector("[data-pool-clear]"), note = box.querySelector("[data-pool-note]");
    pool = loadPool(heroes);
    function show() {
      chips.replaceChildren(...pool.map(id => {
        const hero = heroes.get(id), chip = el("span", null, "chip"), x = el("button", "×", "x");
        x.type = "button";
        x.setAttribute("aria-label", `Remove ${hero.name}`);
        x.addEventListener("click", () => { pool = pool.filter(p => p !== id); changed(); input.focus(); });
        chip.append(...heroRow(hero), x);
        return chip;
      }));
      box.querySelector("[data-pool-count]").textContent = `(${pool.length})`;
      clear.hidden = !pool.length;
      box.dispatchEvent?.(new Event("pool"));   // newhero.js
    }
    function changed(full) {
      note.textContent = !savePool(pool) ? "Your browser is not saving this list, so it lasts until you leave the page."
        : full ? `That is ${POOL_MAX} heroes, the most. Remove one to add another.` : "";
      show();
      if (only.checked && shown) draw(shown);
    }
    combo(input, box.querySelector("ul"), {
      options: text => searchMatches([...heroes.values()].filter(h => !pool.includes(h.id)), text),
      draw: heroRow,
      empty: "No hero by that name",
      picked: () => pool.map(id => heroes.get(id)), pickedAs: "in your pool",
      choose: hero => {
        input.value = "";
        const full = pool.length >= POOL_MAX;
        if (!full) pool.push(hero.id);
        changed(full);
      },
    });
    clear.addEventListener("click", () => { pool = []; changed(); input.focus(); });
    only.addEventListener("change", () => { keep(); if (shown) draw(shown); });
    show();
    box.hidden = false;
    return heroes;
  }
  fetch("/assets/compare-data.json", FRESH).then(r => r.json()).then(d => {
    data = d;
    form.hidden = false;
    heroes = setUpPool();
    setUpPicker();
    form.addEventListener("submit", ev => {
      ev.preventDefault();
      draw([...picks]);
      keep();
      const head = out.querySelector?.("h2");   // bring the answer to the top of the screen
      if (head) { head.tabIndex = -1; head.focus({ preventScroll: true }); }
      (head || out).scrollIntoView?.({ block: head ? "start" : "nearest" });
    });
    // newhero.js draws its pick late too: wait for it, but never for long.
    if (box.drawn) Promise.race([box.drawn, new Promise(done => setTimeout(done, 3000))]).finally(() => unseen(false));
    else unseen(false);
  }).catch(() => { unseen(false); pickerFailed(form, out); });
});
