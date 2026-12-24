/* BortyDota counter build tool. scoreDraft is plain maths so node can test it
   (tests/draft.test.mjs); the rest draws the page. */
"use strict";

const MIN_ROW_BUYS = 30;     // hide hero rows thinner than this
const SOLID_BUYS = 100;      // the main list; under this is an "early sign"
const SHOWN_ADJUST = 3;      // tenths of a point: smaller enemy effects aren't drawn
const K_ROLE = 60;           // buys at which a role's own number counts half against the hero's all-role base (export_draft K_HERO)
const THIN_ROLE_GAMES = 300; // a role with fewer games on this hero gets a "few games" note (site/herobuild/data.py THIN_ROLE)
const POS_NAME = { 1: "Pos 1 Carry", 2: "Pos 2 Mid", 3: "Pos 3 Offlane", 4: "Pos 4 Support", 5: "Pos 5 Hard support" };

/* Items for one hero against the chosen enemies, best first. Values are tenths of
   a point. draft.json row: [base, buys, raw dW, win rate, W at buy, minute].
   pos ("1".."5", optional) uses D.roles[heroId][pos] (/data/draft-roles.json: {g: games, i: {item: [dW, buys]}}).
   An item with 30+ buys in that role gets base = its role dW shrunk toward the hero's all-role base (K_ROLE),
   else it keeps the all-role base and is marked fallback. Without pos or role data it is the all-role number. */
function scoreDraft(D, heroId, enemyIds, pos) {
  const role = pos && D.roles && D.roles[heroId] && D.roles[heroId][pos];
  return Object.entries(D.hero[heroId] || {})
    .filter(([key, row]) => row[1] >= MIN_ROW_BUYS && D.items[key])
    .map(([key, row]) => {
      const rr = role && role.i && role.i[key];
      const own = !!rr && rr[1] >= MIN_ROW_BUYS;
      const base = own ? Math.round((rr[1] * rr[0] + K_ROLE * row[0]) / (rr[1] + K_ROLE)) : row[0];
      const buys = own ? rr[1] : row[1];
      const adj = enemyIds.map(id => {
        const a = (D.vs[key] || {})[id];
        return { id, v: a ? a[0] : 0, n: a ? a[1] : 0 };
      });
      return { key, base, n: buys, minute: row[5], adj, fallback: !!role && !own, score: base + adj.reduce((s, a) => s + a.v, 0) };
    })
    .sort((a, b) => b.score - a.score);
}

function splitRows(scored) {
  return { main: scored.filter(r => r.n >= SOLID_BUYS).slice(0, 10),
           early: scored.filter(r => r.n < SOLID_BUYS).slice(0, 5) };
}

function signedTenths(v) {
  const s = Math.abs(v / 10).toFixed(1);
  return (+s === 0 ? "" : v > 0 ? "+" : "−") + s + "%"; // zero has no sign, like signedNum in site.js
}

/** The hero's most played role in D.roles, or null. */
function defaultRole(D, heroId) {
  const r = (D.roles || {})[heroId] || {};
  const best = Object.keys(r).sort((a, b) => r[b].g - r[a].g)[0];
  return best || null;
}

function parsePicks(params, bySlug) {
  const mine = bySlug.get(params.get("hero")) || null;
  const enemies = [];
  for (const slug of (params.get("vs") || "").split(",")) {
    const hero = bySlug.get(slug);
    if (hero && hero !== mine && !enemies.includes(hero) && enemies.length < 5) enemies.push(hero);
  }
  const p = params.get("pos");
  return { mine, enemies, pos: /^[1-5]$/.test(p || "") ? p : null };
}

// After a chip is removed, focus the box that refills the gap: by keyboard (no click count) or mouse. A tap must not open the phone keyboard.
const refocusAfterRemove = (clicks, finePointer) => !clicks || finePointer;

// Copy the share link; when the clipboard is blocked or missing, show the link selected so it can be copied by hand.
async function copyLink(url, clipboard, field, say) {
  field.hidden = true;
  try {
    await clipboard.writeText(url);
    say("Link copied");
  } catch {
    field.value = url;
    field.hidden = false;
    field.focus();
    field.select();
    say("Copy the link below");
  }
}

if (typeof module !== "undefined") module.exports = { scoreDraft, splitRows, signedTenths, parsePicks, defaultRole, refocusAfterRemove, copyLink, POS_NAME };

if (typeof document !== "undefined" && document.getElementById("draft")) (async () => {   // /me/ loads this file for scoreDraft only
  const root = document.getElementById("draft");
  const FREE = Number(root.dataset.free), KEY = "dwpa-draft-uses";
  const $ = s => document.querySelector(s);
  const go = $("#go"), out = $("#out"), quota = $("#quota"), limit = $("#limit");

  const today = () => new Date().toISOString().slice(0, 10);
  function uses() { try { const u = JSON.parse(localStorage.getItem(KEY) || "{}"); return u.d === today() ? u.n : 0; } catch { return 0; } }
  // The same picks again (a second press, or reloading a shared link) don't cost another free draft.
  function spend(picks) { try { localStorage.setItem(KEY, JSON.stringify({ d: today(), n: uses() + 1, k: picks })); } catch { /* private window */ } }
  function lastPicks() { try { const u = JSON.parse(localStorage.getItem(KEY) || "{}"); return u.d === today() ? u.k : null; } catch { return null; } }
  let premium = false;   // set from /api/me below: founders skip the daily limit
  const left = () => (premium ? Infinity : Math.max(0, FREE - uses()));
  // The star is drawn (.vm-star in jarvis.css): the display font has no ★ glyph, it showed as an empty box.
  const star = () => { const s = el("span", "vm vm-star"); s.setAttribute("aria-hidden", "true"); return s; };
  const drawQuota = () => {
    if (premium) { quota.replaceChildren(star(), " Founder: unlimited counter builds"); return; }
    quota.replaceChildren((left() > 0 ? `${left()} of ${FREE} free counter builds left today` : "No free counter builds left today") + " · ",
                          star(), " Founders: unlimited");
  };
  // Only ask /api/me when the wpa_hint cookie says a session exists. Always fresh (not the 5-minute nav cache),
  // so a founder who just paid gets unlimited counter builds straight away.
  const signedIn = /(?:^|;\s*)wpa_hint=1/.test(document.cookie);
  const planCheck = !signedIn ? Promise.resolve() : fetch("/api/me", { credentials: "same-origin", signal: AbortSignal.timeout(8000) })   // Go waits for this
    .then(r => r.json()).then(d => { premium = !!(d && d.signedIn && d.user && d.user.plan === "premium"); })
    .catch(() => { /* stay on the free limit */ });

  function el(tag, cls, text) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    if (text != null) x.textContent = text;
    return x;
  }
  function heroImg(h, w) {
    const i = el("img");
    i.src = h.img; i.alt = ""; i.width = w; i.height = Math.round(w * 0.56); i.loading = "lazy";
    return i;
  }

  const ready = () => root.parentNode.classList.remove("loading");   // a linked lineup stays unseen until drawn, so nothing jumps
  quota.textContent = "Loading draft data…";
  let D;
  try {
    const response = await fetch("/data/draft.json");
    if (!response.ok) throw new Error(String(response.status));
    D = await response.json();
    // Per-role item numbers (built with the site). Missing is fine: every role then shows the all-role numbers.
    D.roles = await fetch("/data/draft-roles.json").then(r => (r.ok ? r.json() : null)).then(j => (j && j.roles) || {}).catch(() => ({}));
  } catch {
    quota.textContent = "";
    ready();
    out.append(el("p", "muted", "The draft data didn't load. Refresh the page to try again."));
    return;
  }

  const H = new Map(D.heroes.map(h => [h[0], { id: h[0], name: h[1], slug: h[2], img: h[3] }]));
  const bySlug = new Map([...H.values()].map(h => [h.slug, h]));
  let { mine, enemies, pos } = parsePicks(new URLSearchParams(location.search), bySlug);
  let posManual = !!pos;   // a role from the link or a click sticks; otherwise it follows the hero's most played one
  if (mine && !pos) pos = defaultRole(D, mine.id);

  function sync() {
    const p = new URLSearchParams();
    if (mine) p.set("hero", mine.slug);
    if (mine && pos) p.set("pos", pos);
    if (enemies.length) p.set("vs", enemies.map(h => h.slug).join(","));
    history.replaceState(null, "", p.toString() ? `?${p}` : location.pathname);
  }
  function chip(h, onRemove) {
    const c = el("span", "chip");
    c.append(heroImg(h, 44), h.name);
    const x = el("button", "x", "×");
    x.type = "button"; x.setAttribute("aria-label", `Remove ${h.name}`);
    x.onclick = ev => { const box = c.parentNode.id === "mine" ? "#q-mine" : "#q-enemy"; onRemove(); if (refocusAfterRemove(ev.detail, matchMedia("(pointer: fine)").matches)) $(box).focus(); };
    c.append(x);
    return c;
  }
  function changed() { out.innerHTML = ""; limit.hidden = true; if (!posManual) pos = mine ? defaultRole(D, mine.id) : null; drawPicks(); }
  function roleGames() { const r = mine && pos && D.roles[mine.id] && D.roles[mine.id][pos]; return r ? r.g : 0; }
  function drawRoles() {
    document.querySelectorAll("#roles button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.pos === pos)));
    const note = $("#role-note");
    if (!mine) note.textContent = "";
    else if (!pos) note.textContent = "Pick a role to continue.";
    else if (!D.roles[mine.id]) note.textContent = `No role split for ${mine.name} yet, so this uses all roles together.`;
    else if (!roleGames()) note.textContent = `No games as ${POS_NAME[pos]} on ${mine.name} in our data, so this uses all roles together.`;
    else if (roleGames() < THIN_ROLE_GAMES)
      note.textContent = `Few games as ${POS_NAME[pos]} on ${mine.name} (${roleGames().toLocaleString("en-GB")}), so many numbers lean on the all-role value.`;
    else note.textContent = `${roleGames().toLocaleString("en-GB")} games as ${POS_NAME[pos]} on ${mine.name}.`;
  }
  document.querySelectorAll("#roles button").forEach(b => b.addEventListener("click", () => {
    pos = b.dataset.pos; posManual = true; changed();
  }));
  // On phones Recommend sticks to the bottom, but never on top of the enemy chips.
  function pin() {
    const row = go.parentNode;
    row.classList.toggle("unpin", $("#enemies").getBoundingClientRect().bottom > innerHeight - row.offsetHeight);
  }
  addEventListener("scroll", pin, { passive: true });
  addEventListener("resize", pin);
  function drawPicks() {
    const m = $("#mine");
    m.innerHTML = "";
    if (mine) m.append(chip(mine, () => { mine = null; changed(); }));
    $("#mine-box").hidden = !!mine;
    const en = $("#enemies");
    en.innerHTML = "";
    enemies.forEach((h, i) => en.append(chip(h, () => { enemies.splice(i, 1); changed(); })));
    $("#enemy-box").hidden = enemies.length >= 5;
    $("#ecount").textContent = `${enemies.length} of 5`;
    $("#clear").hidden = !mine && !enemies.length;
    const example = $("#try");
    if (example) example.hidden = !!(mine || enemies.length);
    go.disabled = !mine || !pos;
    drawRoles();
    sync();
    $("#share-row").hidden = !mine && !enemies.length;
    $("#share-url").hidden = true;
    $("#share-status").textContent = "";
    drawQuota();
    pin();
  }
  function picker(inputId, listId, choose, taken) {
    const input = $(inputId);
    combo(input, $(listId), {
      options: text => [...H.values()].filter(h => h.name.toLowerCase().includes(text) && !taken().includes(h.id)),
      draw: heroRow,
      choose: h => {
        input.value = "";
        choose(h);
        changed();
        const next = $("#q-enemy");
        if (!next.closest("[hidden]")) { next.focus(); next.scrollIntoView({ block: "nearest" }); }   // clear of the sticky Recommend bar on phones
        else if (!go.disabled) go.focus();
      },
      empty: "No hero by that name, or already picked",
    });
  }
  picker("#q-mine", "#r-mine", h => { mine = h; }, () => enemies.map(h => h.id));
  picker("#q-enemy", "#r-enemy", h => { enemies.push(h); }, () => [...(mine ? [mine.id] : []), ...enemies.map(h => h.id)]);
  $("#clear").addEventListener("click", () => { mine = null; enemies = []; pos = null; posManual = false; changed(); $("#q-mine").focus(); });

  // The address bar already holds the share link (sync() keeps it up to date).
  $("#share").addEventListener("click", () => copyLink(location.href, navigator.clipboard, $("#share-url"), text => { $("#share-status").textContent = text; }));

  function confidence(n) {
    return n >= 300 ? ["solid", "Plenty of games"] : n >= SOLID_BUYS ? ["fair", "Fair sample"] : ["early", "Early sign"];
  }
  function recs(rows, start) {
    const ol = el("ol", "recs");
    ol.start = start;
    rows.forEach((r, i) => {
      const it = D.items[r.key];
      if (!it) return;   // rec key missing from the item table: skip it rather than stop the list
      const li = el("li", "rec"), [level, label] = confidence(r.n);
      const img = el("img");
      img.src = it[1]; img.alt = ""; img.width = 44; img.height = 32; img.loading = "lazy";
      const name = el("div", "rn"), top = el("span", "rnm");
      top.append(el("b", null, it[0]));   // when players buy it, so a ranked list still answers "buy it when?"
      if (Number.isFinite(r.minute) && r.minute > 0) top.append(el("span", "when", `bought ~${Math.round(r.minute)} min`));
      name.append(top, el("span", `conf ${level}`,
        `${label} · ${r.n.toLocaleString("en-GB")} buys${r.fallback ? " · all roles" : ""}`));
      const sc = el("div", `rs ${r.score > 0 ? "helps" : r.score < 0 ? "hurts" : ""}`);
      sc.append(el("b", null, signedTenths(r.score)));
      if (enemies.length) sc.append(el("span", null, `usually ${signedTenths(r.base)}`));
      const chips = el("div", "adj");
      r.adj.filter(a => Math.abs(a.v) >= SHOWN_ADJUST).forEach(a => {
        const hero = H.get(Number(a.id));
        const ch = el("span", `ac ${a.v > 0 ? "helps" : "hurts"}${a.n < SOLID_BUYS ? " weak" : ""}`);
        ch.title = `${a.n} buys of ${it[0]} against ${hero.name}`;
        ch.append(heroImg(hero, 28), signedTenths(a.v));
        chips.append(ch);
      });
      li.append(el("span", "rk", String(start + i)), img, name, sc, chips);
      ol.append(li);
    });
    return ol;
  }

  go.addEventListener("click", async () => {
    await planCheck;
    out.innerHTML = "";
    const picks = [mine.id, ...enemies.map(h => h.id).sort((a, b) => a - b)].join(",");
    const repeat = !premium && picks === lastPicks();
    limit.hidden = repeat || left() > 0;
    if (!repeat && left() <= 0) { limit.scrollIntoView({ block: "nearest" }); return; }
    const scored = scoreDraft(D, mine.id, enemies.map(h => h.id), pos);
    if (!scored.length) { out.append(el("p", "muted", `Not enough games on ${mine.name} yet. More data is on the way.`)); return; }
    if (!premium && !repeat) spend(picks);
    drawQuota();
    const as = `${mine.name}, ${POS_NAME[pos]}`;
    out.append(el("h2", null, enemies.length ? `${as}, against ${enemies.map(h => h.name).join(", ")}` : `${as}: best items (add enemies to adjust)`));
    const { main, early } = splitRows(scored);
    if (main.length) out.append(recs(main, 1));
    const how = el("p", "muted", (enemies.length
      ? "The big number is the win chance the item adds against these enemies, in points. The small hero tags show who pushes it up or down."
      : "The big number is the win chance the item adds, in points: +2.0 turns a 50% game into 52%.")
      + " The bars show how many games back it: three for plenty, two for a fair sample, one for an early sign.");
    out.append(how);   // the answer first, how to read it after
    if (early.length) {
      out.append(el("h3", null, `Early signs: under ${SOLID_BUYS} buys on ${mine.name}`));
      out.append(recs(early, main.length + 1));
    }
    out.append(el("p", "faint", "Score = win chance the item adds in the 5 minutes after buying it, on this hero in this role (items with few games in the role use the all-role number, tagged all roles), plus how it does against each enemy (faded = under 100 buys). Small samples are pulled toward zero, so thin numbers stay modest. Not cause and effect."));
    if (typeof window !== "undefined") window.dotawpaGuide?.({ hero: mine, enemies: [...enemies], pos, premium, out, items: D.items });   // guide.js: the Dota 2 build download
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    out.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
  });

  drawPicks();
  ready();
  if (!mine && matchMedia("(pointer: fine)").matches) $("#q-mine").focus({ preventScroll: true });   // not on touch: the keyboard would cover the page
  planCheck.then(() => { if (premium) { limit.hidden = true; drawQuota(); } });
})();
