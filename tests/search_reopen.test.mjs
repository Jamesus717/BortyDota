// Header search: after Esc, ArrowDown opens the same results again.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const js = readFileSync(new URL("../site/static/site.js", import.meta.url), "utf-8");
const src = "function combo(" + js.split("function combo(")[1].split("function heroRow(")[0];

function el() {
  const e = {
    children: [], attrs: {}, on: {}, value: "",
    set innerHTML(_) { e.children = []; },
    setAttribute(k, v) { e.attrs[k] = v; },
    removeAttribute(k) { delete e.attrs[k]; },
    append(...c) { e.children.push(...c); },
    addEventListener(k, f) { e.on[k] = f; },
    scrollIntoView() {},
  };
  return e;
}

test("Esc closes and keeps the text, ArrowDown reopens, aria-expanded follows", () => {
  const combo = new Function("document", `${src}; return combo;`)({ createElement: el });
  const input = el(), list = el();
  combo(input, list, { options: q => ["Sniper", "Slardar"].filter(n => n.toLowerCase().startsWith(q)), draw: n => [n], choose() {} });
  const key = k => { let stopped = false; input.on.keydown({ key: k, preventDefault() { stopped = true; } }); return stopped; };
  input.value = "s";
  input.on.input();
  assert.equal(input.attrs["aria-expanded"], "true");
  assert.ok(key("Escape"), "the browser must not clear a search box while the list is open");
  assert.deepEqual([input.attrs["aria-expanded"], list.children.length], ["false", 0]);
  assert.ok(!key("Escape"));
  key("ArrowDown");
  assert.deepEqual([input.attrs["aria-expanded"], list.children.length], ["true", 2]);
  input.value = "zz";
  input.on.input();
  assert.deepEqual([input.attrs["aria-expanded"], list.children.length], ["true", 1]);  // the "No match" row shows
});

test("in the menu, Esc closes only an open list; with the list closed it closes the menu", () => {
  const shell = js.split("/* Shell:")[1].split("/* Theme:")[0];
  const input = el(), list = el(), link = el(), btn = el(), side = el(), docKeys = [];
  let focused = input;
  link.focus = () => { focused = link; };
  btn.focus = () => { focused = btn; };
  btn.click = () => btn.on.click();
  side.classList = { has: false, contains() { return this.has; }, toggle(_, on) { this.has = on; } };
  side.querySelector = s => s === "[data-menu]" ? btn : input;
  link.closest = btn.closest = () => side;
  input.focus = () => { focused = input; };
  const document = { createElement: el, addEventListener: (_, f) => docKeys.push(f),
    querySelectorAll: s => s === "[data-menu]" ? [btn] : [link] };
  const window = { scrollY: 0, addEventListener() {}, matchMedia: () => ({ matches: false }) };
  const combo = new Function("document", `${src}; return combo;`)(document);
  new Function("document", "window", `/*${shell}`)(document, window);
  combo(input, list, { options: () => ["Sniper"], draw: n => [n], choose() {} });
  const key = k => {
    const ev = { key: k, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
    input.on.keydown(ev);
    docKeys.forEach(f => f(ev));
  };
  for (const [opened, opener] of [[() => link.on.click({ preventDefault() {} }), link], [() => btn.click(), btn]]) {
    opened();
    input.focus();
    input.value = "sn";
    input.on.input();
    key("Escape");  // list open
    assert.deepEqual([side.classList.has, list.children.length], [true, 0]);
    assert.ok(focused === input);
    key("ArrowDown");
    assert.equal(list.children.length, 1);
    key("Escape");
    key("Escape");  // list closed
    assert.ok(!side.classList.has);
    assert.ok(focused === opener);
  }
});
