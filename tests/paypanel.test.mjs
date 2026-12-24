// Run: node --test tests/paypanel.test.mjs   (no install needed, Node 18+)
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";

const src = name => readFileSync(new URL(`../site/static/${name}`, import.meta.url), "utf8");
const tick = () => new Promise(r => setImmediate(r));

/* Just enough DOM: one stand-in element per selector, and a record of where focus went. */
function dom() {
  const els = new Map(), doc = { active: null, listeners: {} };
  const el = name => ({
    name, hidden: false, disabled: false, tabIndex: 0, textContent: "", dataset: {}, listeners: {}, kids: [],
    addEventListener(t, f) { this.listeners[t] = f; },
    fire(t, e = {}) { return this.listeners[t] && this.listeners[t](e); },
    focus() { if (!this.hidden) { doc.active = this; this.fire("focus"); } },
    querySelector: s => get(s), querySelectorAll: () => [],
    prepend(k) { this.kids.unshift(k); }, append(k) { this.kids.push(k); }, replaceChildren() {},
    getClientRects() { return this.hidden ? [] : [1]; }, classList: { add() {}, remove() {}, toggle() {} },
  });
  const get = s => els.get(s) || els.set(s, el(s)).get(s);
  const document = {
    querySelector: get, querySelectorAll: () => [], createElement: () => el("new"), body: el("body"),
    documentElement: el("html"), addEventListener(t, f) { doc.listeners[t] = f; }, readyState: "complete",
  };
  return { doc, get, document };
}

test("pay panel: focus wraps at both ends, Esc closes and returns to the opener", () => {
  const { doc, get, document } = dom();
  const panel = get("[data-pay]"), close = get("[data-pay-close]"), done = get("[data-pay-done]");
  panel.hidden = true;
  done.hidden = true;
  panel.querySelectorAll = () => [close, get("iframe"), done];
  vm.runInNewContext(src("founders.js"), { document, window: {}, URL, Date, AbortSignal, fetch: () => new Promise(() => {}) });
  const opener = get("opener");
  opener.href = "https://pay.example/x?client_reference_id=1";
  doc.listeners.click({ target: { closest: () => opener }, button: 0, preventDefault() {} });
  assert.equal(doc.active, close);
  assert.equal(panel.kids.length, 2, "a focus guard at each end");
  const [head, tail] = panel.kids;
  head.focus();   // Shift+Tab from Close
  assert.equal(doc.active.name, "iframe");
  tail.focus();   // Tab past the last control
  assert.equal(doc.active, close);
  doc.listeners.keydown({ key: "Escape" });
  assert.equal(panel.hidden, true);
  assert.equal(doc.active, opener);
});

/* me.js as a signed-in founder. `sub` answers each /api/subscription call in turn. */
async function founder(...sub) { return premium(true, ...sub); }
async function premium(member, ...sub) {
  const d = dom();
  d.get("[data-me-sub]").hidden = true;
  d.get("[data-me-sub]").querySelectorAll = () => [d.get("[data-me-cancel]"), d.get("[data-me-resume]")];
  const me = { ok: true, json: async () => ({ signedIn: true, user: { plan: "premium", steam_id: "1" }, member }) };
  const fetch = async url => (url === "/api/me" ? me : url === "/api/subscription" ? sub.shift()() : new Promise(() => {}));
  vm.runInNewContext(src("me.js"), { document: d.document, window: {}, location: { search: "" }, history: {},
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} }, fetch, URL, URLSearchParams, Date, AbortSignal, setTimeout });
  await tick();
  return d;
}
const answer = (body, ok = true) => () => ({ ok, json: async () => body });

test("membership box says it is loading while /api/subscription hangs", async () => {
  let finish;
  const { get } = await founder(() => new Promise(r => { finish = r; }));
  assert.equal(get("[data-me-sub]").hidden, false);
  assert.equal(get("[data-me-sub-text]").textContent, "Loading your membership…");
  finish(answer({ member: true })());
  await tick();
  assert.equal(get("[data-me-sub-text]").textContent, "Membership active.");
});

test("a hand-made founder (no membership) gets no box held while it loads", async () => {
  const { get } = await premium(false, () => new Promise(() => {}));
  assert.equal(get("[data-me-sub]").hidden, true);
});

test("no subscription hides the box again; a 500 shows the error text", async () => {
  assert.equal((await founder(answer({ member: false }))).get("[data-me-sub]").hidden, true);
  const broken = await founder(answer({}, false));
  assert.match(broken.get("[data-me-sub-text]").textContent, /^Couldn't load your membership/);
});

test("cancel fails and the reload fails: focus lands on the error message", async () => {
  const down = answer({}, false);
  const { doc, get } = await founder(answer({ member: true }), down, down);
  get("[data-me-confirm-yes]").fire("click");
  await tick();
  assert.equal(doc.active, get("[data-me-error]"));
  assert.equal(doc.active.tabIndex, -1);
});
