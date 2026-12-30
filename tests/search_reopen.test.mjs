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
    getAttribute(k) { return e.attrs[k]; },
    removeAttribute(k) { delete e.attrs[k]; },
    append(...c) { e.children.push(...c); },
    addEventListener(k, f) { e.on[k] = f; },
    scrollIntoView() {},
  };
  return e;
}

test("Esc closes and keeps the text, ArrowDown reopens, aria-expanded follows", () => {
  const combo = new Function("document", `${src}; return combo;`)({ createElement: el, body: el() });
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
  assert.deepEqual([input.attrs["aria-expanded"], list.children.length], ["false", 1]);  // the "No match" row shows, with no list of options open
});

test("a choice left out because it is already picked is named, not \"No match\"", () => {
  const searchMatches = (index, q) => index.filter(o => o.name.toLowerCase().startsWith(q));
  const combo = new Function("document", "searchMatches", `${src}; return combo;`)({ createElement: el, body: el() }, searchMatches);
  const input = el(), list = el();
  combo(input, list, { options: () => [], draw() {}, choose() {}, picked: () => [{ name: "Sniper" }], pickedAs: "in your pool" });
  const typed = v => { input.value = v; input.on.input(); return list.children[0].textContent; };
  assert.equal(typed("sni"), "Sniper is already in your pool");
  assert.equal(typed("zz"), "No match");
});

test("the message is read out by one shared status line and is not a choice", () => {
  const body = el();
  const combo = new Function("document", `${src}; return combo;`)({ createElement: el, body });
  const boxes = [[el(), el()], [el(), el()]];
  for (const [input, list] of boxes) combo(input, list, { options: q => q === "s" ? ["Sniper"] : [], draw: n => [n], choose() {} });
  const [[input, list]] = boxes;
  assert.equal(body.children.length, 1);
  const said = body.children[0];
  assert.deepEqual([said.className, said.attrs.role], ["sr-only", "status"]);
  const type = v => { input.value = v; input.on.input(); };
  type("zz");
  assert.equal(said.textContent, "No match");
  type("s");
  assert.equal(said.textContent, "");
  type("zz");
  input.on.blur();
  assert.equal(said.textContent, "");
});

test("the list is a listbox only while it holds options, and expanded follows", () => {
  const combo = new Function("document", `${src}; return combo;`)({ createElement: el, body: el() });
  const input = el(), list = el();
  combo(input, list, { options: q => q === "s" ? ["Sniper"] : [], draw: n => [n], choose() {} });
  const type = v => {
    input.value = v; input.on.input();
    return [list.attrs.role, input.attrs["aria-expanded"], input.attrs["aria-activedescendant"]];
  };
  assert.deepEqual(type("zz"), [undefined, "false", undefined]);
  assert.equal(list.children[0].attrs.role, undefined);  // a plain list item
  assert.deepEqual(type("s"), ["listbox", "true", undefined]);
  input.on.keydown({ key: "ArrowDown", preventDefault() {} });
  assert.equal(input.attrs["aria-activedescendant"], list.children[0].id);
  assert.deepEqual(type("zz"), [undefined, "false", undefined]);
  input.on.blur();
  assert.equal(list.attrs.role, "listbox");
});

test("in the menu, Esc closes only an open list; with the list closed it closes the menu", () => {
  const shell = js.split("/* Shell:")[1].split("/* Theme:")[0];
  const input = el(), list = el(), link = el(), btn = el(), side = el(), docKeys = [];
  let focused = input;
  const still = o => assert.equal(o?.preventScroll, true, "Esc must not scroll the page when focus goes back");
  link.focus = o => { still(o); focused = link; };
  btn.focus = o => { still(o); focused = btn; };
  btn.click = () => btn.on.click();
  side.classList = { has: false, contains() { return this.has; }, toggle(_, on) { this.has = on; } };
  side.querySelector = s => s === "[data-menu]" ? btn : input;
  link.closest = btn.closest = () => side;
  let focusOpts;
  input.focus = o => { focused = input; focusOpts = o; };
  const document = { createElement: el, body: el(), addEventListener: (_, f) => docKeys.push(f),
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
    if (opener === link) assert.equal(focusOpts?.preventScroll, true, "opening at the search box must not scroll the page");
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

test("index arriving late: no list after Esc or leaving the box, typing or ArrowDown shows it", async () => {
  const block = "document.querySelectorAll(\"[data-site-search]\")" +
    js.split("document.querySelectorAll(\"[data-site-search]\")")[1].split("// Enter picks a suggestion")[0] + "});";
  for (const [close, again] of [["Escape", "type"], ["Escape", "ArrowDown"], ["blur", "type"], ["blur", "ArrowDown"], [null]]) {
    const input = el(), list = el();
    input.addEventListener = (k, f) => { const prev = input.on[k]; input.on[k] = ev => { prev?.(ev); f(ev); }; };
    let arrive, loading;
    const fetch = () => loading = new Promise(r => { arrive = () => r({ ok: true, json: () => [["Sniper", "/heroes/sniper/", "Hero"]] }); });
    const form = { querySelector: s => s === "input" ? input : list };
    const document = { createElement: el, body: el(), querySelectorAll: () => [form] };
    const searchMatches = (index, q) => index.filter(o => o.name.toLowerCase().startsWith(q));
    input.dispatchEvent = () => input.on.input();
    new Function("document", "fetch", "searchMatches", "FRESH", "Event", `${src}; ${block}`)(document, fetch, searchMatches, {}, class {});
    const key = k => input.on.keydown({ key: k, preventDefault() {} });
    input.value = "sn";
    input.on.input();  // says it is loading
    assert.equal(list.children[0].textContent, "Loading…");
    if (close === "Escape") key(close);
    if (close === "blur") input.on.blur();
    arrive();
    await loading;
    await new Promise(r => setImmediate(r));
    if (close) {
      assert.deepEqual([input.attrs["aria-expanded"], list.children.length], ["false", 0]);
      if (again === "type") input.on.input();
      else key(again);
    }
    assert.equal(input.attrs["aria-expanded"], "true");
    assert.ok(!list.children[0].className, "a real result, not the No match row");
  }
});

test("counter page, My heroes box: an unknown name is answered in the other hero boxes' words", () => {
  const setUp = "function setUpPool(" + readFileSync(new URL("../site/static/counter.js", import.meta.url), "utf-8").split("function setUpPool(")[1].split('fetch("/assets/compare-data.json"')[0];
  const node = el();
  node.replaceChildren = () => {};
  node.querySelector = () => node;
  let box;
  new Function("document", "data", "box", "only", "loadPool", "combo", "heroRow", `let pool; ${setUp} setUpPool();`)(
    { querySelectorAll: () => [] }, { heroes: {} }, node, node, () => [], (input, list, o) => { box = o; }, () => []);
  assert.equal(box.empty, "No hero by that name");
});

test("header search: a failed index says so, once, and the next key press asks again", async () => {
  const block = "document.querySelectorAll(\"[data-site-search]\")" +
    js.split("document.querySelectorAll(\"[data-site-search]\")")[1].split("// Enter picks a suggestion")[0] + "});";
  const input = el(), list = el(), settle = () => new Promise(r => setImmediate(r));
  input.addEventListener = (k, f) => { const prev = input.on[k]; input.on[k] = ev => { prev?.(ev); f(ev); }; };
  input.dispatchEvent = () => input.on.input();
  let asked = 0, ok = false;
  const fetch = async () => { asked++; return { ok, status: 500, json: () => [["Sniper", "/heroes/sniper/", "Hero"]] }; };
  const document = { createElement: el, body: el(), querySelectorAll: () => [{ querySelector: s => s === "input" ? input : list }] };
  const searchMatches = (index, q) => index.filter(o => o.name.toLowerCase().startsWith(q));
  new Function("document", "fetch", "searchMatches", "FRESH", "Event", `${src}; ${block}`)(document, fetch, searchMatches, {}, class {});
  input.value = "sn";
  input.on.input();
  await settle();
  assert.deepEqual([asked, list.children[0].textContent], [1, "Search did not load. Check your connection."]);
  ok = true;
  input.on.input();
  await settle();
  assert.deepEqual([asked, list.children[0].className], [2, undefined]);
  input.value = "zz";
  input.on.input();
  assert.equal(list.children[0].textContent, "No hero or item by that name");
});
