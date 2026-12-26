// Hero pool coach (site/static/heropool.js). Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const { lateBy, betterRole, worstItem, verdict, poolGroups, roleHref, keptGames } = require("../site/static/heropool.js");
const { compareGame } = require("../site/static/report.js");

// draft.json shape: item = [name, img, cost]; hero row = [base, buys, raw, wr, w0, typical minute].
const D = {
  heroes: [[8, "Juggernaut", "juggernaut", ""], [14, "Pudge", "pudge", ""]],
  items: { bfury: ["Battle Fury", "", 4100], manta: ["Manta Style", "", 4650], good: ["Good", "", 4300],
           bad: ["Bad", "", 4200], hook: ["Hook item", "", 2000] },
  item_all: { bfury: [10, 9000], manta: [10, 9000], good: [30, 9000], bad: [-30, 9000], hook: [5, 9000] },
  hero: { 8: { bfury: [20, 900, 0, 0, 0, 14], manta: [15, 900, 0, 0, 0, 20], good: [30, 900, 0, 0, 0, 16],
               bad: [-30, 900, 0, 0, 0, 16] },
          14: { hook: [-5, 300, 0, 0, 0, 12] } },
  vs: {},
};
const R = {
  min_item_buys: 500, min_hero_buys: 100, small_hero_buys: 500, parts: {},
  roles: {},
  ids: { 1: "bfury", 2: "manta", 3: "good", 4: "bad", 5: "hook" },
  // Battle Fury on Juggernaut peaks at 14 min (+3.0), down to +1.0 by 20 min.
  curves: { item: {}, hero_item: { "8:bfury": [[12, 20, 400], [14, 30, 500], [17, 20, 400], [20, 10, 300]] } },
  role_strength: {
    "8:1": [14755, 49.7, 48.9, 50.6, 1],
    "14:4": [11554, 47.5, 46.6, 48.4, 0], "14:5": [10769, 52.0, 51.0, 53.0, 0], "14:3": [5386, 51.5, 50.2, 52.8, 0],
  },
};
let nextId = 1;
const game = (hero, position, buys, won = true) => ({ id: nextId++, start: nextId, hero, position, won, enemies: [], buys });
const results = games => games.map(g => compareGame(D, R, g));

test("a buy is late only after its best window and well down the curve", () => {
  const at = (minute, pos = 1) => compareGame(D, R, game(8, pos, [[1, minute * 60]])).compared[0];
  const g = { hero: 8, position: 1 };
  assert.equal(lateBy(R, g, at(20)), 6);       // window 14 min, +1.0 vs +3.0 at the peak
  assert.equal(lateBy(R, g, at(16)), null);    // nearest point 17 min: only 1.0 under the peak
  assert.equal(lateBy(R, g, at(13)), null);    // before the usual minute: never late
  // pos 1 players usually buy it at 30 min: no curve point within 8 min of that, so nothing to compare to
  assert.equal(lateBy({ ...R, pos_minutes: { "8:1:bfury": [30, 400] } }, g, at(31)), null);
});

test("Keep: +0.8 or more on average and under a third flagged", () => {
  const [g] = poolGroups(R, results([1, 2, 3].map(() => game(8, 1, [[3, 16 * 60], [2, 20 * 60]]))));
  assert.equal(g.games, 3);
  assert.equal(g.compared, 6);
  assert.equal(g.flagged, 0);
  assert.ok(g.average >= 8);
  assert.equal(g.verdict, "keep");
});

test("Fix the build: half or more of the buys flagged, naming the item late most often", () => {
  const games = [game(8, 1, [[1, 20 * 60]]), game(8, 1, [[1, 21 * 60]]), game(8, 1, [[1, 20 * 60]]), game(8, 1, [[1, 14 * 60]])];
  const [g] = poolGroups(R, results(games));
  assert.equal(g.flagged, 3);
  assert.equal(g.verdict, "fix");
  assert.deepEqual(g.worst, { key: "bfury", kind: "late", times: 3, of: 4, minutes: 6 });
});

test("Fix the build: an average under 0, even with nothing flagged", () => {
  const [g] = poolGroups(R, results([1, 2, 3].map(() => game(8, 1, [[4, 16 * 60]]))));
  assert.ok(g.average < 0);
  assert.equal(g.flagged, 0);
  assert.equal(g.verdict, "fix");
  assert.equal(g.worst, null);
});

test("Try another role: this role's range is under 50% and another's is over it", () => {
  assert.deepEqual(betterRole(R, 14, 4), { own: { pos: 4, games: 11554, wr: 47.5 }, other: { pos: 5, games: 10769, wr: 52.0 } });
  assert.equal(betterRole(R, 14, 5), null);    // already the strong role
  assert.equal(betterRole(R, 8, 1), null);     // 50.6 high: not clearly behind
  assert.equal(betterRole(R, 14, null), null); // no position: no role advice
  assert.equal(betterRole(R, 14, 2), null);    // no data for pos 2
  const [g] = poolGroups(R, results([1, 2, 3].map(() => game(14, 4, [[5, 12 * 60]]))));
  assert.equal(g.verdict, "role");
});

test("Too few games comes first, and an unknown position is its own group", () => {
  const list = poolGroups(R, results([game(14, 4, [[5, 600]]), game(14, 4, [[5, 600]]), game(8, null, [[3, 960]])]));
  assert.deepEqual(list.map(g => [g.hero, g.pos, g.games, g.verdict]), [[14, 4, 2, "few"], [8, null, 1, "few"]]);
});

test("verdict order and edges", () => {
  const base = { games: 3, role: null, compared: 3, average: 8, flagShare: 0 };
  assert.equal(verdict(base), "keep");
  assert.equal(verdict({ ...base, flagShare: 1 / 3 }), "fine");       // a third is not "under a third"
  assert.equal(verdict({ ...base, average: 7.9 }), "fine");
  assert.equal(verdict({ ...base, flagShare: 0.5 }), "fix");
  assert.equal(verdict({ ...base, average: -0.1 }), "fix");
  assert.equal(verdict({ ...base, compared: 0 }), "unknown");
  assert.equal(verdict({ ...base, role: {}, average: 30 }), "role");
  assert.equal(verdict({ ...base, games: 2, role: {} }), "few");
});

test("worstItem names the commonest same-job swap when swaps outnumber late buys", () => {
  const b = (game, key, extra) => ({ key, game, late: null, swap: null, ...extra });
  const w = worstItem([
    b(0, "manta", { swap: { key: "good", score: 30, small: false } }),
    b(1, "manta", { swap: { key: "good", score: 20, small: true } }),
    b(2, "manta", { swap: { key: "bad", score: 10, small: false } }),
    b(3, "manta"),
  ]);
  assert.deepEqual(w, { key: "manta", kind: "swap", other: "good", times: 2, of: 4, score: 25, small: true });
});

test("role links go to pos-N only for roles the site builds a pos page for, else the hero page", () => {
  assert.equal(roleHref(R, "juggernaut", 8, 1), "/heroes/juggernaut/");
  assert.equal(roleHref(R, "pudge", 14, 5), "/heroes/pudge/pos-5/");
  assert.equal(roleHref(R, "pudge", 14, null), "/heroes/pudge/");
  assert.equal(roleHref(R, "pudge", 14, 1), "/heroes/pudge/");          // no row: thin or no games, maybe no page
  assert.equal(roleHref(R, "juggernaut", 8, 2), "/heroes/juggernaut/");  // no row: never guess a pos page
  assert.equal(roleHref(R, "pudge", 14, "3"), "/heroes/pudge/pos-3/");   // string pos from the game works too
  // A home role links to the hero page even when it is the only role with a row.
  assert.equal(roleHref({ role_strength: { "8:1": [900, 50, 49, 51, 1] } }, "juggernaut", 8, 1), "/heroes/juggernaut/");
  assert.equal(roleHref({}, "juggernaut", 8, 1), "/heroes/juggernaut/");
  assert.equal(roleHref(R, "bex", 200, 1), "/heroes/bex/");             // no role data at all
});

test("the dev fixture gives the five groups the test steps expect", () => {
  const fixture = JSON.parse(readFileSync(new URL("../functions/_lib/dev_games.json", import.meta.url), "utf-8"));
  const Rmin = { ...R, ids: {}, curves: { item: {}, hero_item: {} }, role_strength: {} };
  const list = poolGroups(Rmin, fixture.games.map(g => compareGame(D, Rmin, g)));
  assert.deepEqual(list.map(g => [g.hero, g.pos, g.games]), [[8, 1, 8], [26, 5, 6], [14, 4, 4], [1, 1, 3], [74, 2, 3]]);
  assert.ok(list.every(g => g.verdict !== "few"));   // 3 games is enough: Invoker and Anti-Mage get a verdict
});

test("timing targets: under 3 games, no usual minute or no role hides the item; ordered by usual minute", () => {
  const R2 = { ...R, pos_minutes: { "8:1:bfury": [15.7, 900], "8:1:manta": [12, 900], "8:1:good": [20, 900] } };
  const g = (pos, buys) => game(8, pos, buys.map(([id, m]) => [id, m * 60]));
  const all = [[1, 19], [2, 12], [4, 9]];
  const [row] = poolGroups(R2, results([g(1, [...all, [3, 20]]), g(1, [...all, [3, 20]]), g(1, all)]));
  assert.deepEqual(row.targets, [   // good: 2 games; bad: no pos_minutes row
    { key: "manta", usual: 12, you: 12, games: 3, late: false },
    { key: "bfury", usual: 15.7, you: 19, games: 3, late: true },
  ]);
  assert.deepEqual(poolGroups(R2, results([g(null, all), g(null, all), g(null, all)]))[0].targets, []);
});

test("timing targets: last 5 games against earlier only when both have 3+", () => {
  const R2 = { ...R, pos_minutes: { "8:1:bfury": [15, 900] } };
  const of = minutes => poolGroups(R2, results(minutes.map(m => game(8, 1, [[1, m * 60]]))))[0].targets[0];
  assert.partialDeepStrictEqual(of([16, 16, 16, 16, 16, 22, 22, 22]), { recent: 16, earlier: 22, games: 8 });
  assert.ok(!("recent" in of([16, 16, 16, 16, 16, 22, 22])));
});

test("kept games: 403, a failed call or nothing extra means the latest games stay", async () => {
  const reply = (ok, games) => async () => ({ ok, json: async () => ({ games }) });
  assert.equal(await keptGames(reply(false, [1, 2, 3]), 1), null);
  assert.equal(await keptGames(async () => { throw new Error("offline"); }, 1), null);
  assert.equal(await keptGames(reply(true, [1]), 1), null);
  assert.deepEqual(await keptGames(reply(true, [1, 2]), 1), [1, 2]);
});

test("My heroes search box sits above the chips", () => {
  // The details opening animation gives .search its own layer, so the list's z-index alone can't beat the chips after it.
  const css = readFileSync(new URL("../site/static/site.css", import.meta.url), "utf8");
  assert.match(css, /\.my-heroes \.search \{[^}]*z-index: [1-9]/);
});
