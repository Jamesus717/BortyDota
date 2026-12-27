// Verdicts are judged on the numbers shown. verdict_edges.json is shared with test_verdict_rounding.py.
// Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const { poolGroups } = require("../site/static/heropool.js");
const { buildsByHero, paceText } = require("../site/static/report.js");
const { gradeCard } = require("../site/static/reportcard.js");
const EDGES = JSON.parse(readFileSync(new URL("verdict_edges.json", import.meta.url), "utf8"));
const source = name => readFileSync(new URL(`../site/static/${name}`, import.meta.url), "utf8");
// One function's text out of a page script, from its first line to the line that closes it.
const cut = (name, head) => source(name).match(new RegExp(`\\n( *)function ${head}\\([^]*?\\n\\1}\\n`))[0];

test("counter picks: edge values", () => {
  for (const c of EDGES.counter) {
    const h2h = Object.fromEntries(c.rows.map((r, i) => [`a|${i}`, [300, ...r]]));
    const data = { heroes: { a: ["A", "a", 5000, c.base] }, h2h };
    const scores = vm.runInNewContext(`(${cut("counter.js", "scores")})`, { data });
    const [r] = scores(c.rows.map((_, i) => String(i)));
    assert.deepEqual([r.edge + 0, r.lo + 0, r.hi + 0, r.v],   // + 0: -0 prints as 0.0
      [c.edge, c.lo, c.hi, c.v], c.name);
  }
});

test("hero pool: verdict goes by the average shown", () => {
  for (const c of EDGES.pool) {
    const results = c.scores.map(score => ({ game: { hero: 8, position: 1, won: true }, buys: [],
                                             compared: [{ key: "x", score, minute: 10 }] }));
    const [g] = poolGroups({ curves: { hero_item: {} }, role_strength: {} }, results);
    assert.deepEqual([g.average + 0, g.verdict], [c.average, c.verdict], c.name);
  }
});

const buy = (score, swap) => ({ key: "blink", minute: 17.5, typical: 15.4, compared: true, score, swap, n: 900 });
const build = buys => buildsByHero({ hero: {} }, {}, buys.map(b => ({ game: { hero: 8, won: true }, buys: [b] })))[0].items[0];

test("builds box: verdict goes by the score shown", () => {
  assert.equal(build([buy(-1), buy(0), buy(0)]).verdict, "ok");        // prints 0.0
  assert.equal(build([buy(-1), buy(-1), buy(0)]).verdict, "weak");     // prints -0.1
  assert.equal(build([buy(9), buy(10), buy(10)]).verdict, "good");     // prints +1.0
});

test("builds box: the swap count is the named item's games, the verdict counts every swap", () => {
  const swaps = ["x", "y", "z"].map(key => buy(5, { key, score: 20 }));
  const item = build([...swaps, buy(5), buy(5), buy(5)]);
  assert.equal(item.swap.times, 1);
  assert.equal(item.verdict, "weak");   // swaps in half the games
});

test("game card: pace is the gap between the two minutes shown", () => {
  const node = () => ({ append() {} });
  let text = "";
  const el = (tag, cls, ...kids) => { if (typeof kids[0] === "string" && kids[0].startsWith("Bought")) text = kids[0]; return node(); };
  const buyRow = vm.runInNewContext(`(${cut("report.js", "buyRow")})`, {
    el, paceText, itemImg: node, item: () => ({ name: "Blink" }), hero: () => ({ name: "Juggernaut" }),
    add: node, tag: node, dwText: node, draft: { signedTenths: String },
  });
  buyRow({ game: { hero: 8 } }, { ...buy(5), adj: [], base: 0 });
  assert.match(text, /^Bought at 18 min, 3 min later than usual on Juggernaut \(15 min\)/);
});

test("game grade: the letter goes by the average shown", () => {
  const grade = scores => gradeCard({ items: {}, hero: {}, heroes: [] }, { curves: { hero_item: {} } },
    { game: { hero: 8, enemies: [] }, buys: [], compared: scores.map(score => ({ key: "x", score, minute: 10, typical: 10 })) }).grade;
  assert.equal(grade([7, 7, 8, 8, 8]), "B");   // 7.6 tenths prints +0.8
  assert.equal(grade([7, 7, 7, 8, 8]), "C");   // 7.4 prints +0.7
  assert.equal(grade([-9, -8, -8, -8, -8]), "D");   // -8.2 prints -0.8
});
