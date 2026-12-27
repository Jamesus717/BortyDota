// Run: node --test tests/me_odd.test.mjs   /me/ for accounts without readable games, on a stand-in DOM.
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const url = new URL("../site/static/report.js", import.meta.url);
const source = readFileSync(url, "utf8");

async function page(api) {
  const doc = { body: null, activeElement: null, getElementById: () => null };
  const make = tag => {
    const n = {
      tag, className: "", attrs: {}, kids: [], parent: null, listeners: {}, hidden: false, dataset: {},
      style: { setProperty() {} },
      classList: { add() {}, remove() {}, toggle() {} },
      get children() { return this.kids.filter(k => typeof k !== "string"); },
      get firstElementChild() { return this.children[0] || null; },
      get lastChild() { return this.kids.at(-1) || null; },
      get textContent() { return this.kids.map(k => (typeof k === "string" ? k : k.textContent)).join(""); },
      set textContent(v) { this.kids = [String(v)]; },
      get nextElementSibling() { const c = this.parent?.children || []; return c[c.indexOf(this) + 1] || null; },
      put(at, items) {
        items.forEach(k => { if (typeof k !== "string") { k.remove(); k.parent = this; } });
        this.kids.splice(at, 0, ...items);
      },
      append(...k) { this.put(this.kids.length, k); },
      after(...k) { this.parent?.put(this.parent.kids.indexOf(this) + 1, k); },
      before(...k) { this.parent?.put(this.parent.kids.indexOf(this), k); },
      remove() {
        if (this.parent) this.parent.kids = this.parent.kids.filter(k => k !== this);
        this.parent = null;
        if (doc.activeElement === this) doc.activeElement = doc.body;
      },
      replaceChildren(...k) { this.kids = []; this.append(...k); },
      cloneNode() { return make(tag); },
      matches(s) { return s === tag || (s[0] === "." ? this.className.split(" ").includes(s.slice(1)) : s[0] === "[" && s.slice(1, -1) in this.attrs); },
      querySelectorAll(s) { return this.children.flatMap(c => [...(c.matches(s) ? [c] : []), ...c.querySelectorAll(s)]); },
      querySelector(s) { return this.querySelectorAll(s)[0] || null; },
      setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; }, hasAttribute(k) { return k in this.attrs; },
      addEventListener(t, f) { this.listeners[t] = f; },
      focus() { doc.activeElement = this; },
    };
    return n;
  };
  doc.body = doc.activeElement = make("body");
  const root = make("div"), slot = name => { const n = make("div"); n.setAttribute(name, ""); root.append(n); return n; };
  const head = make("h2");
  root.append(head);
  const status = slot("data-report-status");
  slot("data-report-summary");
  slot("data-report-games");
  slot("data-report-note");
  slot("data-report-locked");
  slot("data-report-locked-title");
  doc.createElement = make;
  doc.querySelector = s => (s === "[data-report]" ? root : null);
  const window = { addEventListener() {} };
  vm.runInNewContext(source, {
    window, document: doc, require: createRequire(url), location: { hash: "" }, localStorage: { getItem: () => null }, AbortSignal, console,
    fetch: async u => {
      const [ok, body] = u === "/api/games" ? api() : [true, u === "/data/draft.json"
        ? { heroes: [[8, "Juggernaut", "", ""]], items: {}, item_all: {}, hero: { 8: {} }, vs: {}, vsAvg: {} }
        : { ids: {}, roles: {}, parts: {}, curves: { item: {}, hero_item: {} }, pos_minutes: {} }];
      return { ok, status: ok ? 200 : 500, json: async () => body };
    },
  });
  const run = () => window.dotawpaReport({ plan: "free" });
  await run();
  const find = (label, n = root) => n.children.find(c => c.textContent === label) || n.children.map(c => find(label, c)).find(Boolean);
  return { doc, root, head, status, run, find };
}

const failing = () => [false, { error: "x" }];
const retryClick = async (p, button) => { button.listeners.click(); for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); };

test("Try again that fails again keeps keyboard focus on the new button", async () => {
  const p = await page(failing);
  const old = p.find("Try again");
  old.focus();
  await retryClick(p, old);
  const fresh = p.find("Try again");
  assert.notEqual(fresh, old);
  assert.ok(p.doc.activeElement === fresh, "wrong element has focus");
});

for (const [name, data] of [["a report", { games: [{ id: 1, hero: 8, enemies: [], won: false, buys: [], kda: [0, 5, 0], start: 1, duration: 900 }], total: 1, fetched_at: 1 }],
  ["no games", { games: [], total: 0 }]]) {
  test(`Try again that gets ${name} moves focus to the report heading`, async () => {
    let calls = 0;
    const p = await page(() => (calls++ ? [true, { plan: "free", ...data }] : failing()));
    const old = p.find("Try again");
    old.focus();
    await retryClick(p, old);
    assert.equal(p.find("Try again"), undefined);
    assert.ok(p.doc.activeElement === p.head, "wrong element has focus");
    assert.equal(p.head.tabIndex, -1);
  });
}

test("a retry does not take focus when it wasn't on Try again", async () => {
  const p = await page(failing);
  await retryClick(p, p.find("Try again"));
  assert.ok(p.doc.activeElement === p.doc.body, "wrong element has focus");
});

for (const [name, data] of [["private matches", { private: true, total: 0 }], ["no games", { total: 0 }]]) {
  test(`${name}: Grade a game is offered after Open Counter build, in the second-rank style`, async () => {
    const p = await page(() => [true, { plan: "free", games: [], ...data }]);
    const grade = p.find("Grade a game");
    assert.ok(grade);
    assert.equal(grade.href, "/grade/");
    assert.equal(grade.className, "btn line");
    assert.equal(p.find("Open Counter build").nextElementSibling, grade);
  });
}

test("a failed load offers only Try again", async () => {
  const p = await page(failing);
  assert.equal(p.find("Grade a game"), undefined);
});

test("a game with no item buys says only that", async () => {
  const game = { id: 1, hero: 8, enemies: [], won: false, buys: [], kda: [0, 5, 0], start: 1, duration: 900 };
  const p = await page(() => [true, { plan: "free", games: [game], total: 1, fetched_at: 1 }]);
  const text = p.root.textContent;
  assert.match(text, /No core item buys recorded in this game\./);
  assert.doesNotMatch(text, /have enough data/);
});

test("one locked game is said in the singular", async () => {
  const game = { id: 1, hero: 8, enemies: [], won: false, buys: [], kda: [0, 5, 0], start: 1, duration: 900 };
  const p = await page(() => [true, { plan: "free", games: [game], total: 2, fetched_at: 1 }]);
  assert.match(p.root.textContent, /1 more game is in your full report/);
});
