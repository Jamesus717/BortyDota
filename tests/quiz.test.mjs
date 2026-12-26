// node --test tests/quiz.test.mjs : round pick, best score and copied text of the item quiz (site/static/quiz.js).
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const z = createRequire(import.meta.url)("../site/static/quiz.js");

test("a round is 10 different questions, never today's", () => {
  for (let k = 0; k < 200; k++) {
    const round = z.pickRound(30, 7, new Set());
    assert.equal(new Set(round).size, 10);
    assert.ok(!round.includes(7) && round.every((i) => i >= 0 && i < 30));
  }
});

test("play again gives other questions until the list runs out", () => {
  const used = new Set();
  const first = z.pickRound(26, 0, used), second = z.pickRound(26, 0, used), third = z.pickRound(26, 0, used);
  assert.equal(new Set([...first, ...second]).size, 20);
  // 25 askable: the third round takes the 5 left, then starts the list again, still without a double
  assert.equal(new Set([...first, ...second, ...third]).size, 25);
  assert.equal(new Set(third).size, 10);
  assert.ok(!third.includes(0));
});

test("a short list gives a shorter round", () => {
  assert.equal(z.pickRound(5, 2, new Set()).length, 4);
});

test("best score stays; junk and blocked storage still work", () => {
  const box = {};
  const store = () => ({ getItem: (k) => box[k] ?? null, setItem: (k, v) => { box[k] = v; } });
  assert.deepEqual(z.saveBest(store, 6), { best: 6, saved: true });
  assert.deepEqual(z.saveBest(store, 4), { best: 6, saved: true });
  assert.deepEqual(z.saveBest(store, 9), { best: 9, saved: true });
  for (const bad of ["{", "null", '"12"', "99", "-3", "[]"]) {
    box[z.QUIZ_KEY] = bad;
    assert.deepEqual(z.saveBest(store, 3), { best: 3, saved: true }, bad);
  }
  assert.deepEqual(z.saveBest(() => { throw new Error("SecurityError"); }, 5), { best: 5, saved: false });
});

test("the copied text has the score and link only", () => {
  assert.equal(z.quizText(7, 10, "https://x.test/quiz/"), "BortyDota Dota 2 item quiz: 7 of 10.\nhttps://x.test/quiz/");
});
