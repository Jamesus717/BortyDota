// The week's item-time challenge (site/static/usual.js weekChallenges).
import { test } from "node:test";
import assert from "node:assert/strict";
import "../site/static/usual.js";

const DAY = 86400, MONDAY = Date.UTC(2026, 11, 21) / 1000, AT = MONDAY + 3 * DAY;
const USUAL = { "8:1:bfury": [15.2, 900], "8:1:manta": [22, 800], "14:5:blink": [18, 700] };
const game = (age, minute, hero = 8, position = 1, key = "bfury") =>
  ({ hero, position, start: AT - age * DAY, buys: minute == null ? [] : [{ key, minute }] });
const run = (games, at = AT, n = 1) => weekChallenges(USUAL, games, at, n);
const older = [game(5, 17), game(6, 14), game(7, 16)];

test("picks the item from games before Monday and counts this week's", () => {
  assert.deepEqual(run([...older, game(2, 15), game(1, null), game(0.5, 14), game(0.2, 15.4)]),
    [{ hero: 8, pos: 1, key: "bfury", minute: 15, made: 3, of: 4, run: 2 }]);
});

test("same challenge all week, a new pick the week after", () => {
  const manta = [0.5, 0.4, 0.3, 0.2, 0.1].map(a => game(a, 30, 8, 1, "manta"));
  assert.equal(run([...older, ...manta])[0].key, "bfury");
  assert.equal(run([...older, ...manta], AT + 7 * DAY)[0].key, "manta");
});

test("too few buys, or an item with no usual minute: nothing", () => {
  assert.deepEqual(run([]), []);
  assert.deepEqual(run(older.slice(1)), []);
  assert.deepEqual(run([5, 6, 7].map(a => game(a, 10, 8, 1, "rapier"))), []);
});

test("no history before Monday: the first three buys pick, later games don't change it", () => {
  const first = [game(2, 16), game(1.9, 16), game(1.8, 16)];
  const later = [1, 0.9, 0.8, 0.7].map(a => game(a, 30, 8, 1, "manta"));
  assert.equal(run([...first, ...later])[0].key, "bfury");
});

test("one per hero, most played first, up to n", () => {
  const blink = [5, 6, 7, 8].map(a => game(a, 20, 14, 5, "blink"));
  assert.deepEqual(run([...older, ...blink], AT, 3).map(c => c.hero), [14, 8]);
  assert.equal(run([...older, ...blink]).length, 1);
});
