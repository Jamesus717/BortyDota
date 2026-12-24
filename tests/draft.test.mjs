// Run: node --test tests/draft.test.mjs   (no install needed, Node 18+)
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { scoreDraft, splitRows, signedTenths, parsePicks, defaultRole, refocusAfterRemove, copyLink } = createRequire(import.meta.url)("../site/static/draft.js");

// draft.json row: [base, buys, raw dW, win rate, W at buy, minute]
const D = {
  items: { bkb: ["Black King Bar", "bkb.png"], blink: ["Blink Dagger", "blink.png"], thin: ["Thin Item", "t.png"], gone: ["Gone", "g.png"] },
  hero: {
    1: {
      bkb: [10, 400, 0, 0, 0, 20],
      blink: [20, 150, 0, 0, 0, 12],
      thin: [50, 29, 0, 0, 0, 5],      // under 30 buys: hidden
      unknown: [40, 500, 0, 0, 0, 5],  // not in D.items: hidden
      gone: [5, 60, 0, 0, 0, 30],      // under 100 buys: early sign
    },
  },
  vs: { bkb: { 7: [15, 200], 8: [-4, 40] }, blink: { 7: [-5, 90] } },
};

test("score is base plus each enemy adjustment, best first", () => {
  const rows = scoreDraft(D, 1, [7, 8]);
  assert.deepEqual(rows.map(r => [r.key, r.score]), [["bkb", 21], ["blink", 15], ["gone", 5]]);
});

test("enemies with no adjustment count as zero", () => {
  const bkb = scoreDraft(D, 1, [9]).find(r => r.key === "bkb");
  assert.equal(bkb.score, 10);
  assert.deepEqual(bkb.adj, [{ id: 9, v: 0, n: 0 }]);
});

test("unknown hero gives no rows", () => {
  assert.deepEqual(scoreDraft(D, 99, [7]), []);
});

test("rows under 30 buys or without an item name are hidden", () => {
  const keys = scoreDraft(D, 1, []).map(r => r.key);
  assert.ok(!keys.includes("thin") && !keys.includes("unknown"));
});

test("splitRows separates solid from early signs", () => {
  const { main, early } = splitRows(scoreDraft(D, 1, []));
  assert.deepEqual(main.map(r => r.key), ["blink", "bkb"]);
  assert.deepEqual(early.map(r => r.key), ["gone"]);
});

test("signedTenths shows one decimal and a true minus", () => {
  assert.equal(signedTenths(15), "+1.5%");
  assert.equal(signedTenths(-4), "−0.4%");
  assert.equal(signedTenths(0), "0.0%");
});

test("parsePicks drops unknown, duplicate and own-hero enemies and caps at 5", () => {
  const bySlug = new Map(["a", "b", "c", "d", "e", "f", "g"].map(s => [s, { slug: s }]));
  const p = parsePicks(new URLSearchParams("hero=a&vs=a,b,b,nope,c,d,e,f,g"), bySlug);
  assert.equal(p.mine.slug, "a");
  assert.deepEqual(p.enemies.map(h => h.slug), ["b", "c", "d", "e", "f"]);
  assert.deepEqual(parsePicks(new URLSearchParams(""), bySlug), { mine: null, enemies: [], pos: null });
});

// Role picker: D.roles[hero][pos] = {g: games, i: {item: [dW tenths, buys]}}
const R = { ...D, roles: { 1: { 1: { g: 900, i: { bkb: [70, 540], blink: [-10, 31], gone: [90, 20] } }, 5: { g: 40, i: {} } } } };

test("a role number is shrunk toward the all-role base by its buys", () => {
  const bkb = scoreDraft(R, 1, [], "1").find(r => r.key === "bkb");
  assert.equal(bkb.base, Math.round((540 * 70 + 60 * 10) / 600));   // 63
  assert.equal(bkb.n, 540);
  assert.equal(bkb.fallback, false);
});

test("an item thin in the role keeps the all-role base and is marked fallback", () => {
  const rows = scoreDraft(R, 1, [], "1");
  const gone = rows.find(r => r.key === "gone");   // 20 role buys, under 30
  assert.deepEqual([gone.base, gone.n, gone.fallback], [5, 60, true]);
  assert.equal(rows[0].key, "bkb");
});

test("changing role changes the ranking", () => {
  assert.notDeepEqual(scoreDraft(R, 1, [], "1").map(r => r.key), scoreDraft(R, 1, [], "5").map(r => r.key));
  assert.deepEqual(scoreDraft(R, 1, [], "5").map(r => r.key), ["blink", "bkb", "gone"]);   // no role rows: all-role order
});

test("no pos or no role data is the old all-role result", () => {
  assert.deepEqual(scoreDraft(R, 1, [7]), scoreDraft(D, 1, [7]));
  assert.ok(scoreDraft(D, 1, [], "1").every(r => !r.fallback));
});

test("parsePicks reads pos 1-5 only; defaultRole is the most played", () => {
  const bySlug = new Map([["axe", { id: 1 }]]);
  assert.equal(parsePicks(new URLSearchParams("hero=axe&pos=3"), bySlug).pos, "3");
  assert.equal(parsePicks(new URLSearchParams("hero=axe&pos=9"), bySlug).pos, null);
  assert.equal(parsePicks(new URLSearchParams("hero=axe"), bySlug).pos, null);
  assert.equal(defaultRole(R, 1), "1");
  assert.equal(defaultRole(R, 2), null);
});

test("removing a chip refocuses the search box for keyboard and mouse, not for a tap", () => {
  assert.equal(refocusAfterRemove(0, false), true);    // keyboard
  assert.equal(refocusAfterRemove(1, true), true);     // mouse
  assert.equal(refocusAfterRemove(1, false), false);   // tap
});

test("copyLink copies the link, or shows it selected when the clipboard is blocked or missing", async () => {
  const run = async clipboard => {
    const field = { hidden: true, value: "", focus() {}, select() { this.selected = true; } }, said = [];
    await copyLink("https://x.test/draft/?hero=axe", clipboard, field, t => said.push(t));
    return { field, said };
  };
  let copied;
  const ok = await run({ writeText: async t => { copied = t; } });
  assert.equal(copied, "https://x.test/draft/?hero=axe");
  assert.deepEqual([ok.said, ok.field.hidden], [["Link copied"], true]);
  for (const blocked of [{ writeText: async () => { throw new Error("denied"); } }, undefined]) {
    const { field, said } = await run(blocked);
    assert.deepEqual([said, field.hidden, field.value, field.selected], [["Copy the link below"], false, "https://x.test/draft/?hero=axe", true]);
  }
});
