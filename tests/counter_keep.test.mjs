// /counter/ keeps its choices over reload, Back and Forward (site/static/site.js). Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const SITE_JS = readFileSync(new URL("../site/static/site.js", import.meta.url), "utf8");
const COUNTER_JS = readFileSync(new URL("../site/static/counter.js", import.meta.url), "utf8");
const CODE = SITE_JS.slice(SITE_JS.indexOf("/* clear first */"), SITE_JS.indexOf("/* A long list starts short")) + COUNTER_JS.slice(COUNTER_JS.indexOf("/* Counter heroes:"));

const node = () => {
  const on = {};
  return {
    children: [], dataset: {}, checked: false, value: "",
    append(...c) { this.children.push(...c); }, replaceChildren(...c) { this.children = c; },
    setAttribute() {}, focus() {}, scrollIntoView() {},
    addEventListener(type, fn) { on[type] = fn; }, fire(type) { on[type]({ preventDefault() {} }); },
  };
};
const HERO = name => [name, name.toLowerCase(), 5000, 50, 50, 50];
const DATA = { min: 100, heroes: { 1: HERO("Axe"), 2: HERO("Bane") }, h2h: { "1|2": [300, 58, 54, 62] } };

// One load of the page over the same history entry.
async function load(history) {
  const parts = {}, part = s => (parts[s] ||= node());
  const toDraft = { ...node(), setAttribute(k, v) { this[k] = v; } };   // the button under the result table
  const box = { ...node(), querySelector: part }, out = { ...node(), querySelector: () => null };
  const form = { ...node(), querySelector: part };
  const links = Object.keys(DATA.heroes).map(id => ({ dataset: { id }, querySelector: () => ({ getAttribute: () => "/h.png" }) }));
  const document = {
    createElement: node, querySelector: s => (s === "[data-pool]" ? box : out),
    querySelectorAll: s => ({ "[data-counter]": [form], "[data-hero-list] a": links, '.hp-go a[href^="/draft/"]': [toDraft] })[s] || [],
  };
  const pickers = [];
  const combo = Object.assign((input, list, o) => pickers.push(o), { said: {} });
  new Function("document", "history", "localStorage", "fetch", "signedNum", "FRESH", "combo", "heroRow", "searchMatches", CODE)(
    document, history, { getItem: () => null }, async () => ({ json: async () => DATA }), String, {},
    combo, h => [h.name], list => list);
  await new Promise(r => setImmediate(r));
  const remove = i => part("[data-enemy-chips]").children[i].children.at(-1).fire("click");
  return { form, out, toDraft, remove, only: part("[data-pool-only]"), count: () => part("[data-enemy-count]").textContent, pick: id => pickers[1].choose({ id }) };
}
const entry = state => ({ state, replaceState(s) { this.state = structuredClone(s); } });

test("enemies, result and Only my heroes come back; a new entry starts empty", async () => {
  const history = entry(null);
  const first = await load(history);
  first.pick("2");
  first.form.fire("submit");
  first.only.checked = true;
  first.only.fire("change");
  const again = await load(history);
  assert.equal(again.count(), "1 of 5");
  assert.equal(again.only.checked, true);
  assert.ok(again.out.children.length > 0);
  const fresh = await load(entry(null));
  assert.equal(fresh.count(), "0 of 5");
  assert.equal(fresh.out.children.length, 0);
});

test("junk and removed heroes in the kept state are ignored", async () => {
  for (const counter of ["junk", { vs: "x", shown: 3, only: "yes" }, { vs: ["99", "2", "2", null], shown: ["99"] }]) {
    const page = await load(entry({ counter }));
    assert.equal(page.count(), Array.isArray(counter.vs) ? "1 of 5" : "0 of 5");
    assert.equal(page.only.checked, false);
    assert.equal(page.out.children.length, 0);
  }
});

test("a browser that refuses replaceState leaves the page working", async () => {
  const page = await load({ state: null, replaceState() { throw new Error("SecurityError"); } });
  page.pick("2");
  page.form.fire("submit");
  assert.equal(page.count(), "1 of 5");
  assert.ok(page.out.children.length > 0);
});

test("the /draft/ link carries the picks in order, through remove and reload", async () => {
  const history = entry(null);
  const page = await load(history);
  assert.equal(page.toDraft.href, "/draft/");
  page.pick("2");
  page.pick("1");
  assert.equal(page.toDraft.href, "/draft/?vs=bane,axe");
  assert.equal((await load(history)).toDraft.href, "/draft/?vs=bane,axe");
  page.remove(0);
  assert.equal(page.toDraft.href, "/draft/?vs=axe");
  page.remove(0);
  assert.equal(page.toDraft.href, "/draft/");
});
