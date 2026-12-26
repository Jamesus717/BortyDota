// node --test tests/daily.test.mjs : day pick, streak and broken storage of the daily question (site/static/daily.js).
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const d = createRequire(import.meta.url)("../site/static/daily.js");
const DAY = d.DAILY_EPOCH + 10;
const store = (value) => {
  const box = { [d.DAILY_KEY]: value };
  const s = { getItem: (k) => box[k] ?? null, setItem: (k, v) => { box[k] = v; } };
  return () => s;
};
const blocked = () => { throw new Error("SecurityError"); };

test("the day is the UTC date and the list wraps", () => {
  assert.equal(d.utcDay(Date.UTC(2026, 11, 26, 0, 0)), d.utcDay(Date.UTC(2026, 11, 26, 23, 59)));
  assert.equal(d.utcDay(Date.UTC(2026, 11, 27)), d.DAILY_EPOCH + 1);
  assert.equal(d.dayIndex(d.DAILY_EPOCH, 100), 0);
  assert.equal(d.dayIndex(d.DAILY_EPOCH + 101, 100), 1);
  assert.equal(d.dayIndex(d.DAILY_EPOCH - 1, 100), 99);
  assert.equal(d.hoursLeft(Date.UTC(2026, 11, 26, 18, 30)), 6);
});

test("streak grows on days in a row, and best stays", () => {
  const s = store();
  assert.equal(d.answerDaily(s, DAY, true).streak, 1);
  assert.equal(d.answerDaily(s, DAY + 1, true).streak, 2);
  const wrong = d.answerDaily(s, DAY + 2, false);
  assert.deepEqual([wrong.streak, wrong.best], [0, 2]);
});

test("a missed day ends the streak; a second answer the same day changes nothing", () => {
  const s = store();
  d.answerDaily(s, DAY, true);
  assert.equal(d.answerDaily(s, DAY, false).ok, true);
  assert.equal(d.readDaily(s, DAY + 2).streak, 0);
  assert.equal(d.answerDaily(s, DAY + 2, true).streak, 1);
});

test("broken stored values and blocked storage read as empty", () => {
  for (const bad of ["{", "null", "5", '"x"', "[]", '{"day":"1"}', JSON.stringify({ day: DAY + 9, ok: true, streak: 3, best: 3 }),
    JSON.stringify({ day: DAY, ok: true, streak: -1, best: 3 })]) {
    assert.equal(d.readDaily(store(bad), DAY).day, null, bad);
    assert.equal(d.answerDaily(store(bad), DAY, true).streak, 1, bad);
  }
  const got = d.answerDaily(blocked, DAY, true);
  assert.deepEqual([got.streak, got.saved], [1, false]);
});

test("the copied text has the link and no item names", () => {
  const text = d.resultText(d.DAILY_EPOCH, { ok: true, streak: 3 }, "https://x.test/daily/");
  assert.equal(text, "BortyDota daily item question, 2026-12-26: I got it right. Streak 3.\nhttps://x.test/daily/");
});
