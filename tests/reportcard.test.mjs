// Match report card (site/static/reportcard.js). Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import vm from "node:vm";
import { readFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const { letter, usual, timingMiss, gradeCard, season, kicker, SUBTITLE } = require("../site/static/reportcard.js");
const { compareGame } = require("../site/static/report.js");

// draft.json shape: item = [name, img, cost]; hero row = [base, buys, raw, wr, w0, typical minute].
const D = {
  heroes: [[8, "Juggernaut", "juggernaut", ""], [14, "Pudge", "pudge", ""]],
  items: { bfury: ["Battle Fury", "", 4100], manta: ["Manta Style", "", 4650], butterfly: ["Butterfly", "", 4975],
           yasha: ["Yasha", "", 2050], blink: ["Blink Dagger", "", 2250] },
  item_all: { bfury: [19, 9000], manta: [6, 9000], butterfly: [16, 9000], yasha: [11, 9000], blink: [14, 9000] },
  hero: { 8: { bfury: [19, 11344, 0, 0, 0, 14.6], manta: [6, 8570, 0, 0, 0, 22.7], butterfly: [16, 5248, 0, 0, 0, 24],
               yasha: [11, 400, 0, 0, 0, 18.4], blink: [14, 10206, 0, 0, 0, 25] } },
  vs: {},
};
// Curves: [minute, dW tenths, buys]. Battle Fury on Juggernaut peaks at 11.6 min (+2.8, 606 buys).
const R = {
  min_item_buys: 500, min_hero_buys: 100, small_hero_buys: 500, parts: {},
  roles: { bfury: "farm", manta: "damage", butterfly: "damage", yasha: "damage", blink: "mobility" },
  ids: { 145: "bfury", 147: "manta", 139: "butterfly", 170: "yasha", 1: "blink" },
  curves: {
    item: {},
    hero_item: {
      "8:bfury": [[11.6, 28, 606], [13.2, 24, 3579], [14.9, 19, 4486], [16.7, 12, 2116], [18.6, 5, 424], [20.6, -1, 90]],
      "8:manta": [[19.3, 1, 1184], [21.5, 2, 3261], [24.2, 5, 2106]],
    },
  },
  pos_minutes: { "8:1:bfury": [14.6, 11211] },
};

/** A compared buy in compareGame()'s shape. */
const buy = (key, minute, score, extra = {}) => ({ key, minute, compared: true, score, n: 5000, typical: 15, small: false,
                                                   adj: [], timing: null, swap: null, ...extra });
const result = (buys, extra = {}) => {
  const compared = buys.filter(b => b.compared);
  return { game: { id: 1, hero: 8, position: 1, won: true, enemies: [14], buys: [], ...(extra.game || {}) },
           buys, compared, worst: extra.worst ?? null, best: extra.best ?? null };
};
const onCurve = (key, minute) => {
  const pts = R.curves.hero_item[`8:${key}`];
  const near = pts.reduce((a, b) => (Math.abs(b[0] - minute) < Math.abs(a[0] - minute) ? b : a));
  const top = pts.filter(p => p[2] >= 100).reduce((a, b) => (b[1] > a[1] ? b : a));
  return { onHero: true, here: { minute: near[0], dw: near[1] }, top: { minute: top[0], dw: top[1] } };
};

test("letters: A from +1.5, B from +0.8, C from 0, D from -0.8, else F", () => {
  assert.deepEqual([15, 14.9, 8, 7.9, 0, -0.1, -8, -8.1].map(letter), ["A", "B", "B", "C", "C", "D", "D", "F"]);
});

test("fewer than 2 compared buys: no grade", () => {
  const one = gradeCard(D, R, result([buy("manta", 22, 30), { key: "yasha", minute: 18, compared: false }]));
  assert.equal(one.grade, null);
  assert.equal(one.compared, 1);
  assert.equal(gradeCard(D, R, result([])).grade, null);
});

test("the grade is the average enemy-adjusted ΔW of the compared buys", () => {
  assert.equal(gradeCard(D, R, result([buy("manta", 22, 20), buy("blink", 25, 12)])).grade, "A");   // +1.6
  assert.equal(gradeCard(D, R, result([buy("manta", 22, 10), buy("blink", 25, 7)])).grade, "B");    // +0.85
  assert.equal(gradeCard(D, R, result([buy("manta", 22, -10), buy("blink", 25, -8)])).grade, "F");  // -0.9
  assert.equal(gradeCard(D, R, result([buy("manta", 22, -10), buy("blink", 25, -7)])).grade, "D");  // -0.85 prints -0.8
});

test("a late buy is 3+ min past the best window and 0.5+ under its peak", () => {
  const g = { hero: 8, position: 1 };
  const late = timingMiss(R, g, buy("bfury", 19.2, 5, { timing: onCurve("bfury", 19.2) }));
  assert.deepEqual({ late: late.late, off: late.off, gap: late.gap }, { late: true, off: 7, gap: 23 });   // 19 min vs "around 12 min", as the line shows them
  assert.deepEqual(late.top, { minute: 11.6, dw: 28, n: 606 });
  assert.deepEqual(late.here, { minute: 18.6, dw: 5, n: 424 });
  assert.deepEqual(late.usual, { minute: 14.6, pos: 1, n: 11211 });
  // 2.9 min from the peak: not flagged, however big the gap
  assert.equal(timingMiss(R, g, buy("bfury", 14.5, 5, { timing: onCurve("bfury", 14.5) })), null);
  // far from the peak but only 0.4 under it: not flagged
  assert.equal(timingMiss(R, g, buy("manta", 19.5, 5, { timing: onCurve("manta", 19.5) })), null);
});

test("a buy at or before the usual minute is never called late, however far past the peak", () => {
  const b = buy("bfury", 16.6, 5);   // 5 min past the 11.6 peak and 1.6 under it
  const usualAt = minute => timingMiss({ ...R, pos_minutes: { "8:1:bfury": [minute, 9000] } }, { hero: 8, position: 1 }, b);
  assert.equal(usualAt(19), null);     // earlier than usual
  assert.equal(usualAt(17.4), null);   // both show as 17 min
  assert.equal(usualAt(15).off, 5);    // later than usual: flagged
});

test("no timing line without the hero's own curve, from a thin curve point, or for an uncompared buy", () => {
  const g = { hero: 8, position: 1 };
  assert.equal(timingMiss(R, { hero: 14, position: 1 }, buy("bfury", 19.2, 5)), null);   // no Pudge curve: no all-heroes fallback
  assert.equal(timingMiss(R, g, buy("bfury", 21, 5)), null);   // nearest point (20.6 min) has 90 buys
  assert.equal(timingMiss(R, g, { key: "bfury", minute: 19.2, compared: false }), null);
});

test("early buys are never flagged, and the best window stays near the usual minute", () => {
  // Blink usually at 25 min; the curve peaks at 42 min (late games) and dips at 24
  const curves = { ...R.curves, hero_item: { "8:blink": [[17, 2, 500], [21.6, 11, 2056], [24.4, 8, 2061], [27.8, 7, 2019], [41.9, 65, 213]] } };
  const rules = { ...R, curves, pos_minutes: { "8:1:blink": [25, 10027] } };
  const g = { hero: 8, position: 1 };
  assert.equal(timingMiss(rules, g, buy("blink", 26, 5)), null);        // not "16 min early": the 42 min peak is out of the window
  assert.equal(timingMiss(rules, g, buy("blink", 17.5, 5)), null);      // before the window's best point: never "early"
  const late = timingMiss(rules, g, buy("blink", 28, 5));
  assert.equal(late, null);                                             // 27.8 min point is only 0.4 under the 21.6 peak
  const later = timingMiss({ ...rules, curves: { ...curves, hero_item: { "8:blink": [[21.6, 11, 2056], [29, 3, 900]] } } }, g, buy("blink", 29, 5));
  assert.deepEqual([later.off, later.top.minute, later.here.minute, later.late], [7, 21.6, 29, true]);
});

test("2+ late buys drop the grade one letter; F stays F", () => {
  const lateBf = minute => buy("bfury", minute, 20, { timing: onCurve("bfury", minute) });
  const twoLate = gradeCard(D, R, result([lateBf(19.2), lateBf(18.5)]));
  assert.equal(twoLate.late, 2);
  assert.equal(twoLate.grade, "B");      // +2.0 is an A, one letter lower
  const oneLate = gradeCard(D, R, result([lateBf(19.2), buy("manta", 22, 20)]));
  assert.equal(oneLate.grade, "A");
  const bad = gradeCard(D, R, result([buy("bfury", 19.2, -30, { timing: onCurve("bfury", 19.2) }),
                                      buy("bfury", 18.5, -30, { timing: onCurve("bfury", 18.5) })]));
  assert.equal(bad.grade, "F");
});

test("the usual minute: this position when there's data for it, else all roles", () => {
  const b = buy("bfury", 19, 5, { typical: 15.1, n: 11344 });
  assert.deepEqual(usual(R, { hero: 8, position: 1 }, b), { minute: 14.6, pos: 1, n: 11211 });
  assert.deepEqual(usual(R, { hero: 8, position: 3 }, b), { minute: 15.1, pos: null, n: 11344 });
  assert.deepEqual(usual(R, { hero: 8, position: null }, b), { minute: 15.1, pos: null, n: 11344 });
  assert.deepEqual(usual({ ...R, pos_minutes: undefined }, { hero: 8, position: 1 }, b), { minute: 15.1, pos: null, n: 11344 });
});

test("at most 3 lines: the timing miss, then the swap, then the strongest buy, each with its sample", () => {
  const late = buy("bfury", 19.2, 5, { timing: onCurve("bfury", 19.2), n: 11344 });
  const manta = buy("manta", 22, 3, { n: 8570, swap: { key: "butterfly", score: 21, gap: 18, typical: 24, small: false } });
  const blink = buy("blink", 25, 25, { n: 10206, small: true });
  const card = gradeCard(D, R, result([late, manta, blink], { worst: manta, best: blink }));
  assert.deepEqual(card.lines.map(l => l.kind), ["timing", "swap", "best"]);
  assert.equal(card.lines[0].head, "Battle Fury 7 min past its best time");
  assert.match(card.lines[0].text, /usual on pos 1: 15 min, 11,211 buys/);
  assert.match(card.lines[0].text, /On Juggernaut, all roles, it's linked to the most ΔW around 12 min: \+2\.8% \(606 buys\) vs \+0\.5% around 19 min \(424 buys\)/);
  assert.equal(card.lines[1].head, "Butterfly over Manta Style");
  assert.match(card.lines[1].text, /\+0\.3% against these heroes \(8,570 buys on Juggernaut\).*\+2\.1% against these heroes \(5,248 buys\)/);
  assert.equal(card.lines[2].head, "Strongest buy: Blink Dagger");
  assert.equal(card.lines[2].small, true);
  for (const l of card.lines) assert.doesNotMatch(l.text, /caused/);
  assert.match(SUBTITLE, /not how you played/);
});

test("no lines when nothing stands out", () => {
  const card = gradeCard(D, R, result([buy("manta", 22, 3), buy("blink", 25, 4)]));
  assert.deepEqual(card.lines, []);
  assert.equal(card.grade, "C");
});

test("season: the average grade over the graded games", () => {
  const results = [result([buy("manta", 22, 20)]), result([buy("manta", 22, 5)], { game: { won: false } }), result([])];
  const cards = [{ grade: "A", late: 1 }, { grade: "C", late: 0 }, { grade: null, late: 0 }];
  assert.deepEqual(season(results, cards), { games: 3, wins: 2, graded: 2, buys: 2, average: 12.5, grade: "B", points: 3, late: 1,
                                             spread: { A: 1, B: 0, C: 1, D: 0, F: 0 } });
  assert.equal(season([], []).grade, null);
});

test("through compareGame: a Battle Fury bought at 19 min on Juggernaut pos 1 reads as late", () => {
  const game = { id: 7, hero: 8, position: 1, won: false, enemies: [14], start: 0, duration: 2400, kda: [1, 2, 3],
                 buys: [[145, 19 * 60 + 12], [147, 22 * 60], [139, 26 * 60]] };
  const card = gradeCard(D, R, compareGame(D, R, game));
  assert.equal(card.compared, 3);
  assert.equal(card.lines[0].head, "Battle Fury 7 min past its best time");
  assert.ok(card.grade);
});

test("share card top line leaves out a missing or junk start time", () => {
  const g = { won: true, position: 1 };
  assert.match(kicker({ ...g, start: 1766000000 }), /^Won · Pos 1 · \d{1,2} \w+$/);
  for (const start of [undefined, null, 0, -5, "junk", NaN, 1e20]) assert.equal(kicker({ ...g, start }), "Won · Pos 1");
});

test("the card says in words when late buys took a letter off, and only then", () => {
  const lateBf = (score) => buy("bfury", 19.2, score, { timing: onCurve("bfury", 19.2) });
  const two = score => gradeCard(D, R, result([lateBf(score), buy("bfury", 18.5, score, { timing: onCurve("bfury", 18.5) })]));
  assert.equal(two(20).drop, "B, one letter down: 2 items bought late.");
  assert.equal(two(-30).drop, null);   // F can't go lower
  assert.equal(gradeCard(D, R, result([lateBf(20), buy("manta", 22, 20)])).drop, null);
});

test("both numbers in the swap line are said to be against these heroes", () => {
  const manta = buy("manta", 22, 3, { swap: { key: "butterfly", score: 21, small: false } });
  const [line] = gradeCard(D, R, result([manta], { worst: manta })).lines;
  assert.equal(line.text.match(/against these heroes/g).length, 2);
});

test("no timing line for an item the advice swaps out; the grade and late count stay", () => {
  const bf = extra => buy("bfury", 19.2, 5, { timing: onCurve("bfury", 19.2), ...extra });
  const swapped = bf({ swap: { key: "butterfly", score: 21, gap: 16, typical: 19, small: false } });
  const plain = gradeCard(D, R, result([bf(), buy("manta", 22, 3)]));
  const card = gradeCard(D, R, result([swapped, buy("manta", 22, 3)], { worst: swapped }));
  assert.deepEqual(plain.lines.map(l => l.kind), ["timing"]);
  assert.deepEqual(card.lines.map(l => l.head), ["Butterfly over Battle Fury"]);
  assert.deepEqual([card.grade, card.late, card.misses], [plain.grade, plain.late, plain.misses]);
  // the "behind or ahead" line names the item
  assert.deepEqual(gradeCard(D, R, result([bf(), buy("manta", 22, 3)]), "bfury").lines, []);
  assert.deepEqual(gradeCard(D, R, result([bf(), buy("manta", 22, 3)]), "manta").lines, plain.lines);
});

test("a swapped-out item is not the strongest buy: the next one is, or there is no such line", () => {
  const bf = buy("bfury", 19.2, 30), manta = buy("manta", 22, 3);
  const best = (r, said) => gradeCard(D, R, r, said).lines.filter(l => l.kind === "best").map(l => l.head);
  assert.deepEqual(best(result([bf, manta], { best: bf })), ["Strongest buy: Battle Fury"]);
  // the "behind or ahead" line favours another item over it
  assert.deepEqual(best(result([bf, manta], { best: bf }), "bfury"), ["Strongest buy: Manta Style"]);
  assert.deepEqual(best(result([bf], { best: bf }), "bfury"), []);
  assert.deepEqual(best(result([bf, buy("manta", 22, -3)], { best: bf }), "bfury"), []);
  // a same-job swap on it that is not the game's biggest gap
  const swap = { key: "butterfly", score: 40, gap: 10, typical: 19, small: false };
  const swapped = buy("bfury", 19.2, 30, { swap }), worst = buy("echo_sabre", 10, -9, { swap: { ...swap, gap: 20 } });
  assert.deepEqual(best(result([swapped, manta, worst], { best: swapped, worst })), ["Strongest buy: Manta Style"]);
});

test("a late strongest buy keeps its number and says it was late", () => {
  const best = minute => {
    const b = buy("bfury", minute, 20);
    return gradeCard(D, R, result([b, buy("yasha", 18, 1)], { best: b })).lines.find(l => l.kind === "best").text;
  };
  // Usual on pos 1 is 14.6 (15 shown): 3+ whole minutes past it is late, as on the timing cards.
  assert.match(best(18), /^At 18 min, later than usual, linked to \+2\.0% /);
  assert.match(best(17), /^At 17 min, linked to \+2\.0% /);   // 2 min: the timeline doesn't call it late either
});

test("no grade: no buys says so, too few comparable buys says not enough data", () => {
  assert.equal(gradeCard(D, R, result([])).noData, "No core item buys recorded in this game.");
  assert.match(gradeCard(D, R, result([buy("manta", 22, 30)])).noData, /^Not enough data: fewer than 2/);
});

test("season card over one game: game, not games, on the tile and the picture", async () => {
  const make = () => ({ kids: [], on: {}, setAttribute() {}, append(...k) { this.kids.push(...k); },
    addEventListener(t, f) { this.on[t] = f; },
    get text() { return this.kids.map(k => k?.text ?? (typeof k === "string" ? k : "")).join("|"); } });
  const all = n => [n, ...(n?.kids || []).flatMap(all)];
  let box, shared;
  const root = { querySelectorAll: () => [], querySelector: s => (s === "[data-report-games]" ? { before: b => { box = b; } } : null) };
  const ctx = new Proxy({ measureText: () => ({ width: 0 }), createLinearGradient: () => ({ addColorStop() {} }),
    createRadialGradient: () => ({ addColorStop() {} }) }, { get: (t, k) => t[k] || (() => {}) });
  const window = { addEventListener() {}, matchMedia: () => ({ matches: true }),
    dotawpaReportMaths: require("../site/static/report.js"), dotawpaDate: () => "" };
  vm.runInNewContext(readFileSync(new URL("../site/static/reportcard.js", import.meta.url), "utf8"), {
    window, signedTenths: String, setTimeout, File: class {}, usualRow: globalThis.usualRow,
    document: { querySelector: s => (s === "[data-report]" ? root : null), getElementById: () => null,
      createElement: t => (t === "canvas" ? { getContext: () => ctx, toBlob: f => f({}) } : make()) },
    navigator: { canShare: () => true, share: async d => { shared = d; } },
  });
  const r = result([buy("manta", 22, 20), buy("yasha", 18, 5)]);
  window.dotawpaCard([r], D, R, { plan: "premium" });
  assert.match(box.text, /1 of 1\|game graded/);
  all(box).find(n => n?.on?.click).on.click();
  for (let i = 0; i < 20; i++) await new Promise(res => setImmediate(res));
  assert.equal(shared.title, "1 graded game");
});
