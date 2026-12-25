// "Behind or ahead?" (site/static/behind.js): one finding per game from the lead at each buy.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { findings, stateOf } = require("../site/static/behind.js");

const item = name => [name, "", 2000];
const D = {
  items: { bought: item("Bought"), other: item("Other") },
  hero: { 8: { bought: [10, 500, 0, 0, 0, 20], other: [10, 500, 0, 0, 0, 20] } },
  vs: {}, item_all: { bought: [0, 9999], other: [0, 9999] },
};
const R = { ids: { 1: "bought", 2: "other" }, parts: {}, roles: { bought: "core", other: "core" },
            min_hero_buys: 100, min_item_buys: 100, small_hero_buys: 300 };
const cells = (behind, n = 500) => ({ behind: [n, behind], even: [500, 1], ahead: [500, 1] });
const ing = (n) => ({ 8: { all: { bought: [1, cells(0)], other: [1, cells(3, n)] } } });
const game = (lead, extra) => ({ id: 1, hero: 8, position: 1, enemies: [], buys: [[1, 1200]], leads: [lead], ...extra });

test("state limits are the data's", () => {
  assert.deepEqual([-3001, -3000, 3000, 3001].map(stateOf), ["behind", "even", "even", "ahead"]);
});

test("behind: the item our data favours in that state, with its buys", () => {
  const [f] = findings(D, R, ing(), [game(-5000)]);
  assert.deepEqual([f.state, f.bought, f.favours, f.buys, f.minute], ["behind", "bought", "other", 500, 20]);
});

test("nothing clear means no finding", () => {
  assert.deepEqual(findings(D, R, ing(), [game(0)]), [], "same numbers when even");
  assert.deepEqual(findings(D, R, ing(99), [game(-5000)]), [], "under 100 buys in the state");
  assert.deepEqual(findings(D, R, {}, [game(-5000)]), [], "no ingame file");
  assert.deepEqual(findings(D, R, ing(), [game(-5000, { leads: undefined })]), [], "old cached game");
  assert.deepEqual(findings(D, R, ing(), [game(-5000, { leads: [] })]), [], "short leads");
  assert.deepEqual(findings(D, R, ing(), [game(-5000, { buys: [[1, 1200], [2, 1300]], leads: [-5000, -5000] })]), [],
    "both already bought");
});

test("only what the lead changes: not when even, not the item even favours too", () => {
  const same = { 8: { all: { bought: [1, cells(0)], other: [1, { behind: [500, 3], even: [500, 3], ahead: [500, 3] }] } } };
  for (const lead of [-5000, 0, 5000]) assert.deepEqual(findings(D, R, same, [game(lead)]), [], String(lead));
  const evenThin = { 8: { all: { bought: [1, { behind: [500, 0], even: [99, 1] }], other: [1, cells(3)] } } };
  assert.deepEqual(findings(D, R, evenThin, [game(-5000)]), [], "can't compare with even");
});

test("at most one finding per game", () => {
  assert.equal(findings(D, R, ing(), [game(-5000), game(-5000, { id: 2 })]).length, 2);
});
