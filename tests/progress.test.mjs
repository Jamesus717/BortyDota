// "Am I improving?" (site/static/progress.js). Run with: node --test tests/progress.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { progressWeeks, topHeroes, headline } = require("../site/static/progress.js");
const { gradeCard, season } = require("../site/static/reportcard.js");
const { timelineMarks } = require("../site/static/report.js");

const DAY = 86400, AT = 1_800_000_000;
const D = { items: {}, heroes: [], hero: {} }, R = { pos_minutes: {}, curves: { hero_item: {} } };
const SCORE = { A: 20, B: 10, C: 4, D: -4, F: -20 };

/* A game whose real gradeCard gives `letter`; null: one compared buy, so no grade. Buys are `late` minutes after usual. */
function game(daysAgo, letter, { hero = 8, won = true, late = 0 } = {}) {
  const buy = { key: "bfury", minute: 16 + late, typical: 16, compared: true, score: letter ? SCORE[letter] : 20 };
  const buys = letter ? [buy, { ...buy, key: "manta" }] : [buy];
  const r = { game: { hero, won, start: AT - daysAgo * DAY, duration: 2400, enemies: [] }, buys, compared: buys };
  return { start: r.game.start, hero, r, card: gradeCard(D, R, r), marks: timelineMarks(r.game, r.buys) };
}
const three = (daysAgo, letter, opts) => [0, 1, 2].map(i => game(daysAgo + i / 10, letter, opts));
const weeks = (games, hero = null) => progressWeeks(games, AT, hero, season);

test("the week's average is the season card's, over gradeCard grades; ungraded games only count as games", () => {
  const games = [game(1, "A"), game(2, "C", { won: false }), game(3, "C"), game(4, null)];
  const [w] = weeks(games);
  assert.deepEqual(games.map(g => g.card.grade), ["A", "C", "C", null]);
  assert.equal(w.grade, season(games.map(g => g.r), games.map(g => g.card)).grade);
  assert.deepEqual([w.games, w.wins, w.graded, w.grade, w.points], [4, 3, 3, "B", 8 / 3]);
});

test("late share: 3 or more whole minutes after the usual one", () => {
  const [w] = weeks([game(1, "A", { late: 3 }), game(2, "A", { late: 2 })]);
  assert.deepEqual([w.late, w.paced], [2, 4]);
});

test("week edges: a game exactly 7 days old is in the week before; empty weeks are left out", () => {
  assert.deepEqual(weeks([game(6.99, "A"), game(7, "A"), game(22, "A")]).map(w => [w.i, w.games]), [[0, 1], [1, 1], [3, 1]]);
});

test("under 3 graded games: counts, no average, no arrow; the arrow skips to the last week with enough", () => {
  const list = weeks([...three(1, "A"), game(8, "F"), game(9, "F"), game(10, null), ...three(15, "C")]);
  assert.deepEqual([list[1].games, list[1].graded, list[1].grade, list[1].change], [3, 2, null, null]);
  assert.equal(list[0].than, list[2]);
  assert.equal(list[0].change, "better");
  assert.equal(list[2].change, null);
  assert.equal(headline(list), "Your item grades went up this week, compared with " +
    `the week of ${new Date((AT - 21 * DAY) * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })} to ` +
    `${new Date((AT - 14 * DAY) * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}.`);
});

test("threshold: under half a grade is the same, half a grade or more is a change", () => {
  const week = (from, letters) => letters.split("").map((l, i) => game(from + i / 10, l));
  const move = (now, then) => weeks([...week(1, now), ...week(8, then)])[0].change;
  assert.equal(move("BCC", "CCC"), "same");     // a third of a grade
  assert.equal(move("BBCC", "CCCC"), "better"); // exactly half
  assert.equal(move("CCCC", "BBCC"), "worse");
  assert.match(headline(weeks([...week(1, "BCC"), ...week(8, "CCC")])), /^Your item grades held steady this week, compared with last week\.$/);
  assert.match(headline(weeks([...week(1, "DDD"), ...week(8, "BBB")])), /^Your item grades went down this week, compared with last week\.$/);
});

test("headline for an older week says which weeks", () => {
  const week = (from, letters) => letters.split("").map((l, i) => game(from + i / 10, l));
  assert.match(headline(weeks([...week(8, "AAA"), ...week(15, "CCC")])), /^Your item grades went up last week, compared with the week of /);
  assert.match(headline(weeks([...week(15, "AAA"), ...week(22, "CCC")])), /^Your item grades went up in the week of .+, compared with the week of /);
});

test("hero filter: the top 3, and one hero's games only", () => {
  const games = [...three(1, "A", { hero: 1 }), game(2, "F", { hero: 2 }), game(3, "F", { hero: 3 }),
    game(4, "F", { hero: 3 }), game(5, "F", { hero: 4 }), game(6, "F", { hero: 4 })];
  assert.deepEqual(topHeroes(games), [1, 3, 4]);
  assert.deepEqual(weeks(games, 1).map(w => [w.games, w.grade]), [[3, "A"]]);
});

test("no history: no rows, and the sentence says so", () => {
  assert.deepEqual(weeks([]), []);
  assert.deepEqual(weeks([game(1, "A")], 99), []);
  assert.match(headline([]), /^Not enough games to compare yet\./);
  assert.match(headline(weeks(three(1, "A"))), /^Not enough games to compare yet\./);
});
