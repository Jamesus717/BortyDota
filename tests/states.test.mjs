// Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../site/static/site.js", import.meta.url), "utf-8");
const code = src.slice(src.indexOf("function stateSwitch"), src.indexOf('document.querySelectorAll("[data-hero-search]")'));

// The switch with no table rows, on a fake address bar and history.
function open(search) {
  const location = { href: `https://example.test/items/${search}`, get search() { return new URL(this.href).search; } };
  const entries = [location.href];
  const history = {
    pushState(_s, _t, url) { location.href = String(url); entries.push(location.href); },
    replaceState(_s, _t, url) { location.href = entries[entries.length - 1] = String(url); },
  };
  const window = { addEventListener(_type, fn) { this.popstate = fn; } };
  const buttons = ["", "behind", "even", "ahead"].map(state => ({
    dataset: { state }, addEventListener(_type, fn) { this.click = fn; }, setAttribute(_a, v) { this.pressed = v === "true"; },
  }));
  const box = { dataset: {}, querySelectorAll: () => buttons, querySelector: () => ({}) };
  const body = { dataset: {}, parentElement: { querySelectorAll: () => [] } };
  const sort = { selectedIndex: 0, selectedOptions: [{}], querySelector: () => ({}), dispatchEvent() {} };
  new Function("location", "history", "window", "fetch", `${code}; return stateSwitch;`)(
    location, history, window, async () => ({ ok: true, json: async () => ({}) }))(box, [], body, sort, () => {});
  const settle = () => new Promise(done => setTimeout(done));
  return {
    entries, location, shown: () => body.dataset.state,
    click: async i => { buttons[i].click(); await settle(); },
    back: async () => { entries.pop(); location.href = entries[entries.length - 1]; window.popstate(); await settle(); },
  };
}

test("each new state is one history entry, and Back returns through them", async () => {
  const page = open("");
  for (const i of [1, 1, 2, 3]) await page.click(i);
  assert.equal(page.entries.length, 4);
  for (const state of ["even", "behind", ""]) {
    await page.back();
    assert.equal(page.shown(), state);
  }
});

test("a shared link opens its state without a new entry; a bad value means all games", async () => {
  const shared = open("?state=even");
  await new Promise(done => setTimeout(done));
  assert.equal(shared.shown(), "even");
  assert.equal(shared.entries.length, 1);
  const bad = open("?state=nope");
  await bad.click(0);
  assert.equal(bad.entries.length, 1);
  assert.equal(bad.location.search, "");
});

// The signed-in header link's spoken name, run from site.js on a fake link.
const linkCode = src.slice(src.indexOf('const span = document.createElement("span");\n  span.textContent = user.display_name'),
  src.indexOf("/* Home: numbers count up")).split("})();")[0];

function ariaLabel(user) {
  let label;
  const link = { replaceChildren() {}, append() {}, classList: { add() {} }, setAttribute: (_a, v) => { label = v; } };
  new Function("document", "link", "user", linkCode)({ createElement: () => ({}) }, link, user);
  return label;
}

test("a founder with no name gets 'Your profile' once", () => {
  assert.equal(ariaLabel({ plan: "premium" }), "Your profile Founder");
  assert.equal(ariaLabel({ plan: "premium", display_name: "Sam" }), "Your profile: Sam Founder");
});

test("a table row with several filter values shows under each of them only", () => {
  const rowHas = new Function(`${src.match(/const rowHas = .*/)[0]} return rowHas;`)();
  const row = { dataset: { v: "1 2" } };
  assert.deepEqual(["1", "2", "3", "4", "5"].filter(v => rowHas(row, v)), ["1", "2"]);
});

test("the open phone menu locks the page, gives the scroll position back, and closes when the page is left", () => {
  const css = readFileSync(new URL("../site/static/site.css", import.meta.url), "utf-8");
  const narrow = css.slice(css.indexOf("@media (max-width: 1023px) {\n  .side {")).split("\n}")[0];
  assert.match(narrow, /html:has\(\.side\.open\) \{ overflow: hidden; overflow-anchor: none; \}/);

  const drawer = src.slice(src.indexOf('document.querySelectorAll("[data-menu]")'), src.indexOf("/* Theme:"));
  const on = {}, classes = new Set();
  const side = { classList: { contains: c => classes.has(c), toggle: (c, yes) => classes[yes ? "add" : "delete"](c) } };
  const btn = { closest: () => side, setAttribute() {}, focus() {}, addEventListener: (type, f) => { on[type] = f; } };
  const listen = { addEventListener: (type, f) => { on[type === "click" ? "pageClick" : type] = f; } };
  const win = { ...listen, scrollY: 300, matchMedia: () => ({ matches: true }), scrollTo: to => { win.scrollY = to.top; } };
  new Function("document", "window", drawer)({ ...listen, querySelectorAll: () => [btn] }, win);
  on.click();
  assert.ok(classes.has("open"));
  win.scrollY = 0;
  on.click();
  assert.equal(win.scrollY, 300);
  on.click();
  on.pagehide();
  assert.ok(!classes.has("open"));
});
