// The words on the "Share your week" picture (site/static/weekshare.js). Run with: node --test tests/weekshare.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { weekModel } = createRequire(import.meta.url)("../site/static/weekshare.js");

const D = { heroes: [[8, "Juggernaut"], [90, "Keeper of the Light"]],
            items: { bfury: ["Battle Fury"], manta: ["Manta Style"], sheep: ["Scythe of Vyse"] } };
const result = (start, hero, ...buys) => ({ game: { id: 7000 + start, hero, start },
                                            compared: buys.map(([key, minute, typical]) => ({ key, minute, typical })) });
const facts = extra => ({ label: "Last 7 days", games: 5, won: 3, results: [], week: undefined, habit: null, ...extra });
const habit = { name: "Manta Style", late: 3, of: 5, looked: 8 };

test("free: record, the one card's best on-time buy, the week's habit count", () => {
  const m = weekModel(D, facts({ results: [result(9, 8, ["bfury", 14.2, 17], ["manta", 24, 22])], week: { late: 2, of: 4 }, habit }));
  assert.deepEqual([m.record, m.count, m.label], ["3–2", "5 games", "Last 7 days"]);
  assert.deepEqual(m.blocks.map(b => [b.head, b.item, b.text, b.sub]), [
    ["Best on-time item", "Battle Fury", "14 min, usual 17 min", "Juggernaut"],
    ["One thing to work on", "Manta Style", "Late in 2 of 4 games", "Last 7 days"]]);
});

test("founder: only this week's games count, and the most minutes ahead wins", () => {
  const results = [result(1, 8, ["bfury", 5, 20]), result(3, 90, ["sheep", 18, 24]), result(2, 8, ["bfury", 16, 17])];
  const m = weekModel(D, facts({ games: 2, won: 2, results }));
  assert.equal(m.record, "2–0");
  assert.deepEqual([m.blocks[0].item, m.blocks[0].sub], ["Scythe of Vyse", "Keeper of the Light"]);
});

test("the habit item is never also called on time, and an older habit says which games it is from", () => {
  const m = weekModel(D, facts({ results: [result(1, 8, ["manta", 20, 22])], week: { late: 0, of: 3 }, habit }));
  assert.deepEqual(m.blocks.map(b => [b.kind, b.text, b.sub]), [["work", "Late in 3 of 5 games", "In your latest 8 games"]]);
});

test("thin week: one game, no wins, nothing on time and no habit leaves no blocks", () => {
  const m = weekModel(D, facts({ games: 1, won: 0, results: [result(1, 8, ["bfury", 25, 17])] }));
  assert.deepEqual([m.record, m.count, m.blocks], ["0–1", "1 game", []]);
});

test("no name, id or match number reaches the picture", () => {
  const m = weekModel(D, facts({ results: [result(1234567, 8, ["bfury", 14, 17])] }));
  assert.ok(!JSON.stringify(m).includes(String(7000 + 1234567)));
});

test("free: a teaser older than this week's games gives the picture no item", () => {
  // The one full game started at 1; the week's only game (start 100) is locked.
  const m = weekModel(D, facts({ games: 1, won: 0, results: [result(1, 8, ["bfury", 14, 17])], starts: [100, 1] }));
  assert.deepEqual(m.blocks, []);
});

test("one compared buy this week is said as 1 game", () => {
  const m = weekModel(D, facts({ results: [], starts: [1], games: 1, week: { late: 1, of: 1 }, habit }));
  assert.equal(m.blocks[0].text, "Late in 1 of 1 game");
});
