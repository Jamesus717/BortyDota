// "Show all" on /timings/, /items/ and /tiers/. Run with: node --test tests/show_all.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = name => readFileSync(new URL(`../site/static/${name}`, import.meta.url), "utf8");
const JS = read("site.js"), SITE_CSS = read("site.css"), FIX_CSS = read("fix.css");
const from = (start, end) => JS.slice(JS.indexOf(start), JS.indexOf(end, JS.indexOf(start)));

function node(more = {}) {
  const on = {}, attrs = new Set(), classes = new Set();
  return {
    dataset: {}, hidden: false, value: "", textContent: "", on, attrs, classes,
    classList: { add: c => classes.add(c), remove: c => classes.delete(c) },
    setAttribute(k) { attrs.add(k); },
    toggleAttribute(k, v) { if (v) attrs.add(k); else attrs.delete(k); },
    addEventListener(k, f) { const was = on[k]; on[k] = was ? () => { was(); f(); } : f; },
    querySelector: () => null, querySelectorAll: () => [],
    append() {}, after() {}, focus() {}, remove() {},
    fire(k) { on[k]?.(); },
    ...more,
  };
}
const heroRows = n => Array.from({ length: n }, (_, i) => {
  const link = node();
  return node({ dataset: { name: `Hero ${String(i + 1).padStart(3, "0")}`, v: i % 2 ? "2" : "1" }, link, querySelector: () => link });
});

test("/timings/: 30 shown, all after the click, search and filter reach past 30", () => {
  // The cut is made by these two rules; shown() below reads the page the way they do.
  assert.ok(SITE_CSS.includes('[data-tools="timing-hub"]:not([hidden], [data-all], [data-filtered]) ~ .thub tbody tr:nth-child(n+31) { display: none; }'));
  assert.ok(SITE_CSS.includes('[data-tools="timing-hub"]:not([hidden], [data-all], [data-filtered]) ~ .thub-more { display: block; }'));
  const rows = heroRows(40), more = node(), text = node(), count = node();
  let focused = null;
  rows[30].link.focus = () => { focused = 30; };
  const chips = ["all", "1", "2"].map(v => node({ dataset: { v }, click() { this.fire("click"); } }));
  const sort = node({ value: "az:-1", selectedIndex: 0 });
  const tools = node({
    dataset: { tools: "timing-hub" }, hidden: true, parentElement: { querySelector: s => (s === ".thub-more" ? more : null) },
    querySelector: s => ({ "[data-count]": count, input: text, select: sort })[s] ?? null,
    querySelectorAll: () => chips,
  });
  let order = [];
  const body = { rows, dataset: {}, parentElement: {}, append(...r) { order = r; } };
  const document = {
    createElement: () => node(), querySelector: () => null, getElementById: () => ({ querySelector: () => body }),
    querySelectorAll: s => (s === "[data-tools]" ? [tools] : []),
  };
  // The line that starts the controls on the page: without it they stay hidden and every row shows.
  const wiring = JS.match(/^document\.querySelectorAll\("\[data-tools\]"\).*$/m)?.[0] ?? "";
  const code = from("/* search ranking", "/* end search ranking") + from("/* A row's data-v", "/* Filter chips")
    + from("function tableTools(", "\n}\n") + "\n}";
  const history = { state: null, replaceState(state) { this.state = state; } };
  const run = new Function("document", "location", "URLSearchParams", "nothingFound", "history", `${code};\n${wiring}`);
  const open = () => run(document, { search: "" }, URLSearchParams, () => {}, history);
  open();
  const cut = () => !tools.hidden && !tools.attrs.has("data-all") && !tools.attrs.has("data-filtered");
  const shown = () => rows.filter((r, i) => !r.hidden && !(cut() && i >= 30)).map(r => r.dataset.name);
  const type = v => { text.value = v; text.fire("input"); };

  assert.equal(shown().length, 30);
  type("hero 037");
  assert.deepEqual(shown(), ["Hero 037"]);
  type("");
  assert.equal(shown().length, 30);
  chips[2].click();
  assert.equal(shown().length, 20);
  assert.ok(shown().includes("Hero 040"));
  chips[0].click();
  assert.equal(shown().length, 30);
  more.fire("click");
  assert.equal(shown().length, 40);
  assert.equal(focused, 30);
  type("hero 037");
  type("");
  assert.equal(shown().length, 40);
  // Back: the page is built again with an empty box and the same history entry.
  type("hero 037");
  text.value = "";
  open();
  assert.deepEqual([text.value, shown()], ["hero 037", ["Hero 037"]]);
  type("");
  assert.equal(history.state.q, "");
  // Filter, sort and "Show all" come back too, into a fresh page.
  const fresh = () => {
    for (const n of [more, text, sort, ...chips]) for (const k in n.on) delete n.on[k];
    tools.attrs.clear(); order = [];
    Object.assign(sort, { value: "az:-1", selectedIndex: 0 });
  };
  sort.dispatchEvent = e => sort.fire(e.type);
  history.state = null;
  fresh(); open();
  chips[2].click();
  Object.assign(sort, { value: "n:1", selectedIndex: 1 });
  sort.fire("change");
  more.fire("click");
  fresh(); open();
  assert.equal(shown().length, 20);
  assert.deepEqual([sort.value, order.length, tools.attrs.has("data-all")], ["n:1", 40, true]);
});

for (const [page, cls, cap, rule] of [["/items/", "items-list", 30, ".capped tbody tr:nth-child(n + 31)"], ["/tiers/", "tiers-list", 15, ".tiers-list.capped tbody tr:nth-child(n + 16)"]]) {
  test(`${page}: ${cap} shown with a button, all after the click, still open after Back`, () => {
    assert.ok(FIX_CSS.includes(rule));
    const open = history => {
      const rows = heroRows(40), buttons = [];
      const wrap = node({ classList: undefined });
      wrap.classList = { add: c => wrap.classes.add(c), remove: c => wrap.classes.delete(c), contains: c => c === cls };
      wrap.after = b => buttons.push(b);
      const table = { parentElement: wrap, tBodies: [{ rows }] };
      const document = { createElement: () => node(), querySelectorAll: () => [table] };
      new Function("document", "history", from("/* Long item and tier lists", "/* tier search"))(document, history);
      return { buttons, shown: () => (wrap.classes.has("capped") ? rows.slice(0, cap) : rows).length };
    };
    const history = { state: null, replaceState(s) { this.state = s; } };
    const first = open(history);
    assert.equal(first.shown(), cap);
    assert.equal(first.buttons[0]?.textContent, `Show all 40 ${cap === 30 ? "items" : "heroes"}`);
    first.buttons[0].fire("click");
    assert.equal(first.shown(), 40);
    const back = open(history);
    assert.equal(back.shown(), 40);
    assert.equal(back.buttons.length, 0);
  });
}

test("/items/ and /tiers/: a search or filter lifts the cut and hides the button", () => {
  for (const s of [
    '.items-list:not(:has(.tool-search input:not(:placeholder-shown), [data-v="all"][aria-pressed="false"])) .capped',
    'main:not(:has([data-tier-search] input:not(:placeholder-shown))) .tiers-list.capped',
    '.items-list:has(.tool-search input:not(:placeholder-shown), [data-v="all"][aria-pressed="false"]) .show-all,',
    'main:has([data-tier-search] input:not(:placeholder-shown)) .show-all { display: none; }',
  ]) assert.ok(FIX_CSS.includes(s), s);
});

test("data-shut-narrow: a fold open in the page shuts on phones, unless the address points inside it", () => {
  const code = from('document.querySelectorAll("details[data-wide-open]")', "\n});\n") + "\n});";
  const run = (wide, inside, shut = true) => {
    const fold = node({ open: true, dataset: { wideOpen: "" }, hasAttribute: () => shut, contains: () => inside });
    const document = { querySelectorAll: () => [fold], getElementById: () => null };
    new Function("document", "location", "matchMedia", code)(document, { hash: "" }, () => ({ matches: wide, addEventListener() {} }));
    return fold.open;
  };
  assert.equal(run(false, false), false);
  assert.equal(run(true, false), true);
  assert.equal(run(false, true), true);
  assert.equal(run(false, false, false), true);   // a fold without the mark is left alone
});
