/* "Behind or ahead?": per game, at most one buy made 3k+ behind or ahead where our data favours another item
   than it does for the same buy when even. Pure; node tests it (tests/behind.test.mjs).
   behind() at the bottom draws it into the /me/ report.
   D, R as in report.js (D.roles from /data/draft-roles.json is optional), ing = {heroId: /data/ingame/<id>.json},
   games = /api/games entries with `leads`. The numbers are draft.js applyState's (100+ buys in the state) and
   the swap rule is report.js swapFor's (same job, similar price and minute, clear gap). */
"use strict";
(() => {
  const node = typeof require === "function";
  const draft = node ? require("./draft.js") : { applyState };
  const { coreBuys, eligibleScores, swapFor } = node ? require("./report.js") : window.dotawpaReportMaths;

  const LEAD = 3000;   // the data's limits (src/export_v2.py context_rows)
  const stateOf = lead => (lead < -LEAD ? "behind" : lead > LEAD ? "ahead" : "even");

  function finding(D, R, ing, game) {
    if (!game.leads || !ing[game.hero]) return null;
    const pos = game.position ? String(game.position) : null;
    const core = coreBuys(D, R, game);
    const owned = new Set(core.flatMap(b => [b.key, ...(R.parts[b.key] || [])]));
    const rows = [...eligibleScores(D, R, game.hero, game.enemies, pos).values()];
    const byState = {};
    let best = null;
    for (const b of core) {
      if (!Number.isFinite(b.lead)) continue;
      const state = stateOf(b.lead);
      if (state === "even") continue;
      const minute = Math.max(0, b.t / 60);
      // The favoured item for this buy in one state: undefined = the buy itself has too little data there, null = none.
      const favoured = at => {
        const scores = byState[at] ||= new Map(draft.applyState(rows, ing[game.hero], at, pos)
          .filter(r => !r.thin).map(r => [r.key, r]));
        const mine = scores.get(b.key);
        if (!mine) return undefined;
        const swap = swapFor(D, R, scores, { key: b.key, minute, score: mine.score }, owned);
        return swap && swap.score > 0 ? swap : null;
      };
      const swap = favoured(state);
      if (!swap || (best && swap.gap <= best.gap)) continue;
      const even = favoured("even");
      if (even === undefined || even?.key === swap.key) continue;   // nothing the lead changes
      const s = byState[state].get(swap.key);
      best = { id: game.id, hero: game.hero, state, lead: b.lead, bought: b.key, minute,
               favours: swap.key, buys: s.stateN, allRoles: !s.role, gap: swap.gap };
    }
    return best;
  }

  const findings = (D, R, ing, games) => games.map(g => finding(D, R, ing, g)).filter(Boolean);

  /* Into the drawn /me/ report: one line in the latest game, and a short summary when 2+ games have a finding.
     The arguments are report.js's own data and builders. Nothing to say (or anything missing) adds nothing.
     Returns the bought item of the latest game's line, when it drew one. */
  async function behind({ D, R, data, games, buys: compared = [], el, img, folded, groupHead }) {
    const led = data.games.filter(g => g.leads?.length), card = games.firstElementChild;
    if (!led.length || !card) return;
    const ing = Object.fromEntries(await Promise.all([...new Set(led.map(g => g.hero))].map(async h => [h,
      await fetch(`/data/ingame/${h}.json`, { signal: AbortSignal.timeout(10000) }).then(r => (r.ok ? r.json() : null)).catch(() => null)])));
    const list = findings(D, R, ing, led);
    if (!list.length || !card.isConnected) return;   // drawn again meanwhile: the newer call adds its own
    const hero = id => D.heroes.find(h => h[0] === id);
    const name = key => D.items[key][0];
    const buys = f => `${f.buys.toLocaleString("en-GB")} buys${f.allRoles ? ", all roles" : ""}`;

    const f = list.find(x => x.id === data.games[0].id);
    // The latest game's swap for the same buy (report.js compareGame). The same item is said once, by the swap.
    const swap = f && compared.find(x => x.key === f.bought)?.swap;
    let said;
    if (f && swap?.key !== f.favours) {
      said = f.bought;
      const far = `${Math.round(Math.abs(f.lead) / 1000)}k`;
      const line = el("p", "rg-call rg-state", ...(swap
        ? [`All players' ${hero(f.hero)?.[1] || "hero"} games: ${name(swap.key)} over ${name(f.bought)}.`, el("br"),
           `From this far ${f.state} (about ${far}): ${name(f.favours)} (${buys(f)}).`]
        : [`You were about ${far} ${f.state} when you bought ${name(f.bought)}. ` +
           `From ${f.state}, our games favour ${name(f.favours)} here (${buys(f)}).`]));
      if (hero(f.hero)) {
        const a = el("a", "rg-counter", `${hero(f.hero)[1]} build`);
        a.href = `/heroes/${hero(f.hero)[2]}/`;
        line.append(" ", a);
      }
      (card.querySelector(".tl") || card.querySelector(".rg-calls")).before(line);
    }

    if (list.length < 2) return said;
    const same = new Map();
    for (const x of list) {
      const k = `${x.state} ${x.hero} ${x.favours}`;
      same.set(k, { ...x, games: (same.get(k)?.games || 0) + 1 });
    }
    const rows = [...same.values()].sort((a, b) => b.games - a.games).slice(0, 3).map(x =>
      el("li", null, img(D.items[x.favours][1], 40, 29), el("span", null,
        el("b", null, `${hero(x.hero)?.[1] || "Unknown hero"}, ${x.state}`),
        `: favours ${name(x.favours)} (${x.games} ${x.games === 1 ? "game" : "games"})`)));
    const box = folded("rg-list rg-behind", `When behind / when ahead: ${list.length} games`,
      el("p", "faint", "Buys made 3k+ behind or ahead, where our games favour a different item than they do when even."),
      el("ul", null, ...rows));
    const next = games.querySelector('[data-g="doing"], [data-g="games"]');
    if (next) next.before(box);
    else games.append(box);
    if (!games.querySelector('[data-g="work"]')) box.before(groupHead("work", "What to work on"));
    return said;
  }

  if (node) module.exports = { findings, stateOf, behind };
  else window.dotawpaBehind = behind;
})();
