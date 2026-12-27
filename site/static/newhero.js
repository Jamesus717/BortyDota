/* "Hero to add to your pool": a hero you don't already list or play, by role. Free: one pick on /counter/, under
   My heroes. Founders: three picks in the hero pool coach on /me/ (heropool.js calls window.dotawpaNewHero), weighing
   the enemies met most. The maths is plain functions (tests/newhero.test.mjs).
   R = /data/report.json (role_strength["hero:pos"] = [games, win %, low, high, home]), C = /assets/compare-data.json. */
"use strict";
(() => {
  const FLOOR = 300;   // games a hero needs in a role (report_data.py MIN_ROLE_GAMES)
  const MIN_GAMES = 3; // your games in a role before it counts as yours
  const NOT_WIN = "A win rate is what happened in public games, not a promise you will win.";

  /* Heroes with enough games at pos that aren't in skip (hero ids as strings), and how many there are at all. */
  function candidates(R, pos, skip) {
    const all = Object.entries(R.role_strength || {}).flatMap(([key, [games, wr, lo, hi]]) => {
      const [id, p] = key.split(":");
      return Number(p) === Number(pos) && games >= FLOOR ? [{ id, games, wr, lo, hi }] : [];
    });
    return { total: all.length, list: all.filter(c => !skip.has(c.id)) };
  }
  const byScore = (a, b) => b.score - a.score || b.games - a.games || Number(a.id) - Number(b.id);

  /* The free pick: the highest low end of the win rate range. pick null: total says why. */
  function freePick(R, pos, skip) {
    const { total, list } = candidates(R, pos, skip);
    return { total, pick: list.map(c => ({ ...c, score: c.lo })).sort(byScore)[0] || null };
  }

  /* The role in the most games (a tie: the one played more recently), or null. */
  function mainRole(games) {
    const roles = new Map();
    for (const g of games) {
      if (!g.position) continue;
      const r = roles.get(g.position) || { pos: g.position, games: 0, last: 0 };
      roles.set(g.position, { pos: r.pos, games: r.games + 1, last: Math.max(r.last, g.start) });
    }
    return [...roles.values()].sort((a, b) => b.games - a.games || b.last - a.last)[0] || null;
  }

  /* Three picks for the most played role. Score: the low end of the role win rate, plus the average over the enemies
     met (weighted by times met) of the win rate against them minus the hero's usual; no public pair counts as 0.
     met = enemiesMet(games); skip: ids listed in My heroes. Heroes already played in these games are left out. */
  function founderPicks(R, C, games, met, skip) {
    const role = mainRole(games);
    if (!role || role.games < MIN_GAMES) return { role: null, picks: [] };
    const out = new Set([...skip, ...games.map(g => String(g.hero))]);
    const { total, list } = candidates(R, role.pos, out);
    const enemies = met.slice(0, 5), times = enemies.reduce((s, e) => s + e.n, 0);
    const picks = list.map(c => {
      const usual = C?.heroes?.[c.id]?.[3];
      const vs = enemies.filter(e => String(e.id) !== c.id).map(e => {
        const row = usual == null ? null : C.h2h[`${c.id}|${e.id}`];
        return { id: e.id, met: e.n, games: row ? row[0] : 0, wr: row ? row[1] : null, edge: row ? row[1] - usual : 0 };
      });
      return { ...c, vs, score: c.lo + (times ? vs.reduce((s, v) => s + v.met * v.edge, 0) / times : 0) };
    }).sort(byScore).slice(0, 3);
    return { role, total, enemies, picks };
  }

  const num = n => n.toLocaleString("en-GB");
  const stat = (c, pos) => `wins ${c.wr.toFixed(1)}% at pos ${pos} in ${num(c.games)} games ` +
    `(likely range ${c.lo.toFixed(1)}% to ${c.hi.toFixed(1)}%)`;
  const scopeLine = R => `Ranked games${R.scope ? `, ${R.scope}` : ""}.`;

  // The note's words for those enemies (met is most lost to first), also true when none of them has beaten you.
  const enemyWords = enemies => (enemies.some(e => e.n > e.won) ? "the enemies you've lost to most" : "the enemies you keep meeting");

  if (typeof module !== "undefined") module.exports = { candidates, freePick, mainRole, founderPicks, enemyWords, FLOOR };
  if (typeof window === "undefined") return;

  function el(tag, cls, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
  }
  const listed = known => new Set(loadPool(known));   // site.js: My heroes, kept in this browser

  /* Founders: three picks at the end of the hero pool panel. */
  let opened = false;   // the fold stays as it was when the kept games redraw the panel
  window.dotawpaNewHero = async (D, R, box, games) => {
    const part = el("div", "hpc-new");
    box.append(part);
    const C = await (window.dotawpaPairs ||= fetch("/assets/compare-data.json", { signal: AbortSignal.timeout(10000) })
      .then(r => (r.ok ? r.json() : null)).catch(() => null));
    const heroes = new Map(D.heroes.map(h => [String(h[0]), { name: h[1], slug: h[2], img: h[3] }]));
    const name = id => heroes.get(String(id))?.name || "Unknown hero";
    const { role, total, enemies, picks } = founderPicks(R, C, games, enemiesMet(games), listed(heroes));
    const head = el("h3", "hpc-title", "Heroes to add to your pool");
    const line = text => part.replaceChildren(head, el("p", "faint hpc-lead", text));
    if (!role) return line(`Not enough games with a known role yet: ${MIN_GAMES}+ in one role needed.`);
    if (!picks.length) return line(total ? `You already list or play every hero with enough games at pos ${role.pos}.`
      : `Not enough games at pos ${role.pos} to suggest a hero.`);
    const rows = picks.filter(c => heroes.has(c.id)).map(c => {
      const h = heroes.get(c.id), pic = el("img");
      pic.src = h.img; pic.alt = ""; pic.width = 64; pic.height = 36; pic.loading = "lazy";
      const vs = c.vs.map(v => el("span", "hpc-why", v.wr == null
        ? `Against ${name(v.id)} (met ${v.met} times): too few public games, not counted.`
        : `Against ${name(v.id)} (met ${v.met} times): wins ${v.wr.toFixed(1)}% in ${num(v.games)} public games, all roles.`));
      return el("li", "hpc-row", pic, el("div", "hpc-text", el("b", null, h.name), el("span", "hpc-why", `W${stat(c, role.pos).slice(1)}.`), ...vs));
    });
    const fold = el("details", "rg-more", el("summary", null, `Heroes to add to your pool (${rows.length})`),
      el("p", "faint hpc-lead", `For your most played role, pos ${role.pos} (${role.games} of your ${games.length} games). ` +
        `Heroes you haven't played in them or listed in My heroes.`),
      el("ul", "hpc-rows", ...rows),
      el("p", "faint hpc-note", `${scopeLine(R)} Ranked by the low end of the win rate range` +
        (!C ? "; matchups didn't load, so enemies aren't counted. " : enemies.length
          ? `, moved up or down by how the hero does against ${enemyWords(enemies)}. `
          : ". No enemy met 3+ times yet, so enemies aren't counted. ") + NOT_WIN));
    fold.open = opened;
    fold.addEventListener("toggle", () => { opened = fold.open; });
    part.replaceChildren(fold);
  };

  /* Free: pick a role, get one hero that isn't in My heroes. */
  const spot = document.querySelector("[data-newhero]");
  if (!spot) return;
  const select = el("select"), out = el("div"), label = el("label", "tool-sort", "Role", select);
  out.setAttribute("role", "status");
  select.style.minHeight = "44px";   // the tap target, without touching the page's css
  for (const [value, text] of [["", "Pick a role"], ...[1, 2, 3, 4, 5].map(p => [p, `Pos ${p}`])]) {
    const o = el("option", null, text);
    o.value = value;
    select.append(o);
  }
  let report = null;
  async function show() {
    const pos = select.value;
    if (!pos) return out.replaceChildren();
    report ||= fetch("/data/report.json").then(r => (r.ok ? r.json() : Promise.reject(new Error("report"))));
    let R;
    try { R = await report; } catch { report = null; return out.replaceChildren(el("p", null, "Couldn't load the numbers. Try again.")); }
    if (select.value !== pos) return;
    const heroes = new Map([...document.querySelectorAll("[data-hero-list] a")]
      .map(a => [a.dataset.id, { name: a.textContent.trim(), href: a.getAttribute("href") }]));
    const { total, pick } = freePick(R, pos, listed(heroes));
    const h = pick && heroes.get(pick.id);
    if (!h) return out.replaceChildren(el("p", null, total ? `Every hero with enough games at pos ${pos} is already in your list.`
      : `Not enough games at pos ${pos} to suggest a hero.`));
    const link = el("a", "btn line", `${h.name} matchups`);
    link.href = h.href;
    out.replaceChildren(el("p", null, el("b", null, h.name), ` ${stat(pick, pos)}.`), link,
      el("p", "faint", `${scopeLine(R)} Not in your list, and the highest low end of the range for this role. ${NOT_WIN}`));
  }
  const pool = spot.closest("[data-pool]"), redraw = () => { pool.drawn = show(); };   // site.js waits on drawn
  select.addEventListener("change", () => {
    try { history.replaceState({ ...history.state, role: select.value }, ""); } catch { /* refused: not kept */ }
    redraw();
  });
  pool.addEventListener("pool", redraw);   // site.js: the list changed
  spot.append(el("h2", null, "Hero to add to your pool"), label, out);
  if (["1", "2", "3", "4", "5"].includes(history.state?.role)) { select.value = history.state.role; redraw(); }
})();
