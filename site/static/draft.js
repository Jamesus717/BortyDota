/* BortyDota counter build tool. scoreDraft is plain maths so node can test it
   (tests/draft.test.mjs); the rest draws the page. */
"use strict";

const MIN_ROW_BUYS = 30;     // hide hero rows thinner than this
const SOLID_BUYS = 100;      // the main list; under this is an "early sign"
const SHOWN_ADJUST = 3;      // tenths of a point: smaller enemy effects are added up as "other enemies"
const K_ROLE = 60;           // buys at which a role's own number counts half against the hero's all-role base (export_draft K_HERO)
const THIN_ROLE_GAMES = 300; // a role with fewer games on this hero gets a "few games" note (site/herobuild/data.py THIN_ROLE)
// What gets listed. share = part of the games, 0 to 1.
const CORE_SHARE = 0.5, RARE_SHARE = 0.1, RARE_BONUS = 5, CORE_MAX = 5, BEST_MAX = 10, RARE_MAX = 3;   // bonus in tenths
const POS_NAME = { 1: "Pos 1 Carry", 2: "Pos 2 Mid", 3: "Pos 3 Offlane", 4: "Pos 4 Support", 5: "Pos 5 Hard support" };

/* Each enemy's average over all items, weighted by buys: how much any item does better or worse against that hero.
   Taken off, an enemy number says "this item counters them", not "they are strong or weak". Whole tenths, so the
   shown parts still add up. It moves every item the same, so it changes no order. */
const VS_AVERAGES = new WeakMap();
function vsAverages(vs) {
  if (!VS_AVERAGES.has(vs)) {
    const sum = {}, buys = {};
    for (const row of Object.values(vs)) for (const [id, [v, n]] of Object.entries(row)) {
      sum[id] = (sum[id] || 0) + v * n;
      buys[id] = (buys[id] || 0) + n;
    }
    VS_AVERAGES.set(vs, Object.fromEntries(Object.keys(sum).map(id => [id, buys[id] ? Math.round(sum[id] / buys[id]) : 0])));
  }
  return VS_AVERAGES.get(vs);
}

/* Items for one hero against the chosen enemies, best first. Values are tenths of
   a point. draft.json row: [base, buys, raw dW, win rate, W at buy, minute].
   pos ("1".."5", optional) uses D.roles[heroId][pos] (/data/draft-roles.json: {g: games, i: {item: [dW, buys]}}).
   An item with 30+ buys in that role gets base = its role dW shrunk toward the hero's all-role base (K_ROLE),
   else it keeps the all-role base and is marked fallback. Without pos or role data it is the all-role number.
   share comes from the same games as the number: the role's, or all roles (D.all, {g, i: {item: buys}}).
   D.vsAvg (guide files, which carry only some items' vs rows) is vsAverages of the full table. */
function scoreDraft(D, heroId, enemyIds, pos) {
  const role = pos && D.roles && D.roles[heroId] && D.roles[heroId][pos];
  const all = D.all && D.all[heroId];
  const avg = D.vsAvg || vsAverages(D.vs);
  return Object.entries(D.hero[heroId] || {})
    .filter(([key, row]) => row[1] >= MIN_ROW_BUYS && D.items[key])
    .map(([key, row]) => {
      const rr = role && role.i && role.i[key];
      const own = !!rr && rr[1] >= MIN_ROW_BUYS;
      const base = own ? Math.round((rr[1] * rr[0] + K_ROLE * row[0]) / (rr[1] + K_ROLE)) : row[0];
      const buys = own ? rr[1] : row[1];
      const adj = enemyIds.map(id => {
        const a = (D.vs[key] || {})[id];
        return { id, v: (a ? a[0] : 0) - (avg[id] || 0), n: a ? a[1] : 0 };   // no number (n 0) = no lift, like any other
      });
      const share = own ? rr[1] / role.g : all && all.i[key] ? all.i[key] / all.g : null;
      const bonus = adj.reduce((s, a) => s + a.v, 0);
      // in a role with plenty of games, an item too rare there to have its own number is never that role's core
      const tier = itemTier(key, share, bonus, own || !role || role.g < THIN_ROLE_GAMES);
      return { key, base, n: buys, share, tier, minute: row[5], adj, fallback: !!role && !own, score: base + bonus };
    })
    .sort((a, b) => b.score - a.score);
}

/** "core", "best", "rare" (situational) or null (not listed). An unknown share counts as ordinary. */
function itemTier(key, share, bonus, mayCore = true) {
  if (key.startsWith("travel_boots") && !(share >= CORE_SHARE)) return null;   // a late-game upgrade, not a counter
  if (share >= CORE_SHARE && mayCore) return "core";
  if (share != null && share < RARE_SHARE) return bonus >= RARE_BONUS ? "rare" : null;
  return "best";
}

/** The lists in page order. core: the most bought, in buying order. best: the rest by score, 100+ buys ahead of
    early signs. rare: few players buy it, but these enemies raise it. rows come best first. */
function groupRows(rows) {
  const at = r => (hasMinute(r) ? r.minute : Infinity);
  const core = rows.filter(r => r.tier === "core").sort((a, b) => b.share - a.share).slice(0, CORE_MAX).sort((a, b) => at(a) - at(b));
  const rest = rows.filter(r => r.tier === "best" || (r.tier === "core" && !core.includes(r)));
  return { core,
           best: [...rest.filter(r => r.n >= SOLID_BUYS), ...rest.filter(r => r.n < SOLID_BUYS)].slice(0, BEST_MAX),
           rare: rows.filter(r => r.tier === "rare").slice(0, RARE_MAX) };
}

/** The answer box's items: the first 3 that clearly help (a plus score from SOLID_BUYS+ buys), in the order given. */
const topItems = rows => rows.filter(r => r.score > 0 && r.n >= SOLID_BUYS).slice(0, 3);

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

/** The hero and role last used here (localStorage). Junk, or a hero no longer in the data, is null; a bad role is dropped. */
function loadLast(raw, heroes) {
  try {
    const l = JSON.parse(raw), hero = heroes.get(l.h);
    return hero ? { hero, pos: /^[1-5]$/.test(l.p) ? l.p : null } : null;
  } catch { return null; }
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

/* "Playing now". ing is /data/ingame/<hero id>.json: {all|"1".."5": {item: [dW, {behind|even|ahead: [buys, dW]}]}}, in points.
   The state moves a score by (state dW - item dW), shrunk by buys/(buys + K_ROLE); under 100 buys it moves nothing.
   With a role picked (pos), that role's cell and item dW are used; no 100+ role cell means all roles (role: null).
   up = places climbed within its own list (solid or early). */
const STATES = { behind: "3k+ behind", even: "within 3k", ahead: "3k+ ahead" };
function applyState(rows, ing, state, pos) {
  if (!state || !ing) return rows;
  // places only count in the lists ordered by score; core is in buying order
  const places = list => new Map(["best", "rare"].flatMap(tier => [true, false].flatMap(solid =>
    list.filter(r => r.tier === tier && (r.n >= SOLID_BUYS) === solid).map((r, i) => [r.key, i]))));
  const before = places(rows);
  const moved = rows.map(r => {
    const own = ing[pos]?.[r.key], role = own?.[1][state]?.[0] >= SOLID_BUYS;
    const item = role ? own : ing.all[r.key], s = item && item[1][state], thin = !s || s[0] < SOLID_BUYS;
    const shift = thin ? 0 : Math.round((s[1] - item[0]) * 10 * s[0] / (s[0] + K_ROLE));   // whole tenths, so the shown parts add up
    return { ...r, score: r.score + shift, shift, thin, stateN: s ? s[0] : 0, ...(pos && { role: role ? pos : null }) };
  }).sort((a, b) => b.score - a.score);
  const after = places(moved);
  return moved.map(r => ({ ...r, up: Math.max(0, before.get(r.key) - after.get(r.key) || 0) }));
}

/** One plain line on what the state did to a row, or "". */
function stateWhy(r, state) {
  if (!state || r.shift === undefined) return "";
  const as = r.role ? ` as ${POS_NAME[r.role]}` : "", all = r.role === null && !r.thin;   // whose numbers these are
  const buys = () => `${r.stateN.toLocaleString("en-GB")} buys${all ? ", all roles" : ""}`;
  const why = r.thin ? `not enough games when ${state}`
    : r.shift ? `does ${r.shift > 0 ? "better" : "worse"} than usual${as} when ${state} (${signedTenths(r.shift)}, ${buys()})`
    : r.up ? `items that were above it drop when ${state}${all ? " (all roles)" : ""}`
    : all ? `same as usual when ${state} (${buys()})` : "";
  const line = r.up ? `Up ${r.up}: ${why}` : why;
  return line.charAt(0).toUpperCase() + line.slice(1);
}

/** The enemy part of a row as shown: tags = effects big enough to name (with minBuys or more), rest = all the others
    added together. So usual + tags + rest + state shift = score, on the page, the example box and the games report. */
function enemyParts(r, minBuys = 1) {
  const tags = r.adj.filter(a => a.n >= minBuys && Math.abs(a.v) >= SHOWN_ADJUST);
  return { tags, rest: r.adj.reduce((s, a) => s + (tags.includes(a) ? 0 : a.v), 0) };
}

/** Scored rows that are in none of the three lists, in the order given (best first), so no item vanishes silently. */
function otherRows(rows, { core, best, rare }) {
  const listed = new Set([...core, ...best, ...rare]);
  return rows.filter(r => !listed.has(r));
}

const hasMinute = r => Number.isFinite(r.minute) && r.minute > 0;

/** The shown item players usually buy first, or null when a line would add nothing:
    fewer than 2 rows have a usual minute, or #1 in the list is already (one of) the earliest. */
function buyFirst(rows) {
  const timed = rows.filter(hasMinute), at = r => Math.round(r.minute);
  if (timed.length < 2) return null;
  const first = timed.reduce((a, b) => (b.minute < a.minute ? b : a));
  return hasMinute(rows[0]) && at(rows[0]) <= at(first) ? null : first;
}

/** Rows under headings by their usual buy minute. No minute chosen: one unnamed group. Scores don't change. */
function groupByMinute(rows, minute) {
  if (minute == null) return [["", rows]];
  const known = hasMinute, at = r => Math.round(r.minute);
  return [["Around now", rows.filter(r => known(r) && at(r) >= minute - 5 && at(r) <= minute + 10)],
          ["Later", rows.filter(r => known(r) && at(r) > minute + 10)],
          ["Usually bought earlier", rows.filter(r => known(r) && at(r) < minute - 5)],
          ["No usual buy time", rows.filter(r => !known(r))]].filter(g => g[1].length);
}

/** +/- on the minute: steps of 5 up to 90, below 5 is "no minute". */
function stepMinute(minute, dir) {
  if (minute == null) return dir > 0 ? 10 : null;
  const next = Math.min(90, minute + 5 * dir);
  return next < 5 ? null : next;
}

/** The saved game for this lineup, or a fresh one (a new lineup starts over). */
function loadGame(raw, picks) {
  try {
    const g = JSON.parse(raw);
    if (g && g.picks === picks && Array.isArray(g.bought))
      return { picks, bought: g.bought, state: Object.hasOwn(STATES, g.state) ? g.state : null, minute: Number.isFinite(g.minute) ? g.minute : null };
  } catch { /* nothing saved, or junk */ }
  return { picks, bought: [], state: null, minute: null };
}
const gameUsed = g => !!(g.bought.length || g.state || g.minute != null);
// A reload may redraw the build by itself only when that costs nothing: a founder, or the lineup already paid for today.
const canRestore = (game, lastPaid, premium) => gameUsed(game) && (premium || game.picks === lastPaid);

// A shared full link draws its build on load. A new lineup costs a use, so only arriving by the link may spend one:
// never a reload or Back.
const mayAutoBuild = (nav, premium, repeat, left) => premium || repeat || (nav === "navigate" && left > 0);

/** The player's recent heroes against these enemies, best first. score: mean over enemies of (win rate against that
    enemy minus the hero's usual), in points; pairs under 100 games are skipped (C = /assets/compare-data.json). */
function myHeroes(C, games, enemyIds) {
  const played = new Map();
  games.forEach(g => played.set(g.hero, (played.get(g.hero) || 0) + 1));
  return [...played].flatMap(([id, n]) => {
    if (enemyIds.includes(id) || !C.heroes[id]) return [];
    const diffs = enemyIds.map(e => C.h2h[`${id}|${e}`]).filter(p => p && p[0] >= SOLID_BUYS).map(p => p[1] - C.heroes[id][3]);
    return diffs.length ? [{ id, played: n, known: diffs.length, score: diffs.reduce((s, v) => s + v, 0) / diffs.length }] : [];
  }).sort((a, b) => b.score - a.score || b.played - a.played).slice(0, 5);
}

/** The signed-in player's games and habit, or null (signed out: no call at all; slow, failed, private or no games). */
async function recentPlay(signedIn, get) {
  if (!signedIn) return null;
  try {
    const r = await get("/api/games", { credentials: "same-origin", signal: AbortSignal.timeout(8000) });
    const d = r.ok ? await r.json() : null;
    const games = d && !d.private ? [...(d.games || []), ...(d.locked || [])] : [];
    return games.length ? { games, habit: d.habit || null } : null;
  } catch { return null; }
}

/** usual: report.json's [minute, buys] for this hero, role and item; without it that part is left out. */
const habitLine = (h, name, usual) =>
  `${name} late in ${h.late} of your last ${h.of}.` + (usual ? ` Usual here: ${usual[0]} min.` : "");

/** "Keep screen on": holds a screen wake lock only while the switch is on, the panel is open and the tab is visible.
    The browser drops the lock on a hidden tab, so it is asked for again on return. store: () => localStorage. */
function screenLock(wakeLock, doc, isOpen, store, refused) {
  const KEY = "dwpa-keep-screen-on";
  let on = false, lock = null, asking = false, hides = 0;
  const save = () => { try { store().setItem(KEY, on ? "1" : "0"); } catch { /* private window */ } };
  try { on = store().getItem(KEY) === "1"; } catch { /* private window */ }
  const wanted = () => on && isOpen() && doc.visibilityState === "visible";
  async function sync() {
    if (!wakeLock) return;
    if (!wanted()) { const held = lock; lock = null; held?.release().catch(() => {}); return; }
    if (lock || asking) return;
    asking = true;
    const before = hides;
    try {
      const got = await wakeLock.request("screen");
      if (!wanted()) got.release().catch(() => {});
      else { lock = got; got.addEventListener("release", () => { if (lock === got) { lock = null; sync(); } }); }
    } catch {
      if (hides !== before) { asking = false; return sync(); }   // the tab was hidden meanwhile: not a refusal
      if (wanted()) { on = false; save(); refused(); }   // low battery and the like; don't ask again on reload
    }
    asking = false;
  }
  doc.addEventListener("visibilitychange", () => { if (doc.visibilityState !== "visible") hides++; sync(); });
  return {
    supported: !!wakeLock, sync, get on() { return on; },
    set(value) {
      on = value;
      save();
      return sync();
    },
  };
}

/* Back to /draft/: the answer is drawn after the page loads, too late for the browser to restore the scroll itself.
   saved is [address query, scrollY] from when the page was left. A fresh visit or another lineup gets null. */
function savedScroll(saved, search, nav) {
  try { const [q, y] = JSON.parse(saved); return nav === "back_forward" && q === search && y > 0 ? y : null; } catch { return null; }
}

if (typeof module !== "undefined") module.exports = { topItems, savedScroll, screenLock, myHeroes, recentPlay, habitLine, vsAverages, scoreDraft, itemTier, groupRows, signedTenths, parsePicks, defaultRole, refocusAfterRemove, copyLink, POS_NAME,
  applyState, stateWhy, enemyParts, otherRows, buyFirst, groupByMinute, stepMinute, loadGame, canRestore, mayAutoBuild, loadLast };

if (typeof document !== "undefined" && document.getElementById("draft")) (async () => {   // /me/ loads this file for scoreDraft only
  const root = document.getElementById("draft");
  const FREE = Number(root.dataset.free), KEY = "dwpa-draft-uses";
  const $ = s => document.querySelector(s);
  const go = $("#go"), out = $("#out"), quota = $("#quota"), limit = $("#limit");
  const GAME = "dwpa-draft-game";
  const savedGame = () => { try { return sessionStorage.getItem(GAME); } catch { return null; } };
  const picksKey = () => [mine && mine.id, ...enemies.map(h => h.id).sort((a, b) => a - b)].join(",");

  const today = () => new Date().toISOString().slice(0, 10);
  function saved() { try { const u = JSON.parse(localStorage.getItem(KEY) || "{}"); return u.d === today() ? u : {}; } catch { return {}; } }
  const uses = () => { const { n } = saved(); return Number.isInteger(n) && n >= 0 ? n : 0; };
  // Every lineup built today (one string in the old saved shape). Any of them again (a second press, a reload, going back) is free.
  const built = () => { const { k } = saved(); return Array.isArray(k) ? k : typeof k === "string" ? [k] : []; };
  function spend(picks) { try { localStorage.setItem(KEY, JSON.stringify({ d: today(), n: uses() + 1, k: [...built(), picks].slice(-FREE) })); } catch { /* private window */ } }
  const paid = picks => built().includes(picks);
  let premium = false;   // set from /api/me below: founders skip the daily limit
  const left = () => (premium ? Infinity : Math.max(0, FREE - uses()));
  // The star is drawn (.vm-star in jarvis.css): the display font has no ★ glyph, it showed as an empty box.
  const star = () => { const s = el("span", "vm vm-star"); s.setAttribute("aria-hidden", "true"); return s; };
  const drawQuota = () => {
    const eg = $(".draft-eg");   // another hero's example: gone once the visitor picks; the locked panel has a button for it
    if (eg) eg.hidden = !!(mine || enemies.length);
    if (premium) { quota.replaceChildren(star(), " Founder: unlimited Counter items"); return; }
    const more = el("a");
    more.href = "/premium/";
    more.append(star(), " Founders: unlimited");   // star inside, so the two never wrap apart
    quota.replaceChildren((left() > 0 ? `${left()} of ${FREE} free Counter items uses left today` : "No free Counter items uses left today") + " · ",
                          more);
  };
  // Only ask /api/me when the wpa_hint cookie says a session exists. Always fresh (not the 5-minute nav cache),
  // so a founder who just paid gets unlimited counter builds straight away.
  const signedIn = /(?:^|;\s*)wpa_hint=1/.test(document.cookie);
  const planCheck = !signedIn ? Promise.resolve() : fetch("/api/me", { credentials: "same-origin", signal: AbortSignal.timeout(8000) })   // Go waits for this
    .then(r => r.json()).then(d => { premium = !!(d && d.signedIn && d.user && d.user.plan === "premium"); })
    .catch(() => { /* stay on the free limit */ });
  let recent = null, pairs = null, pairsAsked = false, usual = null, usualAsked = false;
  let redraw = null;   // redraws the build on screen when the habit or its usual minute arrives late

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
  const unreserve = () => root.parentNode.classList.remove("full");   // gives back the room held for a full link's answer
  quota.textContent = "Loading draft data…";
  let D;
  try {
    const response = await fetch("/data/draft.json");
    if (!response.ok) throw new Error(String(response.status));
    D = await response.json();
    // Per-role item numbers (built with the site). Missing is fine: every role then shows the all-role numbers.
    const split = await fetch("/data/draft-roles.json").then(r => (r.ok ? r.json() : null)).catch(() => null);
    D.roles = split?.roles || {};
    D.all = split?.all || {};
  } catch {
    quota.textContent = "";
    unreserve();
    ready();
    out.append(el("p", "muted", "The draft data didn't load. Refresh the page to try again."));
    return;
  }

  const H = new Map(D.heroes.map(h => [h[0], { id: h[0], name: h[1], slug: h[2], img: h[3], aliases: h[4] }]));
  const bySlug = new Map([...H.values()].map(h => [h.slug, h]));
  const params = new URLSearchParams(location.search);
  let { mine, enemies, pos } = parsePicks(params, bySlug);
  let posManual = !!pos;   // a role from the link or a click sticks; otherwise it follows the hero's most played one
  const LAST = "dwpa-draft-last";
  let last = null;
  try { last = loadLast(localStorage.getItem(LAST), H); } catch { /* storage blocked */ }
  // Prefill from last time, only where the address names no hero. It is not a link: it never sets posManual or builds.
  let prefilled = !params.get("hero") && !!last && !enemies.includes(last.hero);
  if (prefilled) mine = last.hero;
  const usualRole = () => (!mine ? null : (last && last.hero === mine && last.pos) || defaultRole(D, mine.id));
  if (mine && !pos) pos = prefilled ? usualRole() : defaultRole(D, mine.id);
  function remember() {
    if (!mine) return;
    last = { hero: mine, pos };
    try { localStorage.setItem(LAST, JSON.stringify({ h: mine.id, p: pos })); } catch { /* storage blocked */ }
  }

  function sync() {
    const p = new URLSearchParams();
    // An untouched prefill stays out of the address: reopening that address would count as a full link and build.
    if (mine && !prefilled) p.set("hero", mine.slug);
    if (mine && pos && !prefilled) p.set("pos", pos);
    if (enemies.length) p.set("vs", enemies.map(h => h.slug).join(","));
    history.replaceState(null, "", p.toString() ? `?${p}` : location.pathname);
  }
  function forget() {   // a removed or cleared hero stays gone after a reload
    last = null;
    try { localStorage.removeItem(LAST); } catch { /* storage blocked */ }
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
  function changed() {
    out.innerHTML = ""; limit.hidden = true; prefilled = false; if (!posManual) pos = usualRole(); remember(); drawPicks();
    if (!gameUsed(loadGame(savedGame(), picksKey()))) { try { sessionStorage.removeItem(GAME); } catch { /* private window */ } }
  }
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
    // the role fills itself in from the hero: say why that one is lit
    if (roleGames() && pos === defaultRole(D, mine.id)) note.textContent += ` It is ${mine.name}'s most played role.`;
  }
  document.querySelectorAll("#roles button").forEach(b => b.addEventListener("click", () => {
    pos = b.dataset.pos; posManual = true; changed();
  }));
  // On phones Recommend sticks to the bottom, but never on top of the enemy picker (chips or, with none, the search box).
  function pin() {
    const row = go.parentNode;
    row.classList.toggle("unpin", $("#enemies").parentNode.getBoundingClientRect().bottom > innerHeight - row.offsetHeight);
  }
  addEventListener("scroll", pin, { passive: true });
  addEventListener("resize", pin);
  function drawPicks() {
    const m = $("#mine");
    m.innerHTML = "";
    if (mine) m.append(chip(mine, () => { mine = null; forget(); changed(); }));
    $("#mine-box").hidden = !!mine;
    if (prefilled && mine) m.append(button("btn line", "Change", () => { mine = null; changed(); $("#q-mine").focus(); }));
    const en = $("#enemies");
    en.innerHTML = "";
    enemies.forEach((h, i) => en.append(chip(h, () => { enemies.splice(i, 1); changed(); })));
    $("#enemy-box").hidden = enemies.length >= 5;
    $("#ecount").textContent = `${enemies.length} of 5`;
    $("#clear").hidden = !mine && !enemies.length;
    const example = $("#try");
    if (example) example.hidden = !!(mine || enemies.length);
    go.disabled = !mine || !pos;
    $("#go-why").hidden = !go.disabled;
    $("#go-why").textContent = `Pick your ${!mine ? (pos ? "hero" : "hero and role") : "role"} first.`;
    drawRoles();
    sync();
    $("#share-row").hidden = !mine && !enemies.length;
    $("#share-url").hidden = true;
    $("#share-status").textContent = "";
    drawQuota();
    drawMine();
    pin();
  }

  const mineBox = el("section", "pick mine-rank"), mineList = el("ul"), mineNote = el("p", "faint");
  const mineTitle = el("h3", null, "Your heroes against this lineup");
  mineTitle.id = "mine-rank-h";
  mineBox.setAttribute("aria-labelledby", mineTitle.id);
  mineBox.hidden = true;
  mineBox.append(mineTitle, mineList, mineNote);
  root.querySelector(".draft-from").before(mineBox);   // under the buttons, so arriving late never moves them
  function drawMine() {
    if (!recent || !enemies.length) { mineBox.hidden = true; return; }
    if (!pairs) {
      if (!pairsAsked) fetch("/assets/compare-data.json").then(r => (r.ok ? r.json() : null)).then(j => { pairs = j; if (j) drawMine(); }).catch(() => {});
      pairsAsked = true;
      return;
    }
    const rows = myHeroes(pairs, recent.games, enemies.map(h => h.id)).filter(r => H.has(r.id));
    mineBox.hidden = !rows.length;
    mineList.replaceChildren(...rows.map(r => {
      const h = H.get(r.id), li = el("li"), text = el("span", "mr-name"), score = Math.round(r.score * 10);
      const b = button("", null, () => {
        mine = h; changed();
        mineList.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
      });
      b.setAttribute("aria-pressed", String(!!mine && mine.id === h.id));
      text.append(el("b", null, h.name), el("span", "faint", `played ${r.played} ${r.played === 1 ? "time" : "times"} lately`
        + (r.known < enemies.length ? `, ${r.known} of ${enemies.length} enemies counted` : "")));
      const sc = el("b", `mr-score ${score > 0 ? "helps" : score < 0 ? "hurts" : ""}`, signedTenths(score).replace("%", ""));
      sc.append(el("span", "sr-only", " points"));
      b.append(heroImg(h, 44), text, sc);
      li.append(b);
      return li;
    }));
    mineNote.textContent = "Points above or below each hero's usual win rate: the average of single matchups, not a lineup win rate.";
  }
  recentPlay(signedIn, (url, opts) => fetch(url, opts)).then(r => {
    recent = r;
    if (r) { drawMine(); redraw?.(); }
  });
  function picker(inputId, listId, choose, taken) {
    const input = $(inputId);
    combo(input, $(listId), {
      options: text => searchMatches([...H.values()].filter(h => !taken().includes(h.id)), text),   // site.js: the site search's ranking
      draw: heroRow,
      choose: h => {
        input.value = "";
        choose(h);
        changed();
        const next = $("#q-enemy");
        if (!next.closest("[hidden]")) { next.focus(); next.scrollIntoView({ block: "nearest" }); }   // clear of the sticky Recommend bar on phones
        else if (!go.disabled) go.focus();
      },
      empty: "No hero by that name",
      picked: () => [...H.values()].filter(h => taken().includes(h.id)), pickedAs: "picked",
    });
  }
  picker("#q-mine", "#r-mine", h => { mine = h; }, () => enemies.map(h => h.id));
  picker("#q-enemy", "#r-enemy", h => { enemies.push(h); }, () => [...(mine ? [mine.id] : []), ...enemies.map(h => h.id)]);
  $("#clear").addEventListener("click", () => { mine = null; enemies = []; pos = null; posManual = false; forget(); changed(); $("#q-mine").focus(); });

  // The address bar already holds the share link (sync() keeps it up to date).
  $("#share").addEventListener("click", () => (prefilled = false, sync(), copyLink(location.href, navigator.clipboard, $("#share-url"), text => { $("#share-status").textContent = text; })));

  function confidence(n) {
    return n >= 300 ? ["solid", "Plenty of games"] : n >= SOLID_BUYS ? ["fair", "Fair sample"] : ["early", "Early sign"];
  }
  function recs(rows, start, game) {
    const ol = el("ol", "recs");
    ol.start = start;
    rows.forEach((r, i) => {
      const it = D.items[r.key];
      if (!it) return;   // rec key missing from the item table: skip it rather than stop the list
      const li = el("li", "rec"), [level, label] = confidence(r.n);
      li.dataset.key = r.key; li.tabIndex = -1;   // the answer strip jumps here
      const img = el("img");
      img.src = it[1]; img.alt = ""; img.width = 44; img.height = 32; img.loading = "lazy";
      const name = el("div", "rn"), top = el("span", "rnm");
      const buy = el("button", "got");   // stretched over the row by CSS: tap the item = bought
      buy.type = "button"; buy.dataset.key = r.key;
      buy.append(el("b", null, it[0]), el("span", "sr-only", ": mark as bought"));
      top.append(buy);
      if (recent?.habit?.key === r.key) top.append(el("span", "habit-tag", "Your habit"));
      // when players buy it, so a ranked list still answers "buy it when?"
      if (Number.isFinite(r.minute) && r.minute > 0) top.append(el("span", "when", `bought ~${Math.round(r.minute)} min`));
      if (r.tier === "core") top.append(el("span", "when", `in about ${Math.round(Math.min(r.share, 1) * 100)}% of games`));
      name.append(top, el("span", `conf ${level}`,
        `${label} · ${r.n.toLocaleString("en-GB")} buys${r.fallback ? " · all roles" : ""}`));
      const why = stateWhy(r, game.state);
      if (why) name.append(el("span", "why", why));
      const sc = el("div", `rs ${r.score > 0 ? "helps" : r.score < 0 ? "hurts" : ""}`);
      sc.append(el("b", null, signedTenths(r.score)));
      if (enemies.length || r.shift) sc.append(el("span", null, `all buys ${signedTenths(r.base)}`));
      const chips = el("div", "adj");
      const { tags, rest } = enemyParts(r);
      tags.forEach(a => {
        const hero = H.get(Number(a.id));
        const ch = el("span", `ac ${a.v > 0 ? "helps" : "hurts"}${a.n < SOLID_BUYS ? " weak" : ""}`);
        ch.title = `${a.n} buys of ${it[0]} against ${hero.name}`;
        ch.append(heroImg(hero, 28), signedTenths(a.v));
        chips.append(ch);
      });
      if (rest) chips.append(el("span", `ac rest ${rest > 0 ? "helps" : "hurts"}`, `other enemies ${signedTenths(rest)}`));
      li.append(el("span", "rk", String(start + i)), img, name, sc, chips);
      ol.append(li);
    });
    return ol;
  }

  // In place of the ranking: what's locked, when it's free again and the free pages. Never any of the ranking itself.
  function drawLimit(fromLink) {
    const n = scoreDraft(D, mine.id, enemies.map(h => h.id), pos).length, role = POS_NAME[pos].slice(6).toLowerCase();
    const names = enemies.map(h => h.name).join(", ");
    $("#limit-h").textContent = names ? `${mine.name} vs ${names}` : `${mine.name} ${role}: best items`;
    $("#limit-what").textContent = !n ? `Not enough games on ${mine.name} to rank items yet.`
      : `${fromLink ? `You've used today's ${FREE} free builds, so the lineup in this link is locked` : "Locked"}: ${n} item${n === 1 ? "" : "s"} ranked for ${mine.name} ${role}${names ? " against this lineup" : ""}, with scores and the number of buys behind each.`;
    const back = new Date();
    back.setUTCHours(24, 0, 0, 0);   // uses() counts by the UTC day
    $("#limit-back").textContent = `Your ${FREE} free builds come back at ${back.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })} your time (midnight UTC).`;
    const pairs = enemies.map(h => [[mine.slug, h.slug].sort().join("-vs-"), h.name]).filter(([p]) => D.pairs?.includes(p));
    $("#limit-free").replaceChildren(...[[`/heroes/${mine.slug}/`, `${mine.name} hero page`], ...pairs.map(([p, name]) => [`/compare/${p}/`, `${mine.name} vs ${name}`])]
      .map(([href, text]) => { const li = el("li"), a = el("a", null, text); a.href = href; li.append(a); return li; }));
    $("#limit-eg").hidden = !$(".draft-eg")?.hidden;
    limit.hidden = false;
  }
  $("#limit-eg").addEventListener("click", () => {
    const eg = $(".draft-eg");
    eg.hidden = false; $("#limit-eg").hidden = true;
    eg.tabIndex = -1; eg.focus();
  });

  go.addEventListener("click", async () => {
    await planCheck;
    prefilled = false; sync(); remember();
    out.innerHTML = "";
    limit.hidden = true;
    if (!left() && !paid(picksKey())) {
      drawLimit();
      $("#limit-h").focus({ preventScroll: true });
      limit.scrollIntoView({ block: "nearest" });
      return;
    }
    if (!draft()) return;
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    out.querySelector("h2")?.focus({ preventScroll: true });
    out.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
  });

  // Recommend and a shared link: one free use for a new lineup, none for the same one again. Callers check the allowance.
  function draft() {
    const picks = picksKey(), repeat = !premium && paid(picks);
    if (!showBuild()) return false;
    if (!premium && !repeat) spend(picks);
    drawQuota();
    return true;
  }

  const hint = (on, text) => (on
    ? "The big number is the win chance the item adds against these enemies, in points. The small hero tags show who pushes it up or down; smaller effects are added together as other enemies."
    : "The big number is the win chance the item adds, in points: +2.0 turns a 50% game into 52%.") + text;

  let wakeRefused = null;
  const wake = screenLock(navigator.wakeLock, document, () => !!out.querySelector(".play"), () => localStorage, () => wakeRefused?.());
  new MutationObserver(() => wake.sync()).observe(out, { childList: true });   // panel drawn or cleared

  // Draws the answer for the current picks. Never spends a free use by itself.
  function showBuild() {
    out.innerHTML = "";
    const scored = scoreDraft(D, mine.id, enemies.map(h => h.id), pos);
    if (!scored.length) { out.append(el("p", "muted", `Not enough games on ${mine.name} yet. More data is on the way.`)); return false; }
    // "Sniper mid", the enemy pictures, then their names in one line.
    const h2 = el("h2", "answer-h", `${mine.name} ${POS_NAME[pos].slice(6).toLowerCase()}${enemies.length ? "" : ": best items"}`);
    h2.tabIndex = -1;
    if (enemies.length) {
      const foes = el("span", "foes");
      foes.append(...enemies.map(h => { const i = heroImg(h, 56); i.loading = "eager"; return i; }));
      h2.append(foes, el("span", "foe-names", ` against ${enemies.map(h => h.name).join(", ")}`));
    }
    out.append(h2);
    const guide = el("div", "dg-slot");   // one node for this build: redraws move it, never make a second
    playingNow(scored, guide);
    const after = el("p", "faint wayon"), me = el("a", null, "After the game, grade your items");
    me.href = "/me/";
    after.append(me);
    out.append(after);
    if (typeof window !== "undefined") window.dotawpaGuide?.({ hero: mine, enemies: [...enemies], pos, premium, out: guide, items: D.items });   // guide.js: the Dota 2 build download
    return true;
  }

  function button(cls, text, onClick) {
    const b = el("button", cls, text);
    b.type = "button"; b.addEventListener("click", onClick);
    return b;
  }

  function playingNow(scored, guide) {
    const heroId = mine.id, game = loadGame(savedGame(), picksKey());
    let ing = null, load = "";   // load: "", "loading" or "failed"
    const panel = el("details", "play"), head = el("summary"), answer = el("div", "answer"), list = el("div", "build"), say = el("p", "sr-only"), note = el("p", "faint load");
    panel.setAttribute("aria-labelledby", "play-h");
    const title = el("h3", null, "Playing now");
    title.id = "play-h";
    const chosen = el("span");
    head.append(title, chosen);
    panel.open = gameUsed(game);   // back mid-game: the controls are already out
    say.setAttribute("role", "status");
    list.setAttribute("aria-live", "off");   // #out is live: only `say` speaks when the list is redrawn

    const states = el("div", "tool-chips states");
    states.setAttribute("role", "group"); states.setAttribute("aria-label", "Your team's net worth against theirs");
    for (const [state, lead] of Object.entries(STATES)) {
      const b = button("", null, () => {
        game.state = game.state === state && load !== "failed" ? null : state;
        if (game.state && !ing) fetchState(); else update();
      });
      b.dataset.state = state;
      b.append(el("b", null, state[0].toUpperCase() + state.slice(1)), el("span", null, lead));
      states.append(b);
    }
    const retry = button("btn line", "Try again", () => { states.querySelector(`[data-state="${game.state}"]`).focus(); fetchState(); });

    const clock = el("div", "clock"), at = el("span");
    clock.setAttribute("role", "group"); clock.setAttribute("aria-label", "Game minute");
    const [less, more] = [["−", -1, "5 minutes earlier"], ["+", 1, "5 minutes later"]].map(([sign, dir, label]) => {
      const b = button("btn line", sign, () => { game.minute = stepMinute(game.minute, dir); update(); });
      b.setAttribute("aria-label", label);
      return b;
    });
    clock.append(less, at, more);
    const have = el("div", "have");
    const habit = el("p", "habit");
    habit.hidden = true;
    panel.append(head, habit, el("p", "muted", "Tap an item when you buy it."), states, note, retry, clock);
    if (wake.supported) {
      const awake = el("div"), label = el("label", "awake"), box = el("input"), no = el("p", "faint");
      box.type = "checkbox"; box.checked = wake.on;
      box.addEventListener("change", () => { no.textContent = ""; wake.set(box.checked); });
      no.setAttribute("role", "status");
      wakeRefused = () => { box.checked = false; no.textContent = "Couldn't keep the screen on. Low battery can stop it."; };
      label.append(box, "Keep screen on");
      awake.append(label, no);
      panel.append(awake);
    }
    // The summary box is the answer; the full cards and the method each sit in one closed fold.
    const fold = el("details", "xp"), how = el("details", "xp");
    fold.append(el("summary", null, "Show details"), list);
    how.append(el("summary", null, "How we score this"));
    how.append(el("p", "faint", "This list covers items from 1,900 gold up. For invisible enemies, think of Dust and Sentry Wards."));
    how.append(el("p", "muted", hint(enemies.length, " The bars show how many games back it: three for plenty, two for a fair sample, one for an early sign.")));
    how.append(el("p", "faint", "Score = win chance the item adds in the 5 minutes after buying it, on this hero in this role (items with few games in the role use the all-role number, tagged all roles), plus how much better or worse it does against each enemy than items usually do (faded = under 100 buys). Small samples are pulled toward zero, so thin numbers stay modest. Not cause and effect. \"All buys\" is the item on this hero before enemies, bought in any order. A hero page's core build counts only games with one exact order, so its % can differ."));
    how.append(el("p", "faint", "Behind, even and ahead compare how an item did when bought at that team net worth lead with how it did overall, "
      + `on this hero as ${POS_NAME[pos]}. Where that role has under 100 buys, the row uses all roles together and says so. `
      + "Only 100+ games move a score. The minute only groups by usual buy time. Not cause and effect."));
    panel.addEventListener("toggle", () => { if (panel.open) fold.open = true; });   // "tap an item" needs the cards
    fold.open = gameUsed(game);
    out.append(answer, el("p", "faint", "Not cause and effect."), panel, have, fold, say, guide, how);   // "You have" and the announcer work with the panel folded

    async function fetchState() {
      load = "loading"; update();
      try {
        const r = await fetch(`/data/ingame/${heroId}.json`, { signal: AbortSignal.timeout(8000) });
        if (!r.ok) throw new Error(String(r.status));
        ing = await r.json(); load = "";
      } catch { load = "failed"; }
      if (panel.isConnected) update();
    }

    function drawHabit() {
      const h = recent?.habit;
      habit.hidden = !h || !scored.some(r => r.key === h.key);
      if (habit.hidden) return;
      if (!usualAsked) fetch("/data/report.json").then(r => (r.ok ? r.json() : null)).then(j => { usual = j; if (j) redraw?.(); }).catch(() => {});
      usualAsked = true;
      habit.replaceChildren(el("b", null, "Your habit:"), ` ${habitLine(h, D.items[h.key][0], usual && usualRow(usual.pos_minutes, heroId, pos, h.key))}`);
    }

    function draw() {
      drawHabit();
      const shown = load === "failed" ? null : game.state;
      states.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.state === shown)));
      note.textContent = load === "loading" ? "Loading numbers for this hero…"
        : load === "failed" ? "The behind, even and ahead numbers didn't load. The list below doesn't use them." : "";
      note.hidden = !load;
      retry.hidden = load !== "failed";
      at.textContent = game.minute == null ? "Any minute" : `Minute ${game.minute}`;
      chosen.textContent = [shown && shown[0].toUpperCase() + shown.slice(1), game.minute != null && `Minute ${game.minute}`].filter(Boolean).join(", ")
        || "Behind, even or ahead?";
      less.setAttribute("aria-disabled", String(game.minute == null));
      more.setAttribute("aria-disabled", String(game.minute === 90));

      const owned = scored.filter(r => game.bought.includes(r.key));
      have.hidden = !owned.length;
      have.replaceChildren(el("b", null, "You have"), ...owned.map(r => {
        const b = button("owned", null, () => {
          game.bought = game.bought.filter(k => k !== r.key);
          update();
          focusItem(r.key);
        });
        const img = el("img");
        img.src = D.items[r.key][1]; img.alt = ""; img.width = 33; img.height = 24;
        b.append(img, D.items[r.key][0], el("span", "sr-only", ": put back"));
        if (recent?.habit?.key === r.key) b.append(el("span", "habit-tag", "Your habit"));
        return b;
      }));

      const rows = applyState(scored.filter(r => !game.bought.includes(r.key)), ing, game.state, pos);
      const { core, best, rare } = groupRows(rows);
      list.replaceChildren();
      drawAnswer(core, best, game.minute == null ? best : groupByMinute([...core, ...best], game.minute).flatMap(g => g[1]).filter(r => best.includes(r)));
      let n = 1;
      const add = (head, group) => {
        if (!group.length) return;
        if (head) list.append(el("h3", null, head));
        list.append(recs(group, n, game));
        n += group.length;
      };
      // core is already in buying order; with a minute chosen, the headings say when
      const first = game.minute == null && !core.length && buyFirst(best);
      if (first) list.append(el("p", "muted", `Usually bought first: ${D.items[first.key][0]}, around ${Math.round(first.minute)} min. `
        + "The list below is ordered by how much each item helps."));
      if (game.minute == null) {
        add(`What players usually buy on ${mine.name}`, core);
        add(enemies.length ? "Best additions against them" : "Other items that help most", best);
      } else for (const [head, group] of groupByMinute([...core, ...best], game.minute)) add(head, group);
      add("Situational, few players buy it", rare);
      const others = otherRows(rows, { core, best, rare });
      if (others.length) {
        const more = el("details", "xp others"), ul = el("ul");
        for (const r of others) {
          const score = el("span", `rs ${r.score > 0 ? "helps" : r.score < 0 ? "hurts" : ""}`);
          score.append(el("b", null, signedTenths(r.score)));
          const li = el("li");
          li.append(el("span", null, D.items[r.key][0]), score);
          ul.append(li);
        }
        more.append(el("summary", null, `Other items looked at (${others.length})`), ul);
        list.append(more);
      }
      if (n === 1) list.append(el("p", "muted", rows.length ? "No other item to suggest here." : "You have every item we can rank here."));
      list.querySelector(".rec")?.classList.add("next");
      list.querySelectorAll(".got").forEach(b => b.addEventListener("click", () => {
        game.bought.push(b.dataset.key);
        update();
        focusItem();
      }));
    }

    /** The core build first (buying order), then the top 3 of "Best additions against them" that clearly help
        (a plus score from 100+ buys), in the list's own order. Each row says how many buys are behind it. */
    function drawAnswer(core, best, shown) {
      const top = topItems(shown);
      const strip = (head, label, rows, note) => {
        const ol = el("ol");
        ol.setAttribute("aria-label", label);
        for (const r of rows) {
          const li = el("li"), name = el("span", "an-name"), img = el("img");
          const b = button("", null, () => {
            const row = [...list.querySelectorAll(".rec")].find(x => x.dataset.key === r.key);
            fold.open = true;
            row.focus({ preventScroll: true });
            row.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
          });
          img.src = D.items[r.key][1]; img.alt = ""; img.width = 44; img.height = 32;
          name.append(el("b", null, D.items[r.key][0]), el("span", "when", " " + (hasMinute(r) ? `~${Math.round(r.minute)} min · ` : "")
            + `${r.n.toLocaleString("en-GB")} buys${r.fallback ? " · all roles" : ""}`));
          b.append(img, name, el("b", `an-score${r.score < 0 ? " hurts" : ""}`, signedTenths(r.score)));
          li.append(b);
          ol.append(li);
        }
        answer.append(el("h3", null, head), ...(note ? [el("p", "faint", note)] : []), ol);
      };
      answer.replaceChildren();
      if (core.length) strip("What players usually buy", `What players usually buy on ${mine.name}`, core,
        enemies.length ? "The number is for this matchup." : "");
      if (top.length) strip(enemies.length ? "Best additions against them" : "Also helps",
        enemies.length ? "Top items against this lineup" : "Top items", top);
      const against = enemies.length ? " against this lineup" : "";
      if (!best.length) answer.append(el("p", "muted", `No item to rank${against} here.`));
      else if (!top.length) answer.append(el("p", "muted", `No item clearly helps${against}. The full list is under Show details.`));
      else if (top.length < 3) answer.append(el("p", "muted", `Only ${top.length === 1 ? "1 item clearly helps" : "2 items clearly help"}${against}.`));
    }

    function focusItem(key) {
      fold.open = true;
      ((key && list.querySelector(`.got[data-key="${key}"]`)) || list.querySelector(".got") || have.querySelector("button"))?.focus();
    }

    function update() {
      try {
        if (gameUsed(game)) sessionStorage.setItem(GAME, JSON.stringify(game));
        else sessionStorage.removeItem(GAME);
      } catch { /* private window */ }
      draw();
      const next = list.querySelector(".next b");
      say.textContent = next ? `Next: ${next.textContent}` : "Nothing left to buy.";
    }

    redraw = () => { if (panel.isConnected) draw(); };
    draw();
    if (game.state) fetchState();
  }

  if (enemies.length) {   // arrived with ?vs=: who you're up against goes first
    const pick = $("#enemies").parentNode;
    pick.classList.add("against");
    pick.querySelector("[data-enemy-title]").firstChild.textContent = "Against: ";
    root.prepend(pick);
  }
  drawPicks();
  // A shared full link: hero, role and an enemy all in the address. /draft/'s own example link only fills the picks.
  const link = !prefilled && posManual && mine && enemies.length && !document.referrer.startsWith(`${location.origin}/draft/`) && location.search;
  const nav = performance.getEntriesByType("navigation")[0]?.type;
  function openLink() {
    if (!link || link !== location.search || out.childElementCount) return;   // not a full link, or the picks changed
    const spent = !left() && !paid(picksKey());   // nothing free left: say so now, not after a tap
    if (spent) { drawLimit(true); unreserve(); $("#limit-h").focus({ preventScroll: true }); }   // focus: a screen reader hears the panel
    else if (!mayAutoBuild(nav, premium, paid(picksKey()), left()) || !draft()) return;
    // phones: the answer is below the fold. Only from the top of a fresh visit, so nothing moves under the reader.
    if (nav === "navigate" && !scrollY && matchMedia("(max-width: 639px)").matches) (spent ? limit : out).scrollIntoView({ behavior: "instant", block: spent ? "nearest" : "start" });
  }
  const PLACE = "dwpa-draft-scroll";
  addEventListener("pagehide", () => { try { sessionStorage.setItem(PLACE, JSON.stringify([location.search, scrollY])); } catch { /* private window */ } });
  if (!signedIn) { openLink(); unreserve(); }   // before the picks are unhidden: one paint
  ready();
  if (!mine && matchMedia("(pointer: fine)").matches) $("#q-mine").focus({ preventScroll: true });   // not on touch: the keyboard would cover the page
  planCheck.then(() => {
    if (premium) { limit.hidden = true; drawQuota(); }
    if (signedIn) openLink();   // a founder's plan has to be known first
    unreserve();
    if (!prefilled && mine && pos && !out.childElementCount && canRestore(loadGame(savedGame(), picksKey()), paid(picksKey()) ? picksKey() : null, premium)) showBuild();
    let y = null;
    try { y = savedScroll(sessionStorage.getItem(PLACE), location.search, nav); } catch { /* private window */ }
    if (y !== null) scrollTo({ top: y, behavior: "instant" });
  });
})();
