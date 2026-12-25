// Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const require = createRequire(import.meta.url);
const { usualItems, usualMinute, parseQuery, toQuery, toGame } = require("../site/static/grade.js");
const { compareGame } = require("../site/static/report.js");
const { gradeCard, kicker } = require("../site/static/reportcard.js");

const D = {
  heroes: [[8, "Juggernaut", "juggernaut", ""], [14, "Pudge", "pudge", ""]],
  items: { blink: ["Blink", "", 2250], good: ["Good", "", 2300], noid: ["No id", "", 100] },
  item_all: { blink: [18, 9000], good: [20, 9000] },
  hero: { 8: { blink: [5, 800, 0, 0, 0, 15.4], good: [18, 900, 0, 0, 0, 16], noid: [1, 5000, 0, 0, 0, 3] } },
  vs: { good: { 14: [7, 300] }, blink: { 14: [-3, 50] } },
  vsAvg: {},
};
const R = {
  min_item_buys: 500, min_hero_buys: 100, small_hero_buys: 500, parts: {}, roles: { blink: "x", good: "x" },
  ids: { 1: "blink", 5: "good" }, curves: { item: {}, hero_item: {} }, pos_minutes: { "8:1:blink": [12.6, 300] },
};

test("usual items are the hero's most bought that can be graded, with the position's minute", () => {
  assert.deepEqual(usualItems(D, R, 8, ""), ["good", "blink"]);
  assert.deepEqual(usualItems({ ...D, roles: { 8: { 1: { i: { blink: [1, 50] } } } } }, R, 8, "1"), ["blink"]);
  assert.equal(usualMinute(D, R, 8, "1", "blink"), 13);
  assert.equal(usualMinute(D, R, 8, "2", "blink"), 15);
});

test("the form becomes the game report.js reads", () => {
  const s = { hero: 8, pos: "1", vs: [14], items: [{ key: "good", minute: 20 }, { key: "blink", minute: 14 }] };
  assert.deepEqual(toGame(s, R), { id: "typed", hero: 8, enemies: [14], position: 1, buys: [[1, 840], [5, 1200]] });
});

test("the address round trips", () => {
  const s = { hero: 8, pos: "1", vs: [14], items: [{ key: "blink", minute: 14 }, { key: "good", minute: 0 }] };
  const q = toQuery(s, D);
  assert.equal(q, "?hero=juggernaut&pos=1&vs=pudge&items=blink.14,good.0");
  assert.deepEqual(parseQuery(q, D, R), s);
});

test("bad address values are dropped", () => {
  const bad = parseQuery("?hero=<img src=x>&pos=9&vs=nobody,pudge&items=blink.14", D, R);
  assert.deepEqual(bad, { hero: null, pos: "", vs: [14], items: [] });
  const s = parseQuery("?hero=juggernaut&pos=1x&vs=juggernaut,pudge,pudge" +
    "&items=nope.3,noid.4,__proto__.5,constructor.5,blink.999,blink.-1,blink.1.5,good.7,good.9", D, R);
  assert.deepEqual(s, { hero: 8, pos: "", vs: [14], items: [{ key: "good", minute: 7 }] });
});

test("a typed-in game grades the same as that game from /api/games", () => {
  const real = { id: 1, hero: 8, enemies: [14], position: 1, won: true, start: 1766000000, duration: 2400, kda: [1, 2, 3], buys: [[5, 960], [1, 1140]] };
  const typed = toGame(parseQuery("?hero=juggernaut&pos=1&vs=pudge&items=blink.19,good.16", D, R), R);
  const card = g => gradeCard(D, R, compareGame(D, R, g));
  assert.deepEqual(card(typed), card(real));
  assert.equal(card(typed).grade, "B");
  assert.equal(kicker(typed), "Pos 1");
});

test("without enemies the card doesn't speak of them", () => {
  const card = gradeCard(D, R, compareGame(D, R, toGame(parseQuery("?hero=juggernaut&items=blink.19,good.16", D, R), R)));
  assert.ok(card.lines.length);
  assert.ok(card.lines.every(l => !l.text.includes("these heroes")));
});

test("a failed data load shows Try again, gives up the held room, and the button loads the data", async () => {
  let released = false, ok = false, focused = false, calls = 0;
  const lay = { classList: { remove: () => { released = true; } } };
  const attrs = new Set();
  const retry = { hidden: true, dataset: {}, setAttribute: a => attrs.add(a), removeAttribute: a => attrs.delete(a) };
  const els = { "#g-status": {}, "#g-result": { style: {} }, "#g-empty": { textContent: "Your grade shows here" }, "#g-retry": retry };
  // past the load the page wants a whole DOM: stop at the first thing it builds, after the error state is cleared
  const grade = { set hidden(v) { if (!v) throw new Error("loaded"); } };
  const document = { getElementById: () => ({}), querySelector: q => (q === "#grade" ? grade : els[q] ?? lay) };
  const location = { search: "?hero=juggernaut&items=blink.14" };
  let loaded;
  const window = {};
  runInNewContext(readFileSync(new URL("../site/static/grade.js", import.meta.url), "utf8"),
    { document, window, location, FRESH: {}, fetch: async () => { calls++; return { ok, json: async () => ({}) }; } });
  const settle = () => new Promise(done => setImmediate(done));
  await settle();
  assert.equal(els["#g-empty"].textContent, "The item data didn't load.");
  assert.equal(els["#g-result"].style.visibility, "visible");
  assert.equal(retry.hidden, false);
  assert.equal(released, true);
  const again = retry.onclick();
  retry.onclick();   // a second press while it loads does nothing
  assert.equal(els["#g-empty"].textContent, "Trying again…");
  await again;
  assert.equal(calls, 6);
  assert.equal(retry.hidden, false);
  assert.ok(!attrs.has("aria-disabled"));
  assert.equal(els["#g-empty"].textContent, "The item data didn't load.");
  ok = true;
  await assert.rejects(retry.onclick(), /loaded/);
  assert.equal(retry.hidden, true);
  assert.equal(els["#g-empty"].textContent, "Your grade shows here");
  assert.equal(location.search, "?hero=juggernaut&items=blink.14");
});
