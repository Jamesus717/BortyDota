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
