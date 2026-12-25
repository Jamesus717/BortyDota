/* "Behind or ahead?": per game, at most one buy made 3k+ behind or ahead where our data favours another item
   than it does for the same buy when even. Pure; node tests it (tests/behind.test.mjs).
   D, R as in report.js (D.roles from /data/draft-roles.json is optional), ing = {heroId: /data/ingame/<id>.json},
   games = /api/games entries with `leads`. The numbers are draft.js applyState's (100+ buys in the state) and
   the swap rule is report.js swapFor's (same job, similar price and minute, clear gap). */
"use strict";
(() => {
  const { applyState } = require("./draft.js");
  const { coreBuys, eligibleScores, swapFor } = require("./report.js");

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
        const scores = byState[at] ||= new Map(applyState(rows, ing[game.hero], at, pos)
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
  module.exports = { findings, stateOf };
})();
