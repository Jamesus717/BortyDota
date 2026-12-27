// "Hero to add to your pool" (site/static/newhero.js). Run with: node --test tests/newhero.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { freePick, mainRole, founderPicks, FLOOR } = createRequire(import.meta.url)("../site/static/newhero.js");

// role_strength rows: [games, win %, low, high, home]. Hero 2 has the highest raw win % but a wide range.
const R = { role_strength: { "1:5": [5000, 52, 51, 53, 1], "2:5": [400, 55, 50, 60, 0], "3:5": [900, 50, 47, 53, 0],
  "4:5": [FLOOR - 1, 70, 65, 75, 0], "5:1": [9000, 60, 59, 61, 1], "6:5": [800, 49, 46, 52, 0] } };
const C = { heroes: { 1: ["A", "a", 9, 50], 2: ["B", "b", 9, 50], 3: ["C", "c", 9, 50], 6: ["F", "f", 9, 50] },
  h2h: { "3|9": [500, 58, 54, 62], "1|9": [500, 47, 43, 51] } };
const games = (n, hero, position) => Array.from({ length: n }, (_, i) => ({ hero, position, start: i }));

test("free: ranks by the low end of the range, skips listed heroes and thin roles", () => {
  assert.equal(freePick(R, 5, new Set()).pick.id, "1");
  assert.equal(freePick(R, "5", new Set(["1"])).pick.id, "2");
  assert.deepEqual(freePick(R, 5, new Set(["1", "2", "3", "6"])), { total: 4, pick: null });   // all listed
  assert.deepEqual(freePick(R, 3, new Set()), { total: 0, pick: null });                        // 0 games
  assert.deepEqual(freePick({}, 5, new Set()), { total: 0, pick: null });
});

test("most played role: count, then the more recent one", () => {
  assert.equal(mainRole([...games(2, 7, 1), ...games(3, 8, 5)]).pos, 5);
  assert.equal(mainRole([{ hero: 7, position: 1, start: 9 }, { hero: 8, position: 5, start: 1 }]).pos, 1);
  assert.equal(mainRole([{ hero: 7, start: 1 }]), null);
});

test("founder: three unplayed, unlisted heroes, moved by the enemies met", () => {
  const met = [{ id: 9, n: 4 }];
  const out = founderPicks(R, C, games(4, 7, 5), met, new Set());
  assert.equal(out.role.pos, 5);
  assert.deepEqual(out.picks.map(p => p.id), ["3", "2", "1"]);   // 47 + 8, 50 + 0, 51 - 3
  assert.deepEqual(out.picks[0].vs, [{ id: 9, met: 4, games: 500, wr: 58, edge: 8 }]);
  assert.equal(out.picks[1].vs[0].wr, null);
  assert.deepEqual(founderPicks(R, C, games(4, 1, 5), met, new Set(["3"])).picks.map(p => p.id), ["2", "6"]);
  assert.deepEqual(founderPicks(R, null, games(4, 7, 5), met, new Set()).picks.map(p => p.id), ["1", "2", "3"]);
});

test("founder note: says lost to most, not met most, and no losses claims none", () => {
  const { enemyWords } = createRequire(import.meta.url)("../site/static/newhero.js");
  assert.equal(enemyWords([{ n: 3, won: 0 }, { n: 9, won: 8 }]), "the enemies you've lost to most");
  assert.equal(enemyWords([{ n: 4, won: 4 }]), "the enemies you keep meeting");
});

test("founder: too few games in any role, or none left", () => {
  assert.deepEqual(founderPicks(R, C, games(2, 7, 5), [], new Set()), { role: null, picks: [] });
  assert.deepEqual(founderPicks(R, C, [], [], new Set()), { role: null, picks: [] });
  assert.deepEqual(founderPicks(R, C, games(3, 7, 5), [], new Set(["1", "2", "3", "6"])).picks, []);
});
