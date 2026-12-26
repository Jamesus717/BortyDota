// The /me/ report's file time limits against a slow /api/games. Run: node --test tests/report_wait.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../site/static/report.js", import.meta.url), "utf8");
const wait = ms => new Promise(done => setTimeout(done, ms));

/* The page script on a stand-in DOM, with time 100 times faster. As in a browser, a signal that fires also
   kills a body not read yet. */
async function status(answer) {
  const node = () => ({ textContent: "", children: [], lastChild: null, classList: { add() {}, remove() {} },
    querySelector() { return (this.kid ||= node()); }, hasAttribute: () => false,
    setAttribute() {}, append() {}, before() {}, after() {}, remove() {}, replaceChildren() {} });
  const root = node(), window = { addEventListener() {} };
  vm.runInNewContext(source, {
    window, scoreDraft() {}, signedTenths: String, myHeroes() {}, enemyParts() {}, groupRows() {}, topItems() {},
    document: { querySelector: s => (s === "[data-report]" ? root : null), createElement: node, getElementById: () => null },
    location: { hash: "" }, localStorage: { getItem: () => null },
    AbortSignal: { timeout: ms => AbortSignal.timeout(ms / 100) },
    fetch: async (url, { signal }) => {
      const [code, body, after = 0] = answer(url);
      await wait(after);
      signal.throwIfAborted();
      return { ok: code < 400, status: code, json: async () => { signal.throwIfAborted(); return body; } };
    },
  });
  await window.dotawpaReport({ plan: "free" });
  return root.querySelector("[data-report-status]").textContent;
}

const file = [200, { heroes: [], items: {} }];

test("/api/games answering after 12 s still draws the report", async () => {
  const text = await status(url => (url === "/api/games" ? [200, { plan: "free", games: [], total: 0 }, 120] : file));
  assert.match(text, /^No analysed ranked All Pick games/);
});

test("a data file that fails does not hide the signed-out message", async () => {
  const text = await status(url => (url === "/api/games" ? [401, { error: "signin" }] : [404, null]));
  assert.match(text, /^You've been signed out/);
  const broken = await status(url => (url === "/api/games" ? [200, { plan: "free", games: [], total: 0 }] : [404, null]));
  assert.equal(broken, "Your games report didn't load. Try again.");
});
