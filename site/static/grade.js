/* /grade/: type in one game's items and get the /me/ report card, without signing in. Everything runs in the browser
   on public data files; nothing is sent or saved. The grade is report.js compareGame() and reportcard.js, the same as
   /me/: this file only turns the form into the game they read, and keeps it in the address.
   The maths is plain functions so node can test it (tests/grade.test.mjs). */
"use strict";
(() => {
  const MAX_ENEMIES = 5, MAX_ITEMS = 12, MAX_MINUTE = 120, SHOWN = 12;

  const idByKey = R => Object.fromEntries(Object.entries(R.ids).map(([id, key]) => [key, Number(id)]));
  const gradable = (D, ids, key) => Object.hasOwn(D.items, key) && Object.hasOwn(ids, key);

  /* The hero's items, most bought first: in that position when there are numbers for it, else all roles. */
  function usualItems(D, R, hero, pos) {
    const ids = idByKey(R), role = pos && D.roles?.[hero]?.[pos]?.i;
    const rows = role ? Object.entries(role).map(([k, v]) => [k, v[1]]) : Object.entries(D.hero[hero] || {}).map(([k, v]) => [k, v[1]]);
    return rows.filter(([k]) => gradable(D, ids, k)).sort((a, b) => b[1] - a[1]).map(([k]) => k);
  }

  /* The minute to pre-fill: this position's usual one, else the hero's across all roles, else 20. */
  function usualMinute(D, R, hero, pos, key) {
    const row = pos ? R.pos_minutes?.[`${hero}:${pos}:${key}`] : null;
    const minute = row ? row[0] : D.hero[hero]?.[key]?.[5];
    return Number.isFinite(minute) && minute > 0 ? Math.min(MAX_MINUTE, Math.round(minute)) : 20;
  }

  const empty = () => ({ hero: null, pos: "", vs: [], items: [] });

  /* ?hero=slug&pos=1&vs=slug,slug&items=key.minute,key.minute. Anything unknown or out of range is dropped. */
  function parseQuery(search, D, R) {
    const p = new URLSearchParams(search), ids = idByKey(R), s = empty();
    const bySlug = new Map(D.heroes.map(h => [h[2], h[0]]));
    s.hero = bySlug.get(p.get("hero")) ?? null;
    if (/^[1-5]$/.test(p.get("pos") || "")) s.pos = p.get("pos");
    for (const slug of (p.get("vs") || "").split(",")) {
      const id = bySlug.get(slug);
      if (id != null && id !== s.hero && !s.vs.includes(id) && s.vs.length < MAX_ENEMIES) s.vs.push(id);
    }
    if (s.hero == null) return s;   // items mean nothing without a hero
    for (const part of (p.get("items") || "").split(",")) {
      const m = /^([a-z0-9_]+)\.(\d{1,3})$/.exec(part);
      if (!m || !gradable(D, ids, m[1]) || Number(m[2]) > MAX_MINUTE) continue;
      if (s.items.length < MAX_ITEMS && !s.items.some(i => i.key === m[1])) s.items.push({ key: m[1], minute: Number(m[2]) });
    }
    return s;
  }

  function toQuery(s, D) {
    const slug = new Map(D.heroes.map(h => [h[0], h[2]])), parts = [];
    if (s.hero != null) parts.push(`hero=${slug.get(s.hero)}`);
    if (s.pos) parts.push(`pos=${s.pos}`);
    if (s.vs.length) parts.push(`vs=${s.vs.map(id => slug.get(id)).join(",")}`);
    if (s.items.length) parts.push(`items=${s.items.map(i => `${i.key}.${i.minute}`).join(",")}`);
    return parts.length ? `?${parts.join("&")}` : "";
  }

  /* The form as one /api/games game: buys are [item id, seconds], in the order bought. */
  function toGame(s, R) {
    const ids = idByKey(R);
    return { id: "typed", hero: s.hero, enemies: [...s.vs], position: Number(s.pos) || null,
             buys: s.items.map(i => [ids[i.key], i.minute * 60]).sort((a, b) => a[1] - b[1]) };
  }

  /* A made-up game on real numbers: the hero's most bought items at their usual minutes, the second one late. */
  function example(D, R) {
    const bySlug = new Map(D.heroes.map(h => [h[2], h[0]]));
    const s = { ...empty(), hero: bySlug.get("juggernaut") ?? D.heroes[0][0], pos: "1" };
    s.vs = ["axe", "lion", "sniper"].map(x => bySlug.get(x)).filter(id => id != null && id !== s.hero);
    s.items = usualItems(D, R, s.hero, s.pos).slice(0, 4).map((key, i) =>
      ({ key, minute: Math.min(MAX_MINUTE, usualMinute(D, R, s.hero, s.pos, key) + (i === 1 ? 7 : 0)) }));
    return s;
  }

  /* A hero picked in the box: the position is the hero's most played one (draft.js), unless the visitor or the link chose one. */
  const pickHero = (s, D, hero, posChosen, usualRole = defaultRole) =>
    ({ ...s, hero, items: [], pos: posChosen ? s.pos : usualRole(D, hero) || "" });

  if (typeof module !== "undefined") module.exports = { usualItems, usualMinute, parseQuery, toQuery, toGame, example, pickHero };
  if (typeof document === "undefined" || !document.getElementById("grade")) return;

  /* ---- the page ---- */
  const $ = q => document.querySelector(q);
  function el(tag, cls, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
  }
  function img(src, w, h, alt = "") {
    const i = el("img");
    i.src = src; i.alt = alt; i.width = w; i.height = h;
    return i;
  }
  function button(cls, label, ...kids) {
    const b = el("button", cls, ...kids);
    b.type = "button";
    if (label) b.setAttribute("aria-label", label);
    return b;
  }

  let loading = false;
  async function start() {
    if (loading) return;
    loading = true;
    const status = $("#g-status"), retry = $("#g-retry"), note = $("#g-empty"), lay = $(".gr-lay");
    const retried = !retry.hidden, ask = retry.dataset.ask || (retry.dataset.ask = note.textContent);
    if (retried) { note.textContent = "Trying again…"; retry.setAttribute("aria-disabled", "true"); }   // not disabled: it keeps focus
    let D, R;
    try {
      const get = url => fetch(url, FRESH).then(r => { if (!r.ok) throw new Error(url); return r.json(); });
      // draft-roles is the same two extras report.js adds on /me/: buy shares decide which swaps it may suggest
      let roles;
      [D, R, roles] = await Promise.all([get("/data/draft.json"), get("/data/report.json"), get("/data/draft-roles.json").catch(() => null)]);
      D.all = roles?.all ?? null;
      D.roles = roles?.roles ?? null;
    } catch {
      // said in the result box, not on a line above it; the held room goes, so there is no screen of blank under it
      $("#g-result").style.visibility = "visible";
      lay.classList.remove("g-loading");
      note.textContent = "The item data didn't load.";
      retry.hidden = false;
      retry.removeAttribute("aria-disabled");
      retry.onclick = start;
      loading = false;
      return;
    }
    status.textContent = "";
    note.textContent = ask;
    retry.hidden = true;
    $("#grade").hidden = false;
    lay.classList.remove("g-loading");
    const H = new Map(D.heroes.map(h => [h[0], { id: h[0], name: h[1], img: h[3], aliases: h[4] }]));
    const item = key => D.items[key];
    let s = parseQuery(location.search, D, R);
    let allOpen = false, posChosen = !!s.pos;

    function chip(h, remove) {
      const b = button("g-chip", `Remove ${h.name}`, img(h.img, 44, 25), el("span", null, h.name), el("span", "g-x", "×"));
      b.addEventListener("click", remove);
      return b;
    }

    function picker(input, list, chosen) {
      combo(input, list, {
        options: text => searchMatches([...H.values()].filter(h => h.id !== s.hero && !s.vs.includes(h.id)), text),   // site.js
        draw: heroRow,
        choose: h => { input.value = ""; chosen(h.id); },
        empty: "No hero by that name",
        picked: () => [...H.values()].filter(h => h.id === s.hero || s.vs.includes(h.id)), pickedAs: "picked",
      });
    }
    picker($("#g-q"), $("#g-r"), id => {
      s = pickHero(s, D, id, posChosen);
      allOpen = false;
      update();
      $("#g-pos button").focus();
    });
    picker($("#g-vq"), $("#g-vr"), id => { if (s.vs.length < MAX_ENEMIES) s.vs.push(id); update(); });

    for (const b of $("#g-pos").children) {
      b.addEventListener("click", () => {
        s.pos = s.pos === b.dataset.pos ? "" : b.dataset.pos;
        posChosen = true;
        // minutes the visitor hasn't typed follow the new position's usual ones
        for (const i of s.items) if (i.auto) i.minute = usualMinute(D, R, s.hero, s.pos, i.key);
        update();
      });
    }

    function itemButton(key) {
      const on = s.items.some(i => i.key === key);
      const b = button("g-add", null, img(item(key)[1], 40, 29), el("span", null, item(key)[0]));
      b.dataset.key = key;
      b.setAttribute("aria-pressed", String(on));
      b.disabled = !on && s.items.length >= MAX_ITEMS;
      b.addEventListener("click", () => {
        if (on) s.items = s.items.filter(i => i.key !== key);
        else s.items.push({ key, minute: usualMinute(D, R, s.hero, s.pos, key), auto: true });
        update();
        $(`#g-items .g-add[data-key="${key}"]`)?.focus();
      });
      return b;
    }

    function form() {
      const hero = H.get(s.hero);
      $("#g-hero").replaceChildren(...(hero ? [chip(hero, () => { s = { ...s, hero: null, items: [] }; update(); $("#g-q").focus(); })] : []));
      $("#g-q").parentNode.hidden = !!hero;
      for (const b of $("#g-pos").children) b.setAttribute("aria-pressed", String(b.dataset.pos === s.pos));
      $("#g-pos-note").textContent = hero && s.pos && s.pos === defaultRole(D, s.hero) ? `Pos ${s.pos} is ${hero.name}'s most played role.` : "";
      $("#g-vs").replaceChildren(...s.vs.map(id => chip(H.get(id), () => { s.vs = s.vs.filter(v => v !== id); update(); $("#g-vq").focus(); })));
      $("#g-vq").parentNode.hidden = s.vs.length >= MAX_ENEMIES;

      $("#g-items-none").hidden = !!hero;
      const keys = hero ? usualItems(D, R, s.hero, s.pos) : [];
      const first = keys.slice(0, SHOWN), rest = keys.slice(SHOWN);
      $("#g-items").replaceChildren(...first.map(itemButton));
      // a picked item from outside the first dozen keeps the list open
      allOpen = allOpen || rest.some(k => s.items.some(i => i.key === k));
      const more = $("#g-more");
      more.hidden = !rest.length;
      more.open = allOpen;
      more.querySelector("div").replaceChildren(...rest.map(itemButton));

      $("#g-bought-box").hidden = !s.items.length;
      $("#g-bought").replaceChildren(...s.items.map(i => {
        const input = el("input"), error = el("span", "g-err", "Use a minute from 0 to 120");
        error.id = `g-err-${i.key}`;
        // i.bad is what's in the box while it isn't a minute we can use; the item is left ungraded until it is
        const mark = () => {
          error.hidden = i.bad === undefined;
          for (const [name, value] of [["aria-invalid", "true"], ["aria-describedby", error.id]]) {
            if (error.hidden) input.removeAttribute(name);
            else input.setAttribute(name, value);
          }
        };
        Object.assign(input, { type: "number", inputMode: "numeric", min: 0, max: MAX_MINUTE, step: 1, value: i.bad ?? i.minute, name: i.key, autocomplete: "off" });
        input.setAttribute("aria-label", `Minute you bought ${item(i.key)[0]}`);
        mark();
        input.addEventListener("input", () => {
          const v = Number(input.value);
          i.auto = false;
          if (input.value === "" || !Number.isInteger(v) || v < 0 || v > MAX_MINUTE) i.bad = input.value;
          else { delete i.bad; i.minute = v; }
          mark();
          result();
        });
        const remove = button("g-remove", `Remove ${item(i.key)[0]}`, "×");
        remove.addEventListener("click", () => {
          const at = s.items.indexOf(i);
          s.items = s.items.filter(x => x !== i);
          update();
          // the button that had focus is gone: the next ×, else the previous one, else the item list
          const next = $("#g-bought").children[Math.min(at, s.items.length - 1)];
          (next ? next.querySelector(".g-remove") : $("#g-items .g-add"))?.focus();
        });
        return el("li", null, img(item(i.key)[1], 40, 29), el("span", "g-name", item(i.key)[0]),
          el("span", "g-min", input, el("span", "faint", "min")), remove, error);
      }));
    }

    function result() {
      const typed = { ...s, items: s.items.filter(i => i.bad === undefined) };
      history.replaceState(null, "", location.pathname + toQuery(typed, D));
      // until there's a hero of the visitor's own: the example game, graded the same way and marked as not theirs
      const eg = s.hero == null, game = eg ? example(D, R) : typed;
      const ready = game.hero != null && game.items.length > 0;
      const box = $("#g-card");
      box.classList.toggle("g-eg", eg);
      if (eg) { box.setAttribute("role", "group"); box.setAttribute("aria-label", "Example grade, not your game"); }
      else { box.removeAttribute("role"); box.removeAttribute("aria-label"); }
      $("#g-eg").hidden = !eg;
      $("#g-empty").hidden = ready;
      box.hidden = !ready;
      $("#g-jump").hidden = eg || !ready;
      $("#g-share-status").textContent = "";
      $("#g-url").hidden = true;
      const games = $("#g-card [data-report-games]");
      if (!ready) { games.replaceChildren(); say(""); return; }
      const hero = H.get(game.hero), r = window.dotawpaCompare(D, R, toGame(game, R));
      const vs = el("span", "rg-vs", el("span", "faint", "vs"), ...game.vs.map(id => img(H.get(id).img, 36, 20, H.get(id).name)));
      const head = el("div", "rg-head", img(hero.img, 64, 36),
        el("div", "rg-who", el("h3", null, hero.name), el("span", "faint", game.pos ? `pos ${game.pos}` : "any role")), game.vs.length ? vs : null);
      const card = el("article", "rg", head, el("div", "rg-calls"));
      const skipped = game.items.filter(i => !r.compared.some(b => b.key === i.key)).map(i => item(i.key)[0]);
      if (skipped.length) card.append(el("p", "faint g-skipped", `Not enough games to compare: ${skipped.join(", ")}.`));
      games.replaceChildren(card);
      window.dotawpaCard([r], D, R, { games: [r.game], plan: "free" });
      const badge = $("#g-card .rc-grade"), n = r.compared.length;
      const grade = badge && badge.textContent !== "–" ? `Grade ${badge.textContent}` : "No grade yet";
      say(eg ? "" : `${grade}, ${n} ${n === 1 ? "item" : "items"} judged`);
    }

    // the one line a screen reader hears; unchanged text is left alone so it isn't read again
    function say(text) {
      const line = $("#g-said");
      if (line.textContent !== text) line.textContent = text;
    }

    function update() { form(); result(); }

    $("#g-example").addEventListener("click", () => { s = example(D, R); posChosen = false; allOpen = false; update(); });
    $("#g-clear").addEventListener("click", () => { s = empty(); posChosen = false; allOpen = false; update(); $("#g-q").focus(); });
    $("#g-share").addEventListener("click", () => copyLink(location.href, navigator.clipboard, $("#g-url"), text => { $("#g-share-status").textContent = text; }));
    $("#g-more").addEventListener("toggle", () => { allOpen = $("#g-more").open; });
    update();
    if (retried) $("#g-example").focus({ preventScroll: true });   // the button that had focus is gone
  }
  start();
})();
