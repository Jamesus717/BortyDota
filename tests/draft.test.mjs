// Run: node --test tests/draft.test.mjs   (no install needed, Node 18+)
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const { scoreDraft, itemTier, groupRows, signedTenths, parsePicks, defaultRole, refocusAfterRemove, copyLink, mayAutoBuild, buyFirst } = createRequire(import.meta.url)("../site/static/draft.js");

// draft.json row: [base, buys, raw dW, win rate, W at buy, minute]
const D = {
  items: { bkb: ["Black King Bar", "bkb.png"], blink: ["Blink Dagger", "blink.png"], thin: ["Thin Item", "t.png"], gone: ["Gone", "g.png"] },
  hero: {
    1: {
      bkb: [10, 400, 0, 0, 0, 20],
      blink: [20, 150, 0, 0, 0, 12],
      thin: [50, 29, 0, 0, 0, 5],      // under 30 buys: hidden
      unknown: [40, 500, 0, 0, 0, 5],  // not in D.items: hidden
      gone: [5, 60, 0, 0, 0, 30],      // under 100 buys: early sign
    },
  },
  vs: { bkb: { 7: [15, 200], 8: [-4, 40] }, blink: { 7: [-5, 90] } },
  vsAvg: {},   // too few items here for a fair average: these cases check the other rules
};

test("score is base plus each enemy adjustment, best first", () => {
  const rows = scoreDraft(D, 1, [7, 8]);
  assert.deepEqual(rows.map(r => [r.key, r.score]), [["bkb", 21], ["blink", 15], ["gone", 5]]);
});

test("enemies with no adjustment count as zero", () => {
  const bkb = scoreDraft(D, 1, [9]).find(r => r.key === "bkb");
  assert.equal(bkb.score, 10);
  assert.deepEqual(bkb.adj, [{ id: 9, v: 0, n: 0 }]);
});

test("unknown hero gives no rows", () => {
  assert.deepEqual(scoreDraft(D, 99, [7]), []);
});

test("rows under 30 buys or without an item name are hidden", () => {
  const keys = scoreDraft(D, 1, []).map(r => r.key);
  assert.ok(!keys.includes("thin") && !keys.includes("unknown"));
});

test("signedTenths shows one decimal and a true minus", () => {
  assert.equal(signedTenths(15), "+1.5%");
  assert.equal(signedTenths(-4), "−0.4%");
  assert.equal(signedTenths(0), "0.0%");
});

test("parsePicks drops unknown, duplicate and own-hero enemies and caps at 5", () => {
  const bySlug = new Map(["a", "b", "c", "d", "e", "f", "g"].map(s => [s, { slug: s }]));
  const p = parsePicks(new URLSearchParams("hero=a&vs=a,b,b,nope,c,d,e,f,g"), bySlug);
  assert.equal(p.mine.slug, "a");
  assert.deepEqual(p.enemies.map(h => h.slug), ["b", "c", "d", "e", "f"]);
  assert.deepEqual(parsePicks(new URLSearchParams(""), bySlug), { mine: null, enemies: [], pos: null });
});

// Role picker: D.roles[hero][pos] = {g: games, i: {item: [dW tenths, buys]}}
const R = { ...D, roles: { 1: { 1: { g: 900, i: { bkb: [70, 540], blink: [-10, 31], gone: [90, 20] } }, 5: { g: 40, i: {} } } } };

test("a role number is shrunk toward the all-role base by its buys", () => {
  const bkb = scoreDraft(R, 1, [], "1").find(r => r.key === "bkb");
  assert.equal(bkb.base, Math.round((540 * 70 + 60 * 10) / 600));   // 63
  assert.equal(bkb.n, 540);
  assert.equal(bkb.fallback, false);
});

test("an item thin in the role keeps the all-role base and is marked fallback", () => {
  const rows = scoreDraft(R, 1, [], "1");
  const gone = rows.find(r => r.key === "gone");   // 20 role buys, under 30
  assert.deepEqual([gone.base, gone.n, gone.fallback], [5, 60, true]);
  assert.equal(rows[0].key, "bkb");
});

test("changing role changes the ranking", () => {
  assert.notDeepEqual(scoreDraft(R, 1, [], "1").map(r => r.key), scoreDraft(R, 1, [], "5").map(r => r.key));
  assert.deepEqual(scoreDraft(R, 1, [], "5").map(r => r.key), ["blink", "bkb", "gone"]);   // no role rows: all-role order
});

test("no pos or no role data is the old all-role result", () => {
  assert.deepEqual(scoreDraft(R, 1, [7]), scoreDraft(D, 1, [7]));
  assert.ok(scoreDraft(D, 1, [], "1").every(r => !r.fallback));
});

test("parsePicks reads pos 1-5 only; defaultRole is the most played", () => {
  const bySlug = new Map([["axe", { id: 1 }]]);
  assert.equal(parsePicks(new URLSearchParams("hero=axe&pos=3"), bySlug).pos, "3");
  assert.equal(parsePicks(new URLSearchParams("hero=axe&pos=9"), bySlug).pos, null);
  assert.equal(parsePicks(new URLSearchParams("hero=axe"), bySlug).pos, null);
  assert.equal(defaultRole(R, 1), "1");
  assert.equal(defaultRole(R, 2), null);
});

test("removing a chip refocuses the search box for keyboard and mouse, not for a tap", () => {
  assert.equal(refocusAfterRemove(0, false), true);    // keyboard
  assert.equal(refocusAfterRemove(1, true), true);     // mouse
  assert.equal(refocusAfterRemove(1, false), false);   // tap
});

test("copyLink copies the link, or shows it selected when the clipboard is blocked or missing", async () => {
  const run = async clipboard => {
    const field = { hidden: true, value: "", focus() {}, select() { this.selected = true; } }, said = [];
    await copyLink("https://x.test/draft/?hero=axe", clipboard, field, t => said.push(t));
    return { field, said };
  };
  let copied;
  const ok = await run({ writeText: async t => { copied = t; } });
  assert.equal(copied, "https://x.test/draft/?hero=axe");
  assert.deepEqual([ok.said, ok.field.hidden], [["Link copied"], true]);
  for (const blocked of [{ writeText: async () => { throw new Error("denied"); } }, undefined]) {
    const { field, said } = await run(blocked);
    assert.deepEqual([said, field.hidden, field.value, field.selected], [["Copy the link below"], false, "https://x.test/draft/?hero=axe", true]);
  }
});

// "Playing now": {all|role: {item: [dW, {state: [buys, dW]}]}} in points; scores are tenths
const { applyState, stateWhy, enemyParts, otherRows, groupByMinute, stepMinute, loadGame, canRestore } = createRequire(import.meta.url)("../site/static/draft.js");
const ING = { all: { bkb: [1, { behind: [540, 2], ahead: [99, 9] }], blink: [2, { behind: [100, 1] }] } };
const rows = () => scoreDraft(D, 1, []);   // blink 20, bkb 10, gone 5

test("state moves a score by the shrunk difference and says who climbed", () => {
  const after = applyState(rows(), ING, "behind");
  assert.deepEqual(after.map(r => r.key), ["bkb", "blink", "gone"]);
  assert.equal(after[0].score, 10 + 9);
  assert.equal(after[1].score, 20 - 6);
  assert.equal(stateWhy(after[0], "behind"), "Up 1: does better than usual when behind (+0.9%, 540 buys)");
  assert.equal(stateWhy(after[1], "behind"), "Does worse than usual when behind (−0.6%, 100 buys)");
  assert.deepEqual(applyState(rows(), ING, null), rows());
  assert.deepEqual(applyState(rows(), null, "behind"), rows());
});

test("under 100 buys, or no row at all, changes nothing and says so", () => {
  const after = applyState(rows(), ING, "ahead");
  assert.deepEqual(after.map(r => [r.key, r.score]), [["blink", 20], ["bkb", 10], ["gone", 5]]);
  assert.ok(after.every(r => stateWhy(r, "ahead") === "Not enough games when ahead"));
});

test("the minute only groups by usual buy time", () => {
  const list = [["a", 14.6], ["b", 30], ["c", 31], ["d", 15], ["e", 0]].map(([key, minute]) => ({ key, minute }));
  assert.deepEqual(groupByMinute(list, 20).map(([h, g]) => [h, g.map(r => r.key).join("")]),
    [["Around now", "abd"], ["Later", "c"], ["No usual buy time", "e"]]);
  assert.deepEqual(groupByMinute(list, 40).map(g => g[0]), ["Usually bought earlier", "No usual buy time"]);
  assert.deepEqual(groupByMinute(list, null), [["", list]]);
  assert.deepEqual([stepMinute(null, 1), stepMinute(10, 1), stepMinute(5, -1), stepMinute(90, 1), stepMinute(null, -1)], [10, 15, null, 90, null]);
});

test("a saved game survives a reload for the same lineup only, and never costs a free use", () => {
  const saved = JSON.stringify({ picks: "1,7", bought: ["bkb"], state: "behind", minute: 20 });
  const game = loadGame(saved, "1,7");
  assert.deepEqual([game.bought, game.state, game.minute], [["bkb"], "behind", 20]);
  assert.deepEqual(loadGame(saved, "1,8"), { picks: "1,8", bought: [], state: null, minute: null });
  assert.deepEqual(loadGame("junk", "1,7").bought, []);
  assert.equal(canRestore(game, "1,7", false), true);    // already paid for today
  assert.equal(canRestore(game, "1,8", false), false);   // would cost a use: wait for the button
  assert.equal(canRestore(game, null, true), true);      // founder
  assert.equal(canRestore(loadGame(null, "1,7"), "1,7", false), false);
});

test("with a state chosen, usual + enemy tags + other enemies + state add up to the score", () => {
  const parts = scoreDraft({ ...D, vs: { bkb: { 7: [15, 200], 8: [2, 300], 9: [1, 90] } } }, 1, [7, 8, 9]);
  const bkb = applyState(parts, ING, "behind").find(r => r.key === "bkb");
  const tags = bkb.adj.filter(a => Math.abs(a.v) >= 3).reduce((s, a) => s + a.v, 0);
  assert.equal(enemyParts(bkb).rest, 3);
  assert.equal(bkb.base + tags + enemyParts(bkb).rest + bkb.shift, bkb.score);
  const plain = parts.find(r => r.key === "bkb");   // no state chosen: the small effects still show
  assert.equal(enemyParts(plain).rest, 3);
  const cited = enemyParts(plain, 250);   // a buy floor (the report has one): thinner effects join "other enemies"
  assert.deepEqual(cited.tags, []);
  assert.equal(plain.base + cited.tags.reduce((s, a) => s + a.v, 0) + cited.rest, plain.score);
});

test("every scored row is in a list or among the other items, best first", () => {
  const list = ["a", "b", "c", "d"].map(key => ({ key }));
  assert.deepEqual(otherRows(list, { core: [list[2]], best: [list[0]], rare: [] }).map(r => r.key), ["b", "d"]);
});

const ROLED = { ...ING, 1: { bkb: [3, { behind: [240, 2] }] } };

test("a picked role uses its own cell against its own item number, else all roles and says so", () => {
  const [bkb, blink, gone] = ["bkb", "blink", "gone"].map(k => applyState(rows(), ROLED, "behind", "1").find(r => r.key === k));
  assert.deepEqual([bkb.role, bkb.shift, bkb.stateN, bkb.score], ["1", -8, 240, 2]);   // (2 - 3) * 240/300, not the all-role (2 - 1)
  assert.equal(bkb.base + bkb.shift, bkb.score);
  assert.equal(stateWhy(bkb, "behind"), "Does worse than usual as Pos 1 Carry when behind (−0.8%, 240 buys)");
  assert.deepEqual([blink.role, blink.shift], [null, -6]);
  assert.equal(stateWhy(blink, "behind"), "Does worse than usual when behind (−0.6%, 100 buys, all roles)");
  assert.equal(stateWhy(gone, "behind"), "Not enough games when behind");
  assert.equal(stateWhy({ role: null, shift: 0, thin: false, up: 0, stateN: 300 }, "even"), "Same as usual when even (300 buys, all roles)");
});

// "Your heroes against this lineup" and the habit line
const { myHeroes, recentPlay, habitLine } = createRequire(import.meta.url)("../site/static/draft.js");

test("own heroes rank by mean matchup win rate minus usual; thin and missing pairs are skipped", () => {
  const C = { heroes: { 1: ["A", "a", 0, 50], 2: ["B", "b", 0, 52], 3: ["C", "c", 0, 50], 7: ["E", "e", 0, 50] },
    h2h: { "1|7": [200, 56], "1|8": [300, 52], "2|7": [500, 55], "2|8": [99, 90], "3|7": [50, 90], "7|8": [900, 90] } };
  const games = [1, 2, 2, 3, 7, 9].map(hero => ({ hero }));
  assert.deepEqual(myHeroes(C, games, [7, 8]), [{ id: 1, played: 1, known: 2, score: 4 }, { id: 2, played: 2, known: 1, score: 3 }]);
  const many = { heroes: {}, h2h: {} };
  for (let i = 1; i <= 8; i++) { many.heroes[i] = ["H", "h", 0, 50]; many.h2h[`${i}|20`] = [100, 50 + i]; }
  assert.deepEqual(myHeroes(many, [1, 2, 3, 4, 5, 6, 7, 8].map(hero => ({ hero })), [20]).map(r => r.id), [8, 7, 6, 5, 4]);
});

test("signed out never calls /api/games; failed, private and empty answers give nothing", async () => {
  let calls = 0;
  const answer = (body, ok = true) => async () => { calls++; return { ok, json: async () => body }; };
  assert.equal(await recentPlay(false, answer({ games: [{ hero: 1 }] })), null);
  assert.equal(calls, 0);
  for (const get of [answer({ error: "busy" }, false), answer({ private: true, games: [] }), answer({ games: [], locked: [] }),
                     async () => { throw new Error("timeout"); }]) assert.equal(await recentPlay(true, get), null);
  const free = await recentPlay(true, answer({ games: [{ hero: 1 }], locked: [{ hero: 2 }], habit: { key: "bkb" } }));
  assert.deepEqual([free.games.map(g => g.hero), free.habit.key], [[1, 2], "bkb"]);
});

test("a free use is spent in one place: Recommend or a shared link", () => {
  const src = readFileSync(new URL("../site/static/draft.js", import.meta.url), "utf8");
  assert.equal(src.match(/\bspend\(/g).length, 2);   // its definition and the one call
  assert.match(src, /function draft\(\)[\s\S]{0,300}\bspend\(picks\)/);
  assert.equal(src.match(/\bdraft\(\)/g).length, 3);   // its definition, the button, openLink()
  assert.match(src, /const link = !prefilled && posManual && mine && enemies\.length &&/);   // a part link never draws by itself
});

test("the habit line leaves out the usual minute when the data has none", () => {
  const h = { key: "bkb", late: 4, of: 7 };
  assert.equal(habitLine(h, "Black King Bar", [19.5, 3193]), "Black King Bar late in 4 of your last 7. Usual here: 19.5 min.");
  assert.equal(habitLine(h, "Black King Bar", undefined), "Black King Bar late in 4 of your last 7.");
});

test("a shared full link builds on load: a use once, free again, never past the limit", () => {
  assert.ok(mayAutoBuild("navigate", false, false, 3));    // first arrival: costs a use, as a tap would
  assert.ok(mayAutoBuild("reload", false, true, 0));       // the same lineup again is free, even with none left
  assert.ok(!mayAutoBuild("reload", false, false, 3));     // a reload of picks never paid for spends nothing
  assert.ok(!mayAutoBuild("back_forward", false, false, 3));
  assert.ok(!mayAutoBuild("navigate", false, false, 0));   // none left: the button and its message, as before
  assert.ok(mayAutoBuild("navigate", true, false, Infinity));
});

test("phones: Recommend does not stick over the enemy picker, even with no enemies chosen", () => {
  const src = readFileSync(new URL("../site/static/draft.js", import.meta.url), "utf8");
  const code = src.slice(src.indexOf("function pin()"), src.indexOf('addEventListener("scroll", pin'));
  const unpinned = pickerBottom => {
    let on;
    const go = { parentNode: { offsetHeight: 115, classList: { toggle: (_c, v) => { on = v; } } } };
    // an empty #enemies is display:none, so its own box is all zeros
    const enemies = { getBoundingClientRect: () => ({ bottom: 0 }), parentNode: { getBoundingClientRect: () => ({ bottom: pickerBottom }) } };
    new Function("go", "$", "innerHeight", `${code} pin();`)(go, () => enemies, 800);
    return on;
  };
  assert.equal(unpinned(793), true);    // hero-only link at 375: the search box would be covered
  assert.equal(unpinned(600), false);
});

test("a shared link with no free uses left, or no JavaScript, says why there is no build", () => {
  const src = readFileSync(new URL("../site/static/draft.js", import.meta.url), "utf8");
  assert.match(src, /left\(\) > 0 \? [^:]+: "No free Counter items uses left today"/);
  const py = readFileSync(new URL("../site/build_site.py", import.meta.url), "utf8");
  assert.match(py, /<noscript><p>Counter items needs JavaScript\./);
});

test("usually bought first: the earliest shown item by usual minute, only when it isn't #1", () => {
  const rows = (...m) => m.map((minute, i) => ({ key: `i${i}`, minute }));
  assert.equal(buyFirst(rows(33, 15, 20)).key, "i1");
  assert.equal(buyFirst(rows(33, undefined, 0, null, 15)).key, "i4");   // no usual minute: skipped
  assert.equal(buyFirst(rows(33, null, 0)), null);                      // under 2 with a minute
  assert.equal(buyFirst([]), null);
  assert.equal(buyFirst(rows(15, 33)), null);                           // #1 is already the earliest
  assert.equal(buyFirst(rows(15.4, 14.6)), null);                       // both show as 15 min
  assert.equal(buyFirst(rows(null, 33, 15)).key, "i2");                 // #1 has no minute
});

test("usually bought first: from the main list without owned items, hidden once a game minute is set, as text", () => {
  const src = readFileSync(new URL("../site/static/draft.js", import.meta.url), "utf8");
  assert.match(src, /applyState\(scored\.filter\(r => !game\.bought\.includes\(r\.key\)\)[^;]*;\s*const \{ core, best, rare \} = groupRows\(rows\)/);
  assert.match(src, /game\.minute == null && !core\.length && buyFirst\(best\)/);
  assert.match(src, /el\("p", "muted", `Usually bought first: /);
});

// Axe pos 3 shaped data: share = buys / games of the same numbers
const AXE = {
  items: Object.fromEntries(["blink", "blade_mail", "crimson", "pipe", "travel_boots", "travel_boots_2", "a", "b", "c", "d"].map(k => [k, [k, `${k}.png`]])),
  hero: { 2: { blink: [11, 13000, 0, 0, 0, 16], blade_mail: [7, 11000, 0, 0, 0, 12], crimson: [20, 3000, 0, 0, 0, 30],
               pipe: [60, 250, 0, 0, 0, 25], travel_boots: [80, 200, 0, 0, 0, 40], travel_boots_2: [90, 120, 0, 0, 0, 50] } },
  vs: { pipe: { 7: [4, 500], 8: [1, 500] }, travel_boots: { 7: [30, 500] } },
  vsAvg: {},   // too few items here for a fair average: these cases check the other rules
  roles: { 2: { 3: { g: 12000, i: { blink: [12, 11900], blade_mail: [6, 10900], crimson: [21, 2800], pipe: [60, 240], travel_boots: [80, 180], travel_boots_2: [90, 100] } } } },
  all: { 2: { g: 13600, i: { blink: 13360, blade_mail: 11900, crimson: 3000, pipe: 250, travel_boots: 200, travel_boots_2: 120 } } },
};
const keys = g => Object.fromEntries(Object.entries(g).map(([k, v]) => [k, v.map(r => r.key)]));

test("core items lead in buying order; rare and Travel items don't, with no or five enemies", () => {
  const none = keys(groupRows(scoreDraft(AXE, 2, [], "3")));
  assert.deepEqual(none, { core: ["blade_mail", "blink"], best: ["crimson"], rare: [] });
  const five = keys(groupRows(scoreDraft(AXE, 2, [7, 8, 9, 10, 11], "3")));   // Pipe +0.5 now; Travel still out
  assert.deepEqual(five, { core: ["blade_mail", "blink"], best: ["crimson"], rare: ["pipe"] });
  assert.deepEqual(keys(groupRows(scoreDraft(AXE, 2, [7], "3"))).rare, []);   // +0.4 is not enough
});

test("the share comes from the same games as the score", () => {
  const role = scoreDraft(AXE, 2, [], "3").find(r => r.key === "blink"), all = scoreDraft(AXE, 2, []).find(r => r.key === "blink");
  assert.deepEqual([role.share, all.share], [11900 / 12000, 13360 / 13600]);
});

test("a role with few games on the hero falls back to all-role shares; a big role never makes a fallback item core", () => {
  const roles = g => ({ ...AXE, roles: { 2: { 3: { g, i: {} } } } });
  assert.deepEqual(keys(groupRows(scoreDraft(roles(40), 2, [], "3"))).core, ["blade_mail", "blink"]);
  assert.deepEqual(keys(groupRows(scoreDraft(roles(5000), 2, [], "3"))).core, []);
});

test("Travel only when most games buy it; an unknown share is an ordinary item", () => {
  assert.equal(itemTier("travel_boots", 0.6, 0), "core");
  assert.equal(itemTier("travel_boots_2", 0.3, 50), null);
  assert.equal(itemTier("pipe", null, 0), "best");
});

test("core holds five at most, the most bought; the rest join the other list", () => {
  const rows = [1, 2, 3, 4, 5, 6].map(i => ({ key: `i${i}`, tier: "core", share: 1 - i / 100, n: 500, minute: 30 - i }));
  assert.deepEqual(keys(groupRows(rows)), { core: ["i5", "i4", "i3", "i2", "i1"], best: ["i6"], rare: [] });
});

const { vsAverages } = createRequire(import.meta.url)("../site/static/draft.js");

test("each enemy's buy-weighted average over items is taken off", () => {
  const vs = { a: { 7: [20, 300], 8: [-6, 100] }, b: { 7: [0, 100], 8: [-2, 300] } };
  assert.deepEqual(vsAverages(vs), { 7: 15, 8: -3 });
  const hero = { 1: { a: [0, 500, 0, 0, 0, 10], b: [0, 500, 0, 0, 0, 10], c: [0, 500, 0, 0, 0, 10] } };
  const rows = scoreDraft({ hero, items: { a: [], b: [], c: [] }, vs }, 1, [7, 8]);
  assert.deepEqual(rows.map(r => [r.key, r.score]), [["a", 2], ["c", -12], ["b", -14]]);
  for (const id of [7, 8]) {
    const [sum, buys] = Object.entries(vs).reduce(([s, t], [k, row]) => [s + rows.find(r => r.key === k).adj.find(a => a.id === id).v * row[id][1], t + row[id][1]], [0, 0]);
    assert.ok(Math.abs(sum / buys) <= 0.5);   // whole tenths: zero to the nearest tenth
  }
});

const { savedScroll } = createRequire(import.meta.url)("../site/static/draft.js");
test("the scroll position comes back only with Back, to the same lineup", () => {
  const saved = JSON.stringify(["?hero=axe", 900]);
  assert.equal(savedScroll(saved, "?hero=axe", "back_forward"), 900);
  assert.equal(savedScroll(saved, "?hero=axe", "navigate"), null);
  assert.equal(savedScroll(saved, "?hero=lion", "back_forward"), null);
  assert.equal(savedScroll(null, "?hero=axe", "back_forward"), null);
  assert.equal(savedScroll("junk", "?hero=axe", "back_forward"), null);
});
