// Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const require = createRequire(import.meta.url);
const { usualItems, usualMinute, parseQuery, toQuery, toGame, pickHero } = require("../site/static/grade.js");
const { defaultRole } = require("../site/static/draft.js");
const { compareGame } = require("../site/static/report.js");
const { gradeCard, kicker } = require("../site/static/reportcard.js");

const D = {
  heroes: [[8, "Juggernaut", "juggernaut", ""], [14, "Pudge", "pudge", ""]],
  items: { blink: ["Blink", "", 2250], good: ["Good", "", 2300], noid: ["No id", "", 100] },
  item_all: { blink: [18, 9000], good: [20, 9000] },
  hero: { 8: { blink: [5, 800, 0, 0, 0, 15.4], good: [18, 900, 0, 0, 0, 16], noid: [1, 5000, 0, 0, 0, 3] } },
  vs: { good: { 14: [7, 300] }, blink: { 14: [-3, 50] } },
  vsAvg: {},
};
const R = {
  min_item_buys: 500, min_hero_buys: 100, small_hero_buys: 500, parts: {}, roles: { blink: "x", good: "x" },
  ids: { 1: "blink", 5: "good" }, curves: { item: {}, hero_item: {} }, pos_minutes: { "8:1:blink": [12.6, 300] },
};

test("usual items are the hero's most bought that can be graded, with the position's minute", () => {
  assert.deepEqual(usualItems(D, R, 8, ""), ["good", "blink"]);
  assert.deepEqual(usualItems({ ...D, roles: { 8: { 1: { i: { blink: [1, 50] } } } } }, R, 8, "1"), ["blink"]);
  assert.equal(usualMinute(D, R, 8, "1", "blink"), 13);
  assert.equal(usualMinute(D, R, 8, "2", "blink"), 15);
});

test("the form becomes the game report.js reads", () => {
  const s = { hero: 8, pos: "1", vs: [14], items: [{ key: "good", minute: 20 }, { key: "blink", minute: 14 }] };
  assert.deepEqual(toGame(s, R), { id: "typed", hero: 8, enemies: [14], position: 1, buys: [[1, 840], [5, 1200]] });
});

test("the address round trips", () => {
  const s = { hero: 8, pos: "1", vs: [14], items: [{ key: "blink", minute: 14 }, { key: "good", minute: 0 }] };
  const q = toQuery(s, D);
  assert.equal(q, "?hero=juggernaut&pos=1&vs=pudge&items=blink.14,good.0");
  assert.deepEqual(parseQuery(q, D, R), s);
});

test("bad address values are dropped", () => {
  const bad = parseQuery("?hero=<img src=x>&pos=9&vs=nobody,pudge&items=blink.14", D, R);
  assert.deepEqual(bad, { hero: null, pos: "", vs: [14], items: [] });
  const s = parseQuery("?hero=juggernaut&pos=1x&vs=juggernaut,pudge,pudge" +
    "&items=nope.3,noid.4,__proto__.5,constructor.5,blink.999,blink.-1,blink.1.5,good.7,good.9", D, R);
  assert.deepEqual(s, { hero: 8, pos: "", vs: [14], items: [{ key: "good", minute: 7 }] });
});

test("a typed-in game grades the same as that game from /api/games", () => {
  const real = { id: 1, hero: 8, enemies: [14], position: 1, won: true, start: 1766000000, duration: 2400, kda: [1, 2, 3], buys: [[5, 960], [1, 1140]] };
  const typed = toGame(parseQuery("?hero=juggernaut&pos=1&vs=pudge&items=blink.19,good.16", D, R), R);
  const card = g => gradeCard(D, R, compareGame(D, R, g));
  assert.deepEqual(card(typed), card(real));
  assert.equal(card(typed).grade, "B");
  assert.equal(kicker(typed), "Pos 1");
});

test("without enemies the card doesn't speak of them", () => {
  const card = gradeCard(D, R, compareGame(D, R, toGame(parseQuery("?hero=juggernaut&items=blink.19,good.16", D, R), R)));
  assert.ok(card.lines.length);
  assert.ok(card.lines.every(l => !l.text.includes("these heroes")));
});

test("a failed data load shows Try again, gives up the held room, and the button loads the data", async () => {
  let released = false, ok = false, focused = false, calls = 0;
  const lay = { classList: { remove: () => { released = true; } } };
  const attrs = new Set();
  const retry = { hidden: true, dataset: {}, setAttribute: a => attrs.add(a), removeAttribute: a => attrs.delete(a) };
  const els = { "#g-status": {}, "#g-result": { style: {} }, "#g-empty": { textContent: "Your grade shows here" }, "#g-retry": retry };
  // past the load the page wants a whole DOM: stop at the first thing it builds, after the error state is cleared
  const grade = { set hidden(v) { if (!v) throw new Error("loaded"); } };
  const document = { getElementById: () => ({}), querySelector: q => (q === "#grade" ? grade : els[q] ?? lay) };
  const location = { search: "?hero=juggernaut&items=blink.14" };
  let loaded;
  const window = {};
  runInNewContext(readFileSync(new URL("../site/static/grade.js", import.meta.url), "utf8"),
    { document, window, location, FRESH: {}, fetch: async () => { calls++; return { ok, json: async () => ({}) }; } });
  const settle = () => new Promise(done => setImmediate(done));
  await settle();
  assert.equal(els["#g-empty"].textContent, "The item data didn't load.");
  assert.equal(els["#g-result"].style.visibility, "visible");
  assert.equal(retry.hidden, false);
  assert.equal(released, true);
  const again = retry.onclick();
  retry.onclick();   // a second press while it loads does nothing
  assert.equal(els["#g-empty"].textContent, "Trying again…");
  await again;
  assert.equal(calls, 6);
  assert.equal(retry.hidden, false);
  assert.ok(!attrs.has("aria-disabled"));
  assert.equal(els["#g-empty"].textContent, "The item data didn't load.");
  ok = true;
  await assert.rejects(retry.onclick(), /loaded/);
  assert.equal(retry.hidden, true);
  assert.equal(els["#g-empty"].textContent, "Your grade shows here");
  assert.equal(location.search, "?hero=juggernaut&items=blink.14");
});

/* Just enough DOM to run the page: elements are made as they're asked for, selectors are #id .class tag [data-x="v"]. */
function page(search, net = { up: true }) {
  let focused = null;
  const node = (tag, id) => ({
    tag, id, className: "", children: [], parentNode: null, attrs: {}, dataset: {}, on: {}, hidden: false, textContent: "",
    classList: { remove() {}, toggle() {} }, style: {},
    append(...kids) { for (const k of kids) { if (typeof k === "object") { k.parentNode = this; this.children.push(k); } else this.textContent += k; } },
    replaceChildren(...kids) { this.children = []; this.append(...kids); },
    setAttribute(a, v) { this.attrs[a] = v; }, removeAttribute(a) { delete this.attrs[a]; },
    addEventListener(type, fn) { this.on[type] = fn; }, focus() { focused = this; },
    querySelector(q) { return find(this, q); },
  });
  const root = node("body"), add = (parent, tag, id) => { const x = node(tag, id); parent.append(x); return x; };
  const matches = (x, part) => [...part.matchAll(/([#.]?)([\w-]+)|\[data-([\w-]+)(?:="([^"]*)")?\]/g)].every(([, kind, name, data, value]) =>
    data ? value === undefined || x.dataset[data] === value
      : kind === "#" ? x.id === name : kind === "." ? x.className.split(" ").includes(name) : x.tag === name);
  const all = x => x.children.flatMap(c => [c, ...all(c)]);
  function find(from, q) {
    const [last, ...up] = q.split(" ").reverse();
    return all(from).find(x => {
      let p = x.parentNode;
      return matches(x, last) && up.every(part => { while (p && !matches(p, part)) p = p.parentNode; return p; });
    }) ?? null;
  }
  const ids = {};
  for (const id of ["status", "retry", "empty", "hero", "pos", "pos-note", "vs", "items-none", "items", "more", "bought-box", "bought",
    "example", "eg", "clear", "share", "share-status", "url", "card", "jump", "result", "said", "q", "r", "vq", "vr"])
    ids[id] = add(root, "div", `g-${id}`);
  add(ids.more, "div");
  add(ids.card, "div").dataset["report-games"] = "";
  ids.grade = add(root, "div", "grade");
  ids.retry.hidden = true;   // as in the built page
  const document = { getElementById: () => ({}), createElement: tag => node(tag),
    querySelector: q => find(root, q) ?? (q === ".gr-lay" ? root : null) };
  const location = { search, pathname: "/grade/", href: "" };
  const window = {
    dotawpaCompare: (D, R, game) => ({ game, compared: game.buys.map(([id]) => ({ key: R.ids[id] })) }),
    dotawpaCard: () => { const b = node("span"); b.className = "rc-grade"; b.textContent = "B"; find(ids.card, "div").append(b); },
  };
  const history = { replaceState: (a, b, url) => { location.search = url.slice(url.indexOf("?")); } };
  const combos = {};
  runInNewContext(readFileSync(new URL("../site/static/grade.js", import.meta.url), "utf8"), {
    document, window, location, history, URLSearchParams, FRESH: {}, combo(input, list, o) { combos[input.id] = o; }, heroRow() {}, copyLink() {}, defaultRole: () => null,   // from draft.js, loaded before grade.js
    fetch: async url => ({ ok: net.up, json: async () => (url.includes("roles") ? {} : url.includes("report") ? R : D) }),
  });
  return {
    ids, location, combos, focused: () => focused,
    ready: () => new Promise(done => setImmediate(done)),
    row: n => ({ input: find(ids.bought.children[n], "input"), remove: find(ids.bought.children[n], ".g-remove"),
      error: find(ids.bought.children[n], ".g-err") }),
    type(input, value) { input.value = value; input.on.input(); input.on.blur?.(); },
  };
}

test("a retry that works puts focus on the form's first button, not on nothing", async () => {
  const net = { up: false }, p = page("", net);
  await p.ready();
  assert.equal(p.ids.retry.hidden, false);
  p.ids.retry.focus();
  net.up = true;
  await p.ids.retry.onclick();
  assert.equal(p.ids.retry.hidden, true);
  assert.ok(p.focused() === p.ids.example);
});

test("a minute out of range or empty is said by the box and its item isn't graded or shared", async () => {
  const p = page("?hero=juggernaut&items=blink.14,good.16");
  await p.ready();
  const { input, error } = p.row(0);
  for (const keys of [["5", "50", "500"], ["1", "12", "121"], [""]]) {
    for (const value of keys) { input.value = value; input.on.input(); }
    input.on.blur?.();
    assert.equal(input.value, keys.at(-1));
    assert.equal(error.hidden, false);
    assert.equal(error.textContent, "Use a minute from 0 to 120");
    assert.equal(input.attrs["aria-invalid"], "true");
    assert.equal(input.attrs["aria-describedby"], error.id);
    assert.equal(p.location.search, "?hero=juggernaut&items=good.16");
    assert.equal(p.ids.said.textContent, "Grade B, 1 item judged");
  }
  for (const value of ["0", "12", "120"]) {
    p.type(input, value);
    assert.equal(error.hidden, true);
    assert.ok(!("aria-invalid" in input.attrs) && !("aria-describedby" in input.attrs));
    assert.equal(p.location.search, `?hero=juggernaut&items=blink.${value},good.16`);
  }
});

test("removing an item moves focus to the next x, else the previous one, else the item list", async () => {
  const p = page("?hero=juggernaut&items=blink.14,good.16");
  await p.ready();
  p.row(0).remove.on.click();
  assert.equal(p.focused(), p.row(0).remove);
  const q = page("?hero=juggernaut&items=blink.14,good.16");
  await q.ready();
  q.row(1).remove.on.click();
  assert.equal(q.focused(), q.row(0).remove);
  q.row(0).remove.on.click();
  assert.equal(q.focused(), q.ids.items.children[0]);
});

test("only one short line is announced, not the whole card", async () => {
  const html = readFileSync(new URL("../site/build_site.py", import.meta.url), "utf8");
  assert.match(html, /<div id="g-result">\n<p class="sr-only" id="g-said" aria-live="polite"><\/p>/);
  const p = page("?hero=juggernaut&items=blink.14,good.16");
  await p.ready();
  assert.equal(p.ids.said.textContent, "Grade B, 2 items judged");
});

test("an empty form shows the example, marked and not announced; a hero replaces it and Clear brings it back", async () => {
  const p = page("");
  await p.ready();
  const shown = example => {
    assert.equal(p.ids.card.hidden, false);
    assert.equal(p.ids.eg.hidden, !example);
    assert.equal(p.ids.card.attrs["aria-label"], example ? "Example grade, not your game" : undefined);
    assert.equal(p.ids.said.textContent, example ? "" : "Grade B, 2 items judged");
  };
  shown(true);
  assert.equal(p.ids.jump.hidden, true);
  assert.ok(!p.location.search.includes("hero"));
  p.ids.example.on.click();
  shown(false);
  p.ids.clear.on.click();
  shown(true);
});

test("the hero boxes name an already picked hero apart from an unknown name", async () => {
  const p = page("");
  await p.ready();
  p.ids.example.on.click();
  const hero = D.heroes.find(h => String(h[0]) === String(p.combos["g-q"].picked()[0]?.id));
  assert.ok(hero, "the example's hero is listed as picked");
  for (const box of ["g-q", "g-vq"]) {
    const { empty, pickedAs, picked } = p.combos[box];
    assert.deepEqual([empty, pickedAs, picked()[0].name], ["No hero by that name", "picked", hero[1]]);
  }
});

test("picking a hero preselects its usual position, but keeps one the visitor or a link chose", () => {
  const data = { ...D, roles: { 8: { 1: { g: 900 }, 3: { g: 50 } } } };
  const s = { hero: null, pos: "", vs: [], items: [] };
  assert.equal(pickHero(s, data, 8, false, defaultRole).pos, "1");
  assert.equal(pickHero({ ...s, pos: "4" }, data, 8, true, defaultRole).pos, "4");
  assert.equal(pickHero(s, data, 8, true, defaultRole).pos, "");     // switched off by hand
  assert.equal(pickHero({ ...s, pos: "1" }, data, 14, false, defaultRole).pos, "");   // no role split for this hero
  assert.equal(parseQuery("?hero=juggernaut&pos=3", data, R).pos, "3");
});
