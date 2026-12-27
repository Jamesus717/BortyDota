// Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = path => readFileSync(new URL(path, import.meta.url), "utf-8");
const block = read("../site/static/site.js").split("/* search ranking")[1].split("/* end search ranking */")[0];
const searchMatches = new Function(`/*${block}; return searchMatches;`)();
const aliases = JSON.parse(read("../site/search_aliases.json"));
const find = (names, text) => searchMatches(names.map(name => ({ name, aliases: aliases[name] })), text).map(o => o.name);

test("exact name, exact alias, starts with, initials, substring", () => {
  const names = ["Gleam", "Abaddon Mask", "Amulet", "Anti-Mage", "Am"];
  assert.deepEqual(find(names, "am"), ["Am", "Anti-Mage", "Amulet", "Abaddon Mask", "Gleam"]);
});

test("a two-meaning alias shows both, above other matches", () => {
  assert.deepEqual(find(["Abyssal Blade", "Shadow Shaman", "Storm Spirit"], "ss"), ["Shadow Shaman", "Storm Spirit", "Abyssal Blade"]);
});

test("a stat page is found by name and short name, after heroes and items and as an extra row beside the 7 shown", () => {
  const items = Array.from({ length: 9 }, (_, i) => ({ name: `Mask ${i}`, kind: "Item" }));
  const stat = { name: "Items by attack speed", kind: "Page", aliases: ["attack-speed", "as"] };
  const rows = [{ name: "Assault Cuirass", kind: "Item" }, ...items, stat];
  const names = q => searchMatches(rows, q).map(o => o.name);
  const hits = searchMatches(rows, "as");
  assert.equal(hits.max, 8);
  assert.deepEqual(names("as").slice(0, 8), ["Assault Cuirass", "Mask 0", "Mask 1", "Mask 2", "Mask 3", "Mask 4", "Mask 5", stat.name]);
  assert.equal(names("as").length, 11);
  assert.equal(names("attack speed")[0], stat.name);
  assert.equal(names("attack")[0], stat.name);
});

test("short names: the hero and item rows shown are the same with or without the stat pages", () => {
  const tips = Object.values(JSON.parse(read("../site/static/item-tips.json")));
  const names = [...new Set([...Object.keys(aliases), ...tips.map(t => t.n)])];
  const base = names.map(name => ({ name, kind: "Item", aliases: aliases[name] }));
  const short = { as: "attack speed", ms: "movement speed", mr: "magic resistance", hp: "health", int: "intelligence",
    agi: "agility", str: "strength", dmg: "damage" };
  const stats = Object.entries(short).map(([s, label]) => ({ name: `Items by ${label}`, kind: "Page", aliases: [s] }));
  const shown = (rows, q) => { const hits = searchMatches(rows, q); return hits.slice(0, hits.max || 7); };
  for (const [q, label] of Object.entries(short)) {
    const after = shown([...base, ...stats], q);
    assert.deepEqual(after.filter(o => o.kind !== "Page"), shown(base, q), q);
    assert.ok(after.some(o => o.name === `Items by ${label}`), q);
  }
});

test("initials, with 'of' and 'the' optional", () => {
  for (const q of ["kotl", "kl"]) assert.deepEqual(find(["Keeper of the Light"], q), ["Keeper of the Light"]);
  assert.deepEqual(find(["Lotus Orb", "Legion Commander"], "lc"), ["Legion Commander"]);
});

test("case, spaces, hyphens and apostrophes are ignored", () => {
  assert.deepEqual(find(["Anti-Mage"], "ANTI mage"), ["Anti-Mage"]);
  assert.deepEqual(find(["Nature's Prophet"], "natures-prophet"), ["Nature's Prophet"]);
  assert.deepEqual(find(["Sange and Yasha"], "S&Y"), ["Sange and Yasha"]);
  assert.deepEqual(find(["Axe"], " - "), []);
});

test("no match: one line with the typed text as text, and a button that clears the box", () => {
  const src = read("../site/static/site.js").split("/* nothing found")[1].split("/* end nothing found */")[0];
  const button = { addEventListener(type, fn) { this[type] = fn; } };
  const nothingFound = new Function("document", `/*${src}; return nothingFound;`)({ createElement: () => button });
  const box = { style: {}, append(el) { this.child = el; } };
  const input = { value: "<b>obs", dispatchEvent(e) { this.sent = e.type; }, focus() {} };
  nothingFound(box, "<b>obs", input);
  assert.equal(box.textContent, "Nothing found for “<b>obs”. ");
  assert.equal(box.style.overflowWrap, "anywhere");
  assert.equal(box.child.textContent, "Clear search");
  button.click();
  assert.deepEqual([input.value, input.sent], ["", "input"]);
});

const site = read("../site/static/site.js");
const between = name => `/*${site.split(`/* ${name}:`)[1].split(`/* end ${name} */`)[0]}`;

test("items list address: choices are kept, defaults leave it clean", () => {
  const listAddress = new Function(`${between("list address")}; return listAddress;`)();
  const kept = listAddress("https://x.test/items/?state=ahead", { show: "helps", q: "blink", sort: "wr:1" });
  const p = new URL(kept).searchParams;
  assert.deepEqual(["state", "show", "q", "sort"].map(k => p.get(k)), ["ahead", "helps", "blink", "wr:1"]);
  assert.equal(listAddress(kept, { show: "", q: "", sort: "" }), "https://x.test/items/?state=ahead");
});

test("tier search: nickname match, count, empty sections and empty state", () => {
  const row = (name, alias) => ({ dataset: { name, alias } });
  const rows = [row("anti-mage", "am"), row("axe")];
  const nav = {}, links = rows.map(() => ({ textContent: "Above (1)", parentElement: nav }));
  const groups = rows.map((r, i) => {
    const heading = { textContent: "(1)" };
    return { heading, contains: x => x === r, querySelector: s => s === ".head" ? { id: String(i) } : heading };
  });
  const input = { value: "", addEventListener(type, fn) { const was = this[type]; this[type] = was ? () => { was(); fn(); } : fn; } }, count = {};
  let none;
  const document = {
    querySelectorAll: s => s.startsWith("main") ? rows : groups.map(g => ({ closest: () => g })),
    querySelector: s => links[s.match(/#(\d)/)[1]],
    createElement: () => (none = { setAttribute() {} }),
  };
  const box = { querySelector: s => s === "input" ? input : count, after() {} };
  let empty = "";
  // One history entry, as the browser keeps it across Back and reload.
  const history = { state: null, replaceState(state) { this.state = state; } };
  const build = new Function("document", "nothingFound", "history", "addEventListener", `${between("search ranking")}${between("tier search")}; return tierSearch;`)(
    document, (p, text) => { empty = text; }, history, () => {});
  build(box);
  assert.equal(count.textContent, "2 of 2");
  input.value = "AM";
  input.input();
  assert.deepEqual([rows.map(r => r.hidden), groups.map(g => g.hidden), count.textContent], [[false, true], [false, true], "1 of 2"]);
  assert.deepEqual([links.map(l => l.hidden), links[0].textContent, groups[0].heading.textContent], [[false, true], "Above (1)", "(1)"]);
  input.value = "zzz";
  input.input();
  assert.deepEqual([nav.hidden, links[1].textContent, groups[1].heading.textContent], [true, "Above (0)", "(0)"]);
  assert.deepEqual([count.textContent, empty], ["0 of 2", "zzz"]);
  input.value = "";
  input.input();
  assert.deepEqual([nav.hidden, links.map(l => l.hidden), links[1].textContent], [false, [false, false], "Above (1)"]);
  // Back: the page is built again with an empty box and the same history entry.
  input.value = "AM";
  input.input();
  input.value = "";
  delete input.input;
  build(box);
  assert.deepEqual([input.value, rows.map(r => r.hidden), count.textContent], ["AM", [false, true], "1 of 2"]);
});

test("items list address: search text from the address is capped at 50 characters", () => {
  const listQuery = new Function(`${between("list address")}; return listQuery;`)();
  assert.equal(listQuery(new URLSearchParams(`q=${"a".repeat(300)}`)), "a".repeat(50));
  assert.equal(listQuery(new URLSearchParams("")), "");
  assert.equal(listQuery(new URLSearchParams({ q: `${"a".repeat(49)}\u{1F600}b` })), `${"a".repeat(49)}\u{1F600}`);   // whole emoji
});

test("hero 76 is found by the game's name, the old name and od, in the search box and the table filter", () => {
  const name = "Outworld Destroyer";
  for (const q of ["od", "outworld devourer", "outworld destroyer", "devourer"]) {
    assert.deepEqual(find([name], q), [name], q);
    // table rows split data-alias on spaces (site.js), so no nickname may rely on one
    assert.equal(searchMatches([{ name, aliases: aliases[name].join(" ").split(" ") }], q).length, 1, q);
  }
});

test("counter list: clear rows first, unsure after, order and rows unchanged", () => {
  const src = read("../site/static/site.js").split("/* clear first */")[1].split("/* end clear first */")[0];
  const clearFirst = new Function(`${src}; return clearFirst;`)();
  const rows = [{ id: 1, v: "unsure" }, { id: 2, v: "helps" }, { id: 3, v: "unsure" }, { id: 4, v: "hurts" }];
  assert.deepEqual(clearFirst(rows).map(part => part.map(r => r.id)), [[2, 4], [1, 3]]);
});

const ranking = read("../site/static/site.js").split("/* search ranking")[1].split("/* end search ranking */")[0];

test("daily and quiz pages are found in the top 3 by their short names", () => {
  const py = read("../site/build_site.py");
  const rows = [...py.matchAll(/\("([^"]+)", "\/(?:daily|quiz)\/", (\[[^\]]+\])\)/g)]
    .map(([, name, short]) => ({ name, kind: "Page", aliases: JSON.parse(short) }));
  assert.equal(rows.length, 2);
  const others = Object.values(JSON.parse(read("../site/static/item-tips.json"))).map(t => ({ name: t.n, kind: "Item" }));
  for (const [q, name] of [["daily", "Daily item question"], ["question of the day", "Daily item question"],
    ["quiz", "Dota 2 item quiz"], ["dota 2 quiz", "Dota 2 item quiz"]]) {
    assert.ok(searchMatches([...others, ...rows], q).slice(0, 3).some(o => o.name === name), q);
  }
});

test("'X vs Y' takes the short names single items do, either order: the pair page, else both items", () => {
  const item = name => ({ name, kind: "Item", aliases: aliases[name] });
  const rows = [...["Assault Cuirass", "Butterfly", "Black King Bar", "Nullifier", "Desolator", "Monkey King Bar",
    "Shadow Shaman", "Storm Spirit", "Axe"].map(item),
    { name: "Black King Bar vs Nullifier", kind: "Page" }, { name: "Desolator vs Monkey King Bar", kind: "Page" }];
  const names = q => searchMatches(rows, q).map(o => o.name);
  assert.deepEqual(names("assault vs butterfly"), ["Assault Cuirass", "Butterfly"]);
  assert.deepEqual(names("butterfly vs. assault"), ["Butterfly", "Assault Cuirass"]);
  for (const q of ["bkb vs nullifier", "Nullifier VS bkb"]) assert.deepEqual(names(q), ["Black King Bar vs Nullifier"], q);
  for (const q of ["deso vs mkb", "mkb vs deso"]) assert.deepEqual(names(q), ["Desolator vs Monkey King Bar"], q);
  assert.deepEqual(names("ss vs axe"), ["Shadow Shaman", "Storm Spirit", "Axe"]);
  assert.deepEqual(names("bkb vs zzz"), []);
  const searchList = new Function(`/*${ranking}; return searchList;`)();
  const pages = rows.slice(-2).map(r => ({ ...r, li: {} }));
  assert.equal(searchList({ prepend() {} }, pages, "deso vs mkb", [...rows.slice(0, -2), ...pages]), 1);
});

test("/search/ list: matches come first in the page, in ranking order; an empty box restores the list", () => {
  const searchList = new Function(`/*${ranking}; return searchList;`)();
  const rows = ["Compare heroes", "Desolator vs Daedalus notes", "Glossary", "Desolator vs Daedalus"].map(name => ({ name, li: { name } }));
  let order = rows.map(r => r.li);
  const ul = { prepend: (...lis) => { order = [...lis, ...order.filter(li => !lis.includes(li))]; } };
  assert.equal(searchList(ul, rows, "desolator vs daedalus"), 2);
  assert.deepEqual(order.slice(0, 2).map(li => li.name), ["Desolator vs Daedalus", "Desolator vs Daedalus notes"]);
  assert.deepEqual(rows.map(r => r.li.hidden), [true, false, true, false]);
  assert.equal(searchList(ul, rows, "   "), 4);
  assert.deepEqual(order, rows.map(r => r.li));
});

test("a jump link's new history entry keeps the filter, sort and Show all of the last one", () => {
  const history = { state: null, replaceState(state) { this.state = state; } };
  const on = {};
  const listen = (type, fn) => { on[type] = fn; };
  new Function("document", "history", "addEventListener", between("jump state"))({ addEventListener: listen }, history, listen);
  const kept = { q: "anti", sort: { 0: [0, "asc"] }, all: [0] };
  history.state = kept;
  on.click();
  history.state = null;   // the browser's new entry for #avg
  on.hashchange();
  assert.deepEqual(history.state, kept);
});

test("a kept filter, sort or Show all holds the list unseen until the scripts have run; a first visit does not", () => {
  const boot = read("../site/sitekit/chrome.py").match(/^HOLD_BOOT = "(.*)"$/m)[1];
  for (const [state, held, path = "/tiers/", search = ""] of [[null, false], [{ q: "" }, false], [{ q: "an" }, true], [{ all: [0] }, true], [{ sort: {} }, true], [{ show: "1" }, true], [{ show: "" }, false],
    [null, true, "/items/", "?q=an"], [null, true, "/items/", "?show=1"], [null, true, "/items/", "?sort=wr:1"], [null, false, "/items/", "?from=x"],
    [null, false, "/compare/", "?q=an"], [null, false, "/draft/", "?sort=1"]]) {
    for (const release of ["DOMContentLoaded", "time limit"]) {
      const on = {}, classes = new Set();
      new Function("history", "document", "addEventListener", "setTimeout", "location", boot)({ state },
        { documentElement: { classList: { add: c => classes.add(c), remove: c => classes.delete(c) } } },
        (type, fn) => { on[type] = fn; }, fn => { on["time limit"] = fn; }, { pathname: path, search });
      assert.equal(classes.has("hold"), held);
      on[release]?.();
      assert.equal(classes.size, 0);
    }
  }
});

test("the hold also covers the tier list's section links, and Back or reload on /items/ and /tiers/ with nothing saved", () => {
  const rule = read("../site/static/fix.css").match(/^\.hold .*visibility: hidden; \}$/m)[0];
  for (const part of ['.hold .jump[aria-label="On this page"]', ".hold .tiers-picks"]) assert.ok(rule.includes(part), part);
  const boot = read("../site/sitekit/chrome.py").match(/^HOLD_BOOT = "(.*)"$/m)[1];
  for (const [type, path, held] of [["back_forward", "/items/", true], ["reload", "/items/", true], ["navigate", "/items/", false], ["reload", "/tiers/", true], ["reload", "/heroes/", false]]) {
    const classes = new Set();
    new Function("history", "document", "addEventListener", "setTimeout", "location", "performance", boot)({ state: null },
      { documentElement: { classList: { add: c => classes.add(c), remove: c => classes.delete(c) } } },
      () => {}, () => {}, { pathname: path, search: "" }, { getEntriesByType: () => [{ type }] });
    assert.equal(classes.has("hold"), held, `${type} ${path}`);
  }
});
