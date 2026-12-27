// Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import vm from "node:vm";
import { readFileSync } from "node:fs";

const { queueHeroes, queueNote, changeRows, enemyLines, openGame, counterLink, playingLink, coreBuys, compareGame, enemyPlan, summarize, buildsByHero, paceText, timelineMarks, meta, swap, jumpTo } = createRequire(import.meta.url)("../site/static/report.js");

// draft.json shape: item = [name, img, cost]; hero row = [base, buys, raw, wr, w0, typical minute].
const D = {
  items: { blink: ["Blink", "", 2250], bkb: ["BKB", "", 4050], yasha: ["Yasha", "", 2050], manta: ["Manta", "", 4650],
           good: ["Good", "", 2300], thin: ["Thin", "", 2200], rare: ["Rare", "", 2200], late: ["Late", "", 2200],
           treads: ["Treads", "", 2100] },
  item_all: { blink: [18, 9000], bkb: [14, 9000], yasha: [10, 9000], manta: [8, 9000], good: [20, 9000], thin: [30, 9000],
              rare: [30, 499], late: [30, 9000], treads: [30, 9000] },
  hero: { 8: { blink: [5, 800, 0, 0, 0, 15], bkb: [20, 700, 0, 0, 0, 24], yasha: [9, 600, 0, 0, 0, 14],
               manta: [11, 900, 0, 0, 0, 20], good: [18, 400, 0, 0, 0, 16], thin: [60, 99, 0, 0, 0, 15],
               rare: [60, 900, 0, 0, 0, 15], late: [60, 900, 0, 0, 0, 40], treads: [60, 900, 0, 0, 0, 15] } },
  vs: { good: { 14: [7, 300] }, blink: { 14: [-3, 50] } },
  vsAvg: {},   // too few items here for a fair average: these cases check the other rules
};
const R = {
  min_item_buys: 500, min_hero_buys: 100, small_hero_buys: 500, parts: { manta: ["yasha"] },
  roles: { blink: "x", good: "x", thin: "x", rare: "x", late: "x", bkb: "x", yasha: "x", manta: "x", treads: "boots" },
  ids: { 1: "blink", 2: "bkb", 3: "yasha", 4: "manta", 5: "good" },
  curves: { item: { blink: [[12, 30, 900], [16, 12, 900], [30, 90, 20]] }, hero_item: {} },
};
const game = (buys, extra = {}) => ({ id: 1, hero: 8, enemies: [14], won: true, buys, ...extra });

test("only core items, and a part built straight into its item shows as the item", () => {
  assert.deepEqual(coreBuys(D, R, game([[99, 10], [3, 600], [4, 700]])).map(b => b.key), ["manta"]);
  assert.deepEqual(coreBuys(D, R, game([[3, 600], [4, 900]])).map(b => b.key), ["yasha", "manta"]);
});

test("a buy is scored against the enemies, with a swap only from a similar, well-sampled item", () => {
  const r = compareGame(D, R, game([[1, 16 * 60]]));
  const b = r.buys[0];
  assert.equal(b.score, 2);              // 5 base - 3 against hero 14
  assert.deepEqual(b.adj, []);           // 50 buys is too few to cite
  // thin (99 hero buys), rare (499 overall), late (usually min 40), treads (boots) and bkb (price) are all out
  assert.deepEqual(b.swap, { key: "good", score: 25, gap: 23, typical: 16, small: true });
  assert.equal(b.small, false);          // 800 buys on the hero
  assert.equal(r.worst, b);
  assert.equal(r.best, null);            // the same buy isn't both
  assert.deepEqual(b.timing, { onHero: false, here: { minute: 16, dw: 12 }, top: { minute: 12, dw: 30 } });
});

test("a swap must be usually bought within 5 minutes of the buy", () => {
  assert.equal(compareGame(D, R, game([[1, 21 * 60]])).buys[0].swap.key, "good");   // usual 16: 5 min away
  assert.equal(compareGame(D, R, game([[1, 22 * 60]])).buys[0].swap, null);
});

// The case that looked random: Juggernaut's Aghanim's Scepter -> Monkey King Bar (similar price and minute).
test("Aghanim's Scepter is never swapped for Monkey King Bar", () => {
  const jugg = {
    items: { ultimate_scepter: ["Aghanim's Scepter", "", 4200], monkey_king_bar: ["Monkey King Bar", "", 5000] },
    item_all: { ultimate_scepter: [10, 90000], monkey_king_bar: [10, 9000] },
    hero: { 8: { ultimate_scepter: [1, 1694, 1, 0, 0, 30.4], monkey_king_bar: [12, 876, 12, 0, 0, 32.1] } },
    vs: {},
  };
  const rules = { ...R, ids: { 108: "ultimate_scepter" }, parts: {}, roles: { monkey_king_bar: "damage" } };
  const r = compareGame(jugg, rules, game([[108, 31 * 60]]));
  assert.equal(r.buys[0].compared, true);
  assert.equal(r.buys[0].swap, null);
  assert.equal(r.worst, null);
  // Nor across two listed jobs.
  const mixed = { ...rules, roles: { ultimate_scepter: "defence", monkey_king_bar: "damage" } };
  assert.equal(compareGame(jugg, mixed, game([[108, 31 * 60]])).buys[0].swap, null);
});

test("items already bought in that game aren't suggested", () => {
  const r = compareGame(D, R, game([[1, 960], [5, 1000]]));
  assert.ok(r.buys.every(b => !b.swap || b.swap.key !== "good"));
  assert.equal(r.best.key, "good");
});

test("a hero with no data compares nothing", () => {
  const r = compareGame(D, R, game([[1, 960]], { hero: 999 }));
  assert.equal(r.compared.length, 0);
  assert.equal(r.buys[0].compared, false);
  assert.equal(r.worst, null);
});

test("the summary counts repeated swaps and timing", () => {
  const one = compareGame(D, R, game([[1, 19 * 60]]));
  const s = summarize([one, compareGame(D, R, game([[1, 21 * 60]], { won: false }))]);
  assert.equal(s.swaps[0].small, true);
  assert.equal(s.games, 2);
  assert.equal(s.wins, 1);
  assert.equal(s.buys, 2);
  assert.equal(s.swappable, 2);
  assert.equal(s.late, 5);
  assert.deepEqual(s.swaps.map(w => [w.key, w.other, w.times]), [["blink", "good", 2]]);
  assert.deepEqual(s.slow.map(i => i.key), ["blink"]);
  assert.equal(summarize([]).buys, 0);
});

test("pace wording", () => {
  assert.equal(paceText(0.2), "about when");
  assert.equal(paceText(3.4), "3 min later than");
  assert.equal(paceText(-2), "2 min earlier than");
});

test("builds vs ΔW: grouped by hero, verdicts agree with the game cards", () => {
  const results = [
    compareGame(D, R, game([[1, 19 * 60], [2, 24 * 60]])),                 // blink (swap: good), bkb
    compareGame(D, R, game([[1, 16 * 60], [2, 25 * 60]], { won: false })),
    compareGame(D, R, game([[5, 16 * 60], [99, 60]], { hero: 999 })),     // a hero with no data
  ];
  const b = buildsByHero(D, R, results);
  assert.deepEqual(b.map(h => [h.hero, h.games, h.wins]), [[8, 2, 1], [999, 1, 1]]);
  assert.deepEqual(b[0].items.map(i => i.key), ["bkb", "blink"]);   // same count: higher ΔW first
  const [bkb, blink] = b[0].items;
  assert.equal(blink.times, 2);
  assert.equal(blink.heroDw, 5);          // the hero page number
  assert.equal(blink.score, 2);           // 5 - 3 against hero 14, in both games
  assert.equal(blink.verdict, "weak");    // the same-job swap came up in both games
  assert.deepEqual(blink.swap, { key: "good", times: 2, score: 25 });
  assert.equal(bkb.verdict, "good");      // +2.0 and never swapped
  assert.equal(bkb.swap, null);
  assert.equal(b[1].items[0].verdict, "unknown");
  assert.equal(b[1].items[0].heroDw, null);
});

test("builds vs ΔW: a buy is never 'good' if a card flagged a swap, and a loss is weak", () => {
  const D2 = { ...D, hero: { 8: { ...D.hero[8], blink: [12, 800, 0, 0, 0, 15] } }, vs: {} };
  const once = buildsByHero(D2, R, [
    compareGame(D2, R, game([[1, 16 * 60], [5, 16 * 60]])),   // owns good: no swap
    compareGame(D2, R, game([[1, 16 * 60]])),                  // good (+1.8) beats +1.2: swap
    compareGame(D2, R, game([[1, 16 * 60], [5, 15 * 60]])),
  ])[0].items.find(i => i.key === "blink");
  assert.equal(once.score, 12);
  assert.equal(once.swap.times, 1);
  assert.equal(once.verdict, "ok");       // one swap in three games: not good, not weak
  const twice = buildsByHero(D2, R, [compareGame(D2, R, game([[1, 16 * 60]])), compareGame(D2, R, game([[1, 16 * 60]]))])[0].items[0];
  assert.equal(twice.swap.times, 2);
  assert.equal(twice.verdict, "ok");      // +1.2 is a clear gain: a swap alone doesn't make it weak
  const D3 = { ...D, hero: { 8: { yasha: [-4, 600, 0, 0, 0, 14] } }, vs: {}, items: { ...D.items } };
  const R3 = { ...R, parts: {} };
  assert.equal(buildsByHero(D3, R3, [compareGame(D3, R3, game([[3, 14 * 60]]))])[0].items[0].verdict, "weak");
});

test("timeline marks: position in the game, pace against the usual minute, lanes so close buys don't overlap", () => {
  const game = { duration: 40 * 60 };
  const marks = timelineMarks(game, [
    { key: "a", minute: 10, compared: true, typical: 9.6 },     // about the usual time
    { key: "b", minute: 11, compared: true, typical: 6.8 },     // 11 vs 7: 4 min later, and close to "a"
    { key: "c", minute: 30, compared: false },                  // not compared
    { key: "d", minute: 44, compared: true, typical: 41.2 },    // 44 vs 41: late; past the game's end, so the line stretches
  ]);
  assert.deepEqual(marks.map(m => [m.key, m.pace, m.diff, m.lane]),
    [["a", "ok", 0, 0], ["b", "late", 4, 1], ["c", "na", null, 0], ["d", "late", 3, 0]]);
  assert.equal(marks[3].x, 100);
  assert.ok(Math.abs(marks[0].x - (10 / 44) * 100) < 1e-9);
  // many buys at one minute: each gets its own lane, so no two labels share a spot
  const crowd = timelineMarks(game, ["a", "b", "c", "d"].map(key => ({ key, minute: 20, compared: false })));
  assert.deepEqual(crowd.map(m => m.lane), [0, 1, 2, 3]);
});

test("timeline marks: a game with no duration ends at its last buy", () => {
  const marks = timelineMarks({}, [{ key: "a", minute: 10 }, { key: "b", minute: 20 }]);
  assert.deepEqual(marks.map(m => m.x), [50, 100]);
});

test("counter build link: ids become the draft page's slugs, with the role when known", () => {
  const D = { heroes: [[1, "Anti-Mage", "anti-mage"], [2, "Axe", "axe"], [3, "Bane", "bane"]] };
  assert.equal(counterLink(D, { hero: 1, position: 1, enemies: [2, 3] }), "/draft/?hero=anti-mage&vs=axe%2Cbane&pos=1");
  assert.equal(counterLink(D, { hero: 1, position: null, enemies: [2, 99] }), "/draft/?hero=anti-mage&vs=axe");
});

test("counter build link: none without a known hero and a known enemy", () => {
  const D = { heroes: [[1, "Anti-Mage", "anti-mage"], [2, "Axe", "axe"]] };
  for (const game of [{ hero: 99, enemies: [2] }, { hero: 1, enemies: [] }, { hero: 1 }, { hero: 1, enemies: [99] }]) {
    assert.equal(counterLink(D, game), null);
  }
});

test("a card uses the same position's usual minute as the habit, else all roles", () => {
  const Rp = { ...R, pos_minutes: { "8:2:blink": [11, 500] } };
  const at = extra => compareGame(D, Rp, game([[1, 17 * 60]], extra)).buys[0].typical;
  assert.equal(at({ position: 2 }), 11);   // hero + position known: late on the card too
  assert.equal(at({ position: 1 }), 15);   // too few buys in that position: all roles
  assert.equal(at({}), 15);
});

test("a missing or junk start time leaves the date out, with no stray separator", () => {
  for (const start of [undefined, null, 0, "junk", NaN, 1e20]) assert.equal(meta(start, "0/0/0"), "0/0/0");
  assert.equal(meta(Date.UTC(2026, 2, 5, 12) / 1000, "1/2/3"), "5 Mar · 1/2/3");
});

test("a game hash opens its fold and scrolls to it; anything else does nothing", () => {
  const fold = { open: false };
  let scrolled = 0;
  const card = { querySelector: () => fold, scrollIntoView: () => scrolled++ };
  const doc = { querySelector: s => (s === "#game-7" ? card : null) };
  for (const hash of ["", "#main", "#game-8", "#game-7x", "#game-[", "#game-7"]) openGame(doc, hash);
  assert.equal(fold.open, true);
  assert.equal(scrolled, 1);
});

test("playing now link: the most played hero, the newest on a tie, nothing without games", () => {
  const D = { heroes: [[1, "Anti-Mage", "anti-mage"], [2, "Axe", "axe"]] };
  const games = (...ids) => ids.map(hero => ({ game: { hero } }));
  assert.deepEqual(playingLink(D, games(2, 1, 1)), { href: "/draft/?hero=anti-mage", text: "Playing Anti-Mage now? See what to buy next" });
  assert.equal(playingLink(D, games(2, 1)).href, "/draft/?hero=axe");
  assert.equal(playingLink(D, []), null);
  assert.equal(playingLink(D, games(99)), null);
});

const require2 = createRequire(import.meta.url);
require2("../site/static/usual.js");   // sets enemiesMet
const { parsePicks } = require2("../site/static/draft.js");
const met = (start, enemies, won = false, hero = 8) => ({ start, enemies, won, hero });

test("enemies met: 3+ only, most lost to first", () => {
  const games = [met(5, [2, 3], true), met(4, [1, 3]), met(3, [1, 2, 4], true), met(2, [1, 2, 3, 4]), met(1, [1])];
  assert.deepEqual(enemiesMet(games), [{ id: 1, n: 4, won: 1, hero: 8 }, { id: 3, n: 3, won: 1, hero: 8 }, { id: 2, n: 3, won: 2, hero: 8 }]);
  assert.deepEqual(enemiesMet(games.slice(0, 2)), []);
  assert.deepEqual(enemiesMet([]), []);
});

test("enemy lines: best recent hero from the pair table, none when the pair is missing, link fills draft", () => {
  const H = { heroes: [[8, "Juggernaut", "juggernaut"], [26, "Lion", "lion"], [14, "Pudge", "pudge"], [2, "Axe", "axe"]] };
  const C = { heroes: { 8: ["", "", 0, 50], 26: ["", "", 0, 45] }, h2h: { "8|14": [900, 51], "26|14": [900, 49] } };
  const [pudge, axe] = enemyLines(H, C, [{ id: 14, n: 4 }, { id: 2, n: 3 }], [{ hero: 8 }, { hero: 26 }]);
  assert.deepEqual(pudge.best, { id: 26, games: 900, wr: 49, usual: 45 });
  assert.equal(pudge.page, "/heroes/pudge/matchups/");
  assert.equal(axe.best, null);
  assert.equal(axe.href, "/draft/?vs=axe");
  const url = new URL(pudge.href, "https://x.test");
  const picks = parsePicks(url.searchParams, new Map(H.heroes.map((h) => [h[2], h[0]])));
  assert.deepEqual([picks.mine, picks.enemies, picks.pos], [26, [14], null]);   // no role: /draft/ draws nothing by itself
});

test("enemy lines: an unknown enemy gets no links", () => {
  const [row] = enemyLines({ heroes: [] }, null, [{ id: 99, n: 3 }], []);
  assert.deepEqual([row.best, row.href, row.page], [null, null, null]);
});

test("a box redrawn from the longer history keeps its id and open state, so its jump link still lands", () => {
  let put;
  const old = { id: "me-week", open: true, replaceWith: x => { put = x; } };
  const next = { id: "", open: false };
  swap(old, next);
  assert.equal(put, next);
  assert.equal(next.id, "me-week");
  assert.equal(next.open, true);
});

test("enemies title: the most lost to with its losses, not how often met", () => {
  const { enemyTitle } = require2("../site/static/report.js");
  assert.equal(enemyTitle("Axe", { n: 9, won: 6 }, 0), "Enemies you keep meeting: most lost to Axe, 3 times");
  assert.equal(enemyTitle("Axe", { n: 3, won: 2 }, 5), "Enemies you keep meeting (5): most lost to Axe, 1 time");
  assert.equal(enemyTitle("Axe", { n: 4, won: 4 }, 0), "Enemies you keep meeting: no losses to them yet");
});

// enemyPlan: "good" is +30 against hero 14 on 900 buys, well over its noise.
const P = { ...D, method: { k_enemy: 250 }, roles: {}, vs: { good: { 14: [30, 900] }, yasha: { 14: [50, 900] } } };
P.hero = { 8: Object.fromEntries(["good", "yasha", "manta", "bkb"].map(k => [k, D.hero[8][k]])) };   // so good is in the page's top 3
const row = { id: 14, n: 3, hero: 8, pos: 1 };

test("enemy plan: the clear item, never a part, and nothing under 3 games", () => {
  assert.deepEqual(enemyPlan(P, R, row), { hero: 8, key: "good" });   // yasha builds into manta
  assert.equal(enemyPlan(P, R, { ...row, n: 2 }), null);
});

test("enemy plan: too few buys, or a lift inside its noise or under the gap, names no item", () => {
  for (const cell of [[30, 99], [9, 100], [4, 90000], [-30, 900]]) {
    assert.equal(enemyPlan({ ...P, vs: { good: { 14: cell } } }, R, row), null, String(cell));
  }
});

test("enemy plan: only founders get the bought count; an item bought late (and maybe sold) still counts", () => {
  const games = [game([[5, 50 * 60]]), game([[1, 600]]), game([[5, 900], [1, 1200]]), game([]),
                 game([[5, 900]], { hero: 1 }), game([[5, 900]], { enemies: [2] })];
  assert.equal("bought" in enemyPlan(P, R, row), false);
  assert.deepEqual(enemyPlan(P, R, row, games), { hero: 8, key: "good", bought: 2, of: 3 });
});

test("enemies met: the hero you played most against them, a tie goes to the newest", () => {
  const games = [met(1, [1], false, 5), met(2, [1], false, 6), met(3, [1], false, 5), met(4, [1], false, 6), met(0, [1], false, 7)];
  assert.equal(enemiesMet(games)[0].hero, 6);
});

test("enemy plan: a part is named only if players finish and use it, whatever it costs", () => {
  const plan = key => enemyPlan({ ...P, items: { [key]: [key, "", 5000] }, item_all: { [key]: [20, 9000] },
    hero: { 8: { [key]: [18, 400, 0, 0, 0, 16] } }, vs: { [key]: { 14: [30, 900] } } },
    { ...R, parts: { bigger: [key] } }, row);
  for (const key of ["soul_booster", "mystic_staff", "reaver", "eagle", "relic", "demon_edge", "ultimate_orb", "yasha"]) {
    assert.equal(plan(key), null, key);
  }
  for (const key of ["force_staff", "blink"]) assert.equal(plan(key)?.key, key);
});

test("enemies met: order is losses, then lower win rate, not times met", () => {
  const rec = (id, won, lost) => [...Array(won + lost)].map((_, i) => met(i, [id], i < won));
  const games = [...rec(1, 8, 1), ...rec(2, 3, 3), ...rec(3, 0, 3), ...rec(4, 0, 2)];
  assert.deepEqual(enemiesMet(games).map(r => [r.id, r.n, r.won]), [[3, 3, 0], [2, 6, 3], [1, 9, 8]]);
});

test("enemy plan: no role, or no per-role numbers, names no item", () => {
  assert.equal(enemyPlan(P, R, { ...row, pos: undefined }), null);
  assert.equal(enemyPlan({ ...P, roles: undefined }, R, row), null);
});

test("enemy plan: scored for the role, and only from the page's top 3", () => {
  const keys = ["a", "b", "c", "x"];
  const Q = (lift, roles = {}) => ({ ...P, roles, items: Object.fromEntries(keys.map(k => [k, [k, "", 5000]])),
    item_all: {}, hero: { 8: Object.fromEntries(keys.map(k => [k, [k === "x" ? 0 : 100, 400, 0, 0, 0, 16]])) },
    vs: Object.fromEntries(keys.map(k => [k, { 14: [lift[k] || 0, 900] }])) });
  const S = { ...R, parts: {} };
  assert.equal(enemyPlan(Q({ x: 40 }), S, row), null);   // the only clear lift is 4th on the page
  assert.equal(enemyPlan(Q({ x: 200 }), S, row).key, "x");
  const five = { 8: { 5: { g: 9000, i: { x: [500, 900] } } } };
  assert.equal(enemyPlan(Q({ x: 40 }, five), S, { ...row, pos: 5 }).key, "x");
  assert.equal(enemyPlan(Q({ x: 40 }, five), S, row), null);
});

test("enemies met: the role you had most on that hero against them, left out when unknown", () => {
  const games = [1, 5, 5, null].map((position, i) => ({ ...met(i, [1]), position }));
  assert.equal(enemiesMet(games)[0].pos, 5);
  assert.equal("pos" in enemiesMet(games.map(g => ({ ...g, position: null })))[0], false);
});

// changes.json rows are [item, old, new, buysOld, buysNew].
const changes = (heroes, extra = {}) => ({ old: "2026-12-08", new: "2026-12-20", patch: ["7.42a", "7.42b"], heroes, ...extra });
const up = ["blink", 5, 27, 900, 900], down = ["bkb", 20, -4, 900, 900];
const mine = [{ hero: 8, start: 3 }, { hero: 26, start: 2 }, { hero: 26, start: 1 }, { hero: 5, start: 4 }];
const two = changes({ 8: { up: [up], down: [] }, 26: { up: [up], down: [down] }, 99: { up: [up], down: [] } });

test("changes: founders get own heroes most played first, free only the first with changes", () => {
  const c = changeRows(D, two, mine, true);
  assert.deepEqual(c.heroes.map(h => h.hero), [26, 8]);
  assert.deepEqual(c.heroes[0].items, [{ key: "blink", old: 5, now: 27, way: "up" }, { key: "bkb", old: 20, now: -4, way: "down" }]);
  assert.deepEqual([c.since, c.patch], ["8 Dec", "Patch 7.42a to 7.42b."]);
  assert.deepEqual(changeRows(D, two, mine, false).heroes.map(h => h.hero), [26]);
  assert.deepEqual(changeRows(D, changes({ 8: two.heroes[8] }), mine, false).heroes.map(h => h.hero), [8]);
});

test("changes: a tie in games played goes to the newest", () => {
  const all = changes({ 8: two.heroes[8], 5: two.heroes[8] });
  const order = (a, b) => changeRows(D, all, [{ hero: 8, start: a }, { hero: 5, start: b }], true).heroes.map(h => h.hero);
  assert.deepEqual(order(1, 2), [5, 8]);
  assert.deepEqual(order(2, 1), [8, 5]);
});

test("changes: no patch line when the two are the same or one is unknown", () => {
  for (const patch of [["7.42a", "7.42a"], [null, "7.42b"], ["7.42a", null], undefined]) {
    assert.equal(changeRows(D, { ...two, patch }, mine, true).patch, "", String(patch));
  }
});

test("changes: unknown items, empty lists, other heroes and a bad file give no box", () => {
  const bad = [null, "x", [], {}, { old: "2026-12-08" }, { ...two, old: null }, changes({}),
    changes({ 8: { up: [], down: [] } }), changes({ 99: two.heroes[8] }),
    changes({ 8: { up: [["gone", 1, 40, 900, 900], null, ["blink", "1", 4]], down: 7 } })];
  for (const file of bad) assert.equal(changeRows(D, file, mine, true), null, JSON.stringify(file));
});

test("a jump link puts focus on the target box's heading, and a fold's summary as it is", () => {
  const run = tagName => {
    const seen = [], head = { tagName, closest: () => null, focus: o => seen.push("focus", o.preventScroll) };
    const loc = {}, box = { querySelector: () => head, scrollIntoView: () => seen.push("scroll") };
    jumpTo({ querySelector: h => (h === "#me-week" ? box : null) }, loc, "#me-week");
    assert.equal(loc.hash, "#me-week");
    assert.deepEqual(seen, ["scroll", "focus", true]);
    return head;
  };
  assert.equal(run("H3").tabIndex, -1);
  assert.equal(run("SUMMARY").tabIndex, undefined);
});

// The page script itself, on a stand-in DOM and a report with no games: which files does it ask for?
async function asked(attrs) {
  const node = () => ({ textContent: "", children: [], lastChild: null, classList: { add() {}, remove() {} },
    querySelector() { return (this.kid ||= node()); }, hasAttribute: a => attrs.includes(a),
    setAttribute() {}, append() {}, before() {}, after() {}, remove() {}, replaceChildren() {} });
  const root = node(), calls = [], window = { addEventListener() {} };
  const data = { plan: "free", games: [], total: 0 };
  vm.runInNewContext(readFileSync(new URL("../site/static/report.js", import.meta.url), "utf8"), {
    window, scoreDraft() {}, signedTenths: String, myHeroes() {}, enemyParts() {}, groupRows() {}, topItems() {},
    document: { querySelector: s => (s === "[data-report]" ? root : null), createElement: node, getElementById: () => null },
    location: { hash: "" }, localStorage: { getItem: () => null }, AbortSignal,
    fetch: async url => { calls.push(url); return { ok: true, json: async () => (url === "/api/games" ? data : { heroes: [], items: {} }) }; },
  });
  await window.dotawpaReport({ plan: "free" });
  return calls;
}

test("founders' week box: the share button is outside the closed details, once, and left out for an empty week", () => {
  const { weekFrame } = createRequire(import.meta.url)("../site/static/report.js");
  const el = (tag, cls, ...kids) => ({ tag, cls, kids: kids.filter(k => k != null) });
  const button = el("button", "rc-share"), { box, body } = weekFrame(el, "Your week", button);
  assert.deepEqual(box.kids, [body, button]);
  assert.deepEqual([body.tag, body.open, body.kids.map(k => k.tag)], ["details", undefined, ["summary"]]);
  assert.deepEqual(weekFrame(el, "Your week", null).box.kids.map(k => k.tag), ["details"]);
});

test("changes.json is asked for only when the page says the build wrote it", async () => {
  const without = await asked([]);
  assert.ok(without.includes("/api/games"));
  assert.ok(!without.includes("/data/changes.json"));
  assert.ok((await asked(["data-changes"])).includes("/data/changes.json"));
});

// "Before you queue": P is the enemy-plan data above ("good" is the item against hero 14 for hero 8 at pos 1).
const Q = { ...R, pos_minutes: { "8:1:bkb": [22, 500] } };
const played = (hero, n, won = 0, start = 0, buys = []) =>
  Array.from({ length: n }, (_, i) => ({ hero, won: i < won, start: start + i, position: 1, buys, enemies: [] }));
const lost = { id: 14, n: 4, won: 1, hero: 8, pos: 1 };
const picks = (games, { rows = [], target = null, founder = true } = {}) => queueHeroes(P, Q, games, rows, target, founder);

test("queue card: the 3 most played heroes with 3+ games, their games and wins", () => {
  const games = [...played(1, 3, 1), ...played(2, 5, 2), ...played(3, 4, 4), ...played(4, 3), ...played(5, 2, 2)];
  assert.deepEqual(picks(games).map(p => [p.hero, p.games, p.wins]), [[2, 5, 2], [3, 4, 4], [1, 3, 1]]);
});

test("queue card: the late item first, else the enemy, else nothing", () => {
  const late = played(8, 3, 1, 0, [[2, 27 * 60]]), onTime = played(8, 3, 1, 0, [[2, 22 * 60]]);
  const [a] = picks(late, { rows: [lost] });
  assert.deepEqual([a.late.key, a.late.usual, a.late.you, a.enemy], ["bkb", 22, 27, undefined]);
  const [b] = picks(onTime, { rows: [lost] });
  assert.deepEqual(b.enemy, { id: 14, n: 4, lost: 3, key: "good" });
  for (const rows of [[], [{ ...lost, won: 2 }], [{ ...lost, hero: 1 }]]) {
    assert.deepEqual(picks(onTime, { rows }), [{ hero: 8, games: 3, wins: 1, pos: 1 }]);
  }
});

test("queue card: free only uses the server's target, founders only their own games", () => {
  const games = played(8, 3, 0, 0, [[2, 27 * 60]]);
  const target = { hero: 8, pos: 1, key: "blink", usual: 14, you: 19, late: true };
  assert.equal(picks(games, { target, founder: false })[0].late.key, "blink");
  assert.equal(picks(games, { target })[0].late.key, "bkb");
  assert.equal(picks(games, { founder: false })[0].late, undefined);
  assert.equal(picks(games, { target: { ...target, late: false }, founder: false })[0].late, undefined);
  assert.equal(picks(games, { target: { ...target, hero: 1 }, founder: false })[0].late, undefined);
});

test("queue card note: only free, not ended, and only when a hero has no line", () => {
  const all = [{ late: {} }, { enemy: {} }], missing = [{ late: {} }, {}];
  assert.equal(queueNote(missing, false, false), "Founders get a tip for each of these heroes when their games show one.");
  assert.equal(queueNote(all, false, false), null);
  assert.equal(queueNote(missing, false, true), null);
  assert.equal(queueNote(missing, true, false), null);
});

test("queue card: the role played most on the hero, linked by the hero pool's rule", () => {
  const S = { role_strength: { "8:1": [900, 50, 49, 51, 1], "8:3": [900, 50, 49, 51, 0] } };
  const link = games => globalThis.roleHref(S, "juggernaut", 8, picks(games)[0].pos);
  const at = (pos, n) => played(8, n).map(g => ({ ...g, position: pos }));
  assert.equal(link([...at(1, 2), ...at(3, 3)]), "/heroes/juggernaut/pos-3/");
  assert.equal(link(at(null, 3)), "/heroes/juggernaut/");   // role unknown
  assert.equal(link(at(2, 3)), "/heroes/juggernaut/");      // role without a page
  assert.equal(picks(at(null, 3), { target: { hero: 8, pos: 3 }, founder: false })[0].pos, 3);
});

test("queue card: the pool's swap for the late item, founders only", () => {
  const { poolFix, swapWords } = createRequire(import.meta.url)("../site/static/heropool.js");
  // Late Blink (usual 14) with BKB, bought for the same job, linked to more ΔW: the pool's "Fix the build" swap.
  const D2 = { ...P, items: { ...P.items, x: ["X", "", 2250] }, item_all: { ...P.item_all, x: [0, 9000] },
    hero: { 8: { blink: [-40, 900, 0, 0, 0, 14], x: [40, 900, 0, 0, 0, 19] } } };
  const S = { ...Q, ids: { ...Q.ids, 9: "blink" }, roles: { blink: "go", x: "go" }, parts: {},
              pos_minutes: { "8:1:blink": [14, 500] } };
  const games = played(8, 3, 0, 0, [[9, 20 * 60]]);
  const card = (R, founder = true, target = null) => queueHeroes(D2, R, games, [], target, founder)[0];
  const [a] = [card(S)];
  assert.equal(a.late.key, "blink");
  assert.deepEqual([a.fix.key, a.fix.other], ["blink", "x"]);
  assert.deepEqual(a.fix, poolFix(S, games.map(g => compareGame(D2, S, g)), 8, "blink"));
  assert.equal(swapWords(D2, a.fix, v => `+${v / 10}`).join(""),
    "Blink: X does the same job and was linked to a bigger ΔW (+4) in 3 of 3 games.");
  assert.equal(poolFix(S, games.map(g => compareGame(D2, S, g)), 8, "x"), null, "fix row on another item");
  assert.equal(card({ ...S, roles: {} }).fix, undefined, "no fix row");
  assert.equal(card(S, false, { hero: 8, pos: 1, key: "blink", usual: 14, you: 20, late: true }).fix, undefined, "free");

  // Free gets one full game. "X over Blink" there and "buy Blink sooner" on the card would be two answers.
  const target = { hero: 8, pos: 1, key: "blink", usual: 14, you: 20, late: true };
  const free = (R, list = games) => queueHeroes(D2, R, list, [], target, false).find(p => p.hero === 8).late;
  assert.equal(free(S), undefined, "latest game swaps Blink out");
  assert.equal(free({ ...S, roles: {} }), target, "latest game has no swap");
  assert.equal(free(S, [...played(9, 1, 0, 9), ...games]), target, "latest game is another hero");

  // The latest game's "from behind, our games favour Y" line about Blink: no "buy Blink sooner" beside it.
  const behind = (said, list = games) => queueHeroes(D2, { ...S, roles: {} }, list, [], target, false, said).find(p => p.hero === 8).late;
  assert.equal(behind("blink"), undefined, "line is about Blink");
  assert.equal(behind("x"), target, "line is about another item");
  assert.equal(behind("blink", [...played(9, 1, 0, 9), ...games]), target, "latest game is another hero");

  // Founders: the same, unless the pool's swap words are what the card says.
  const own = (R, list, said) => queueHeroes(D2, R, list, [], null, true, said)[0];
  // A hero the pool doesn't call "Fix the build" (mostly good buys, only the latest game swaps Blink out): no words
  // to say the swap, so no target.
  const G = { ...D2, items: { ...D2.items, y: ["Y", "", 3000] }, item_all: { ...D2.item_all, y: [0, 9000] },
    hero: { 8: { ...D2.hero[8], y: [300, 900, 0, 0, 0, 19] } } };
  const T = { ...S, ids: { ...S.ids, 7: "y", 8: "x" } };
  const good = [[7, 25 * 60]], once = [{ ...games[0], buys: [...games[0].buys, ...good] },
    ...games.slice(1).map(g => ({ ...g, buys: [...g.buys, [8, 19 * 60], ...good] }))];
  const late = (R, said) => queueHeroes(G, R, once, [], null, true, said)[0].late;
  assert.equal(poolFix(T, once.map(g => compareGame(G, T, g)), 8, "blink"), null);
  assert.equal(late(T), undefined, "latest game swaps Blink out");
  assert.equal(late({ ...T, roles: {} }).key, "blink", "no swap, no line");
  assert.equal(late({ ...T, roles: {} }, "blink"), undefined, "line is about Blink");
  assert.equal(own(S, games, "blink").fix.other, "x", "the card already says the swap");
});

test("queue card, free: a locked newest game (no buys) doesn't break it", () => {
  const locked = start => ({ hero: 8, won: false, start });
  const full = { ...played(8, 1)[0], start: 0 };
  const target = { hero: 8, pos: 1, key: "blink", usual: 14, you: 20, late: true };
  const [pick] = queueHeroes(P, Q, [locked(3), locked(2), full], [], target, false);
  assert.equal(pick.late, target);
});

/* A panel whose heading is the summary of a closed fold, itself inside another closed fold. */
function foldedPanel() {
  const outer = { open: false, parentElement: { closest: () => null } };
  const inner = { open: false, parentElement: { closest: () => outer } };
  const head = { tagName: "SUMMARY", focused: 0, closest: () => inner, focus() { this.focused++; } };
  return { inner, outer, head, box: { querySelector: () => head, scrollIntoView() {} } };
}

test("a jump link opens the closed folds around the panel's heading", () => {
  const p = foldedPanel();
  jumpTo({ querySelector: () => p.box }, {}, "#me-week");
  assert.deepEqual([p.inner.open, p.outer.open, p.head.focused], [true, true, 1]);
});

test("a direct link to a panel opens it, on page load and on hash change", async () => {
  let p = foldedPanel();
  const node = () => ({ textContent: "", children: [], lastChild: null, classList: { add() {}, remove() {} },
    querySelector() { return (this.kid ||= node()); }, hasAttribute: () => false,
    setAttribute() {}, append() {}, before() {}, after() {}, remove() {}, replaceChildren() {} });
  const root = node(), on = {}, window = { addEventListener: (type, f) => { on[type] = f; } };
  vm.runInNewContext(readFileSync(new URL("../site/static/report.js", import.meta.url), "utf8"), {
    window, scoreDraft() {}, signedTenths: String, myHeroes() {}, enemyParts() {}, groupRows() {}, topItems() {},
    document: { querySelector: s => (s === "[data-report]" ? root : s === "#me-week" ? p.box : null), createElement: node, getElementById: () => null },
    location: { hash: "#me-week" }, localStorage: { getItem: () => null }, AbortSignal,
    fetch: async url => ({ ok: true, json: async () => (url === "/api/games" ? { plan: "free", games: [], total: 0 } : { heroes: [], items: {} }) }),
  });
  await window.dotawpaReport({ plan: "free" });
  assert.deepEqual([p.inner.open, p.head.focused], [true, 1], "page load");
  p = foldedPanel();
  on.hashchange();
  assert.deepEqual([p.inner.open, p.head.focused], [true, 1], "hash change");
});

test("a curve point's minute is its bin when stored", () => {
  const { boughtAt } = require2("../site/static/report.js");
  assert.equal(boughtAt(21.4), "around 21 min");
  assert.equal(boughtAt(21.4, [20, 23]), "at 20-23 min");
  assert.equal(boughtAt(55, [50, null]), "at 50+ min");
});

/* /api/games answering with a body that is not JSON (a Cloudflare error page): the status line and the button under it. */
async function htmlAnswer(code, body = "<!doctype html>") {
  const node = () => ({ textContent: "", children: [], lastChild: null, classList: { add() {}, remove() {} },
    querySelector(s) { return s.endsWith("> *") ? null : (this.kid ||= node()); }, hasAttribute: () => false,
    setAttribute() {}, addEventListener() {}, append(...k) { this.textContent += k.join(""); }, before() {}, after(x) { this.next = x; }, remove() {}, replaceChildren() {} });
  const root = node(), window = { addEventListener() {} };
  vm.runInNewContext(readFileSync(new URL("../site/static/report.js", import.meta.url), "utf8"), {
    window, scoreDraft() {}, signedTenths: String, myHeroes() {}, enemyParts() {}, groupRows() {}, topItems() {},
    document: { querySelector: s => (s === "[data-report]" ? root : null), createElement: node, getElementById: () => null },
    location: { hash: "" }, localStorage: { getItem: () => null }, AbortSignal,
    fetch: async url => (url === "/api/games"
      ? { ok: code < 400, status: code, json: async () => JSON.parse(body) }
      : { ok: true, status: 200, json: async () => ({ heroes: [], items: {} }) }),
  });
  await window.dotawpaReport({ plan: "free" });
  const status = root.querySelector("[data-report-status]");
  return [status.textContent, status.next.textContent];
}

test("an error page that is not JSON: the status code picks the text", async () => {
  const [signedOut, signIn] = await htmlAnswer(401);
  assert.match(signedOut, /^You've been signed out/);
  assert.equal(signIn, "Sign in with Steam");
  assert.match((await htmlAnswer(502))[0], /isn't available right now/);
  assert.match((await htmlAnswer(429))[0], /isn't available right now/);
  assert.equal((await htmlAnswer(200))[0], "Your games report didn't load. Try again.");
});

test("an error answer whose body is null does not throw", async () => {
  assert.match((await htmlAnswer(502, "null"))[0], /isn't available right now/);
});
