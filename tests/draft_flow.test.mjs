// The draft page run for real against a tiny fake DOM: remembered picks, the ?vs= chip, the limit box
// and the one guide box. Run: node --test tests/draft_flow.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const { loadLast } = createRequire(import.meta.url)("../site/static/draft.js");
const SRC = readFileSync(new URL("../site/static/draft.js", import.meta.url), "utf8");

test("loadLast: junk, a removed hero or a bad role never get through", () => {
  const H = new Map([[2, "axe"]]);
  for (const raw of [null, "", "{", "null", "7", '{"h":999,"p":"3"}', '{"h":"2"}']) assert.equal(loadLast(raw, H), null, String(raw));
  assert.deepEqual(loadLast('{"h":2,"p":"3"}', H), { hero: "axe", pos: "3" });
  assert.deepEqual(loadLast('{"h":2,"p":"9"}', H), { hero: "axe", pos: null });
});

class Node {
  constructor(tag = "div") { Object.assign(this, { tag, kids: [], parentNode: null, hidden: false, dataset: {}, style: {}, attrs: {}, on: {}, className: "", text: "" }); }
  get classList() {
    const set = () => new Set(this.className.split(" ").filter(Boolean));
    const put = s => { this.className = [...s].join(" "); };
    return { add: c => put(set().add(c)), remove: c => { const s = set(); s.delete(c); put(s); }, toggle: (c, on) => (on ? this.classList.add(c) : this.classList.remove(c)) };
  }
  adopt(k) { if (typeof k === "string") { const t = new Node("#"); t.text = k; k = t; } k.remove(); k.parentNode = this; return k; }
  append(...k) { for (const x of k) this.kids.push(this.adopt(x)); }
  prepend(k) { this.kids.unshift(this.adopt(k)); }
  before(k) { k = this.parentNode.adopt(k); this.parentNode.kids.splice(this.parentNode.kids.indexOf(this), 0, k); }
  remove() { if (this.contains(Node.active)) Node.active = null; const p = this.parentNode; if (p) p.kids.splice(p.kids.indexOf(this), 1); this.parentNode = null; }
  replaceChildren(...k) { for (const x of [...this.kids]) x.remove(); this.text = ""; this.append(...k); }
  set innerHTML(v) { this.replaceChildren(); }
  set textContent(v) { this.replaceChildren(); this.text = String(v); }
  get textContent() { return this.text + this.kids.map(k => k.textContent).join(""); }
  get firstChild() { return this.kids[0]; }
  get childElementCount() { return this.kids.length; }
  get isConnected() { return !!this.parentNode; }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(type, f) { (this.on[type] ||= []).push(f); }
  async click() { for (const f of this.on.click || []) await f({ detail: 1 }); if (this.onclick) this.onclick({ detail: 1 }); }
  contains(n) { return !!n && (n === this || this.all().includes(n)); }
  closest() { return null; } focus() { Node.active = this; } select() {} scrollIntoView() { this.scrolled = true; }
  getBoundingClientRect() { return { bottom: 0 }; }
  all() { return this.kids.flatMap(k => [k, ...k.all()]); }
  matches(sel) { return sel[0] === "[" ? sel.slice(1, -1) in this.attrs : sel[0] === "#" ? this.id === sel.slice(1) : sel[0] === "." ? this.className.split(" ").includes(sel.slice(1)) : this.tag === sel; }
  querySelectorAll(sel) {
    const parts = sel.split(" ");
    const up = (n, i) => i < 0 || (!!n && (n.matches(parts[i]) ? up(n.parentNode, i - 1) : up(n.parentNode, i)));
    return this.all().filter(n => n.matches(parts.at(-1).split("[")[0] || parts.at(-1)) && up(n.parentNode, parts.length - 2));
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

const DATA = {
  heroes: [[8, "Juggernaut", "juggernaut", "/j.png"], [2, "Axe", "axe", "/a.png"]],
  items: { bkb: ["Black King Bar", "b.png"], blink: ["Blink Dagger", "d.png"] },
  hero: { 8: { bkb: [10, 400, 0, 0, 0, 20], blink: [20, 150, 0, 0, 0, 12] } },
  vs: {},
};

// The generator's own /draft/ markup, so the test cannot drift from the page. {...} are Python fields.
const BUILD = readFileSync(new URL("../site/build_site.py", import.meta.url), "utf8");
function page() {
  const from = BUILD.indexOf('<div class="draft-lay">');
  let html = BUILD.slice(from, BUILD.indexOf("{ad('draft-bottom')}", from))
    .replace("{draft_example(d, roles, d_all)}", '<aside class="draft-eg"></aside>').replace("{free}", "3").replace("{role_buttons}", [..."12345"].map(p => `<button data-pos="${p}"></button>`).join(""))
    .replace(/<script>.*?<\/script>/s, "");
  while (/\{[^{}]*\}/.test(html)) html = html.replace(/\{[^{}]*\}/g, "");
  const body = new Node("body"), open = [body];
  for (const [, close, tag, attrs, text] of html.matchAll(/<(\/?)([a-z0-9]+)([^>]*)>|([^<]+)/g)) {
    if (text) { if (text.trim()) open.at(-1).append(text); continue; }
    if (close) { if (open.at(-1).tag === tag) open.pop(); continue; }
    const n = new Node(tag);
    for (const [, k, v = ""] of attrs.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
      n.attrs[k] = v;
      if (k === "id") n.id = v;
      if (k === "class") n.className = v;
      if (k === "hidden") n.hidden = true;
      if (k.startsWith("data-")) n.dataset[k.slice(5)] = v;
    }
    open.at(-1).append(n);
    if (tag !== "input" && tag !== "img") open.push(n);
  }
  return body;
}

async function open(search, { store = {}, blocked = false, session = {}, split = null, data = DATA, ing = null, nav = "navigate", founder = false, search: matches } = {}) {
  const body = page();
  const lay = body.querySelector(".draft-lay"), roles = body.querySelector("#roles");
  lay.className = "draft-lay loading full";   // what the inline script does for a full link

  const url = { search, pathname: "/draft/", origin: "https://x", href: `https://x/draft/${search}` };
  const storage = s => ({ getItem: k => s[k] ?? null, setItem: (k, v) => { s[k] = String(v); }, removeItem: k => { delete s[k]; } });
  const locked = () => { throw new Error("blocked"); };
  const guides = [], combos = {};
  const ctx = {
    console, URLSearchParams, AbortSignal, setTimeout, navigator: {}, location: url,
    history: { replaceState: (_, __, to) => { url.search = to.startsWith("?") ? to : ""; } },
    document: { referrer: "", cookie: founder ? "wpa_hint=1" : "", body, visibilityState: "visible", getElementById: id => body.querySelector(`#${id}`),
      querySelector: s => body.querySelector(s), querySelectorAll: s => body.querySelectorAll(s), createElement: t => new Node(t), addEventListener() {}, get activeElement() { return Node.active; } },
    localStorage: blocked ? { getItem: locked, setItem: locked, removeItem: locked } : storage(store),
    sessionStorage: storage(session),
    performance: { getEntriesByType: () => [{ type: nav }] },
    matchMedia: q => ({ matches: q.includes("max-width") }), scrollY: 0, innerHeight: 667,
    addEventListener() {}, MutationObserver: class { observe() {} },
    combo: (input, list, o) => { combos[input.id] = o; }, heroRow() {}, searchMatches: matches,
    fetch: async u => {
      if (u === "/api/me") return { ok: true, json: async () => ({ signedIn: true, user: { plan: "premium" } }) };
      const extra = u === "/data/draft-roles.json" ? split : u === "/data/ingame/8.json" ? ing : null;
      return extra ? { ok: true, json: async () => extra } : { ok: u === "/data/draft.json", json: async () => ({ ...data }) };
    },
  };
  ctx.window = ctx;
  ctx.dotawpaGuide = ({ out }) => { const b = new Node("div"); b.className = "dg"; out.append(b); guides.push(b); };
  vm.runInNewContext(SRC, ctx);
  await new Promise(r => setTimeout(r, 10));
  const $ = s => body.querySelector(s);
  return { $, body, url, store, guides, combos, lay, focused: () => Node.active,
    built: () => !!$("#out").childElementCount, pos: () => roles.kids.find(b => b.attrs["aria-pressed"] === "true")?.dataset.pos,
    button: text => body.all().find(n => n.tag === "button" && n.textContent === text) };
}
const LAST = { "dwpa-draft-last": '{"h":8,"p":"3"}' };
const spent = () => JSON.stringify({ d: new Date().toISOString().slice(0, 10), n: 3, k: "other" });

test("a shared ?hero=&vs= link on the built page's markup doesn't crash", async () => {
  const p = await open("?hero=juggernaut&vs=axe");
  assert.match(p.$("#draft").kids[0].textContent, /^Against: 1 of 5Axe×/);
});

test("?vs= puts the enemy first as an Against chip that can be removed", async () => {
  const p = await open("?vs=axe");
  const first = p.$("#draft").kids[0];
  assert.match(first.textContent, /^Against: 1 of 5Axe×/);
  await first.querySelector(".x").click();
  assert.equal(p.$("#enemies").childElementCount, 0);
  assert.match((await open("")).$("#draft").kids[0].textContent, /^(?!Against)/);
});

test("last hero and role are prefilled with a Change button, and nothing is built or spent", async () => {
  const p = await open("?vs=axe", { store: { ...LAST } });
  assert.match(p.$("#mine").textContent, /Juggernaut.*Change/);
  assert.equal(p.pos(), "3");
  assert.equal(p.built(), false);
  assert.equal(p.store["dwpa-draft-uses"], undefined);
  assert.equal(p.url.search, "?vs=axe");   // so reopening the address cannot count as a full link
  await p.button("Change").click();
  assert.equal(p.$("#mine").childElementCount, 0);
});

test("a remembered role is not posManual: a ?pos= link with a prefilled hero doesn't build", async () => {
  const p = await open("?pos=3&vs=axe", { store: { ...LAST } });
  assert.equal(p.built(), false);
  assert.equal(p.store["dwpa-draft-uses"], undefined);
});

test("a prefilled hero with a game in this tab is not restored by itself", async () => {
  const uses = JSON.stringify({ d: new Date().toISOString().slice(0, 10), n: 1, k: "8" });
  const p = await open("", { store: { ...LAST, "dwpa-draft-uses": uses }, session: { "dwpa-draft-game": '{"picks":"8","bought":["bkb"]}' } });
  assert.equal(p.built(), false);
});

test("your own hero removed with its x or Clear stays removed after a reload", async () => {
  for (const search of ["?vs=axe", "?hero=juggernaut&pos=3&vs=axe"])
    for (const remove of ["#mine .x", "#clear"]) {
      const p = await open(search, { store: { ...LAST } });
      await p.$(remove).click();
      const q = await open(p.url.search, { store: p.store });
      assert.equal(q.$("#mine").childElementCount, 0, `${search} ${remove}`);
    }
});

test("the address wins over memory, and picks are saved on use", async () => {
  const p = await open("?hero=axe&pos=4", { store: { ...LAST } });
  assert.match(p.$("#mine").textContent, /^Axe×$/);
  assert.equal(p.pos(), "4");
  const q = await open("", { store: {} });
  q.combos["q-mine"].choose({ id: 8, name: "Juggernaut", slug: "juggernaut", img: "/j.png" });
  assert.equal(JSON.parse(q.store["dwpa-draft-last"]).h, 8);
});

test("corrupt, removed-hero and blocked storage are all ignored", async () => {
  for (const opts of [{ store: { "dwpa-draft-last": "{oops" } }, { store: { "dwpa-draft-last": '{"h":999,"p":"3"}' } }, { blocked: true }]) {
    const p = await open("?vs=axe", opts);
    assert.equal(p.$("#mine").childElementCount, 0);
    assert.equal(p.built(), false);
    p.combos["q-mine"].choose({ id: 8, name: "Juggernaut", slug: "juggernaut", img: "/j.png" });
  }
});

test("a full link with no free builds left shows the limit box at once", async () => {
  const p = await open("?hero=juggernaut&pos=1&vs=axe", { store: { "dwpa-draft-uses": spent() } });
  assert.equal(p.$("#limit").hidden, false);
  assert.equal(p.built(), false);
  assert.equal(p.$("#limit").scrolled, true);
  assert.equal((await open("?vs=axe", { store: { "dwpa-draft-uses": spent() } })).$("#limit").hidden, true);
});

test("the guide box sits under the details fold and three redraws leave one", async () => {
  const p = await open("?hero=juggernaut&pos=1&vs=axe");
  assert.equal(p.built(), true);
  const kids = () => p.$("#out").kids.map(k => k.className);
  const inBox = new Node("summary");
  p.$(".dg").append(inBox);
  for (let i = 0; i < 3; i++) {
    inBox.focus();
    await p.$(".clock").kids.at(-1).click();
    assert.equal(Node.active, inBox);
  }
  assert.equal(p.$("#out").querySelectorAll(".dg").length, 1);
  assert.equal(p.guides.length, 1);
  assert.match(p.$(".clock").textContent, /Minute \d+/);   // the clicks did redraw
  assert.equal(kids().indexOf("dg-slot"), kids().indexOf("xp") + 2);   // fold, announcer, guide
});

const GUIDE = readFileSync(new URL("../site/static/guide.js", import.meta.url), "utf8");

/** guide.js drawing one box into the fake DOM. */
function guideBox(premium, positions = { all: { games: 900 } }) {
  const ctx = {
    URLSearchParams, setTimeout, clearTimeout,
    document: { getElementById: () => null, createElement: t => new Node(t), body: new Node("body") },
    fetch: async () => ({ ok: true, json: async () => ({ positions }) }),
  };
  ctx.window = ctx;
  vm.runInNewContext(GUIDE, ctx);
  return async pos => {
    const out = new Node("div");
    await ctx.dotawpaGuide({ hero: { id: 8, name: "Juggernaut", slug: "juggernaut" }, enemies: [{ id: 2, name: "Axe" }], pos, premium, out });
    return out;
  };
}

test("guide box: founders download the lineup build, free players get the founders link", async () => {
  const free = await guideBox(false)(), founder = await guideBox(true)();
  assert.equal(free.querySelector(".dg-lock").href, "/premium/");
  assert.match(free.querySelector(".dg-note").textContent, /Founders also get/);
  assert.equal(founder.querySelector(".dg-lock"), null);
  assert.match(founder.querySelector("button").textContent, /^Download this build vs this enemy$/);
  assert.equal(founder.querySelector(".dg-note").textContent, "");
});

test("guide box: the all-roles note follows the chosen role, for founders too", async () => {
  for (const premium of [false, true]) {
    const out = await guideBox(premium, { all: { games: 900 }, 1: { games: 1 } })("3");
    const note = () => out.querySelector(".dg-note").textContent, select = out.querySelector("select");
    const choose = v => { select.value = v; for (const f of select.on.change) f(); };
    choose("all");   // the fake select has no first option picked by itself
    assert.match(note(), /^No guide file for Pos 3 yet/);
    choose("1");
    assert.doesNotMatch(note(), /No guide file/);
    choose("all");
    assert.match(note(), /^No guide file for Pos 3 yet/);
    assert.match(out.querySelectorAll("option")[1].textContent, /1 game$/);
  }
});

test("guide box: how to install starts closed and stays open across a new build", async () => {
  const draw = guideBox(false), first = (await draw()).querySelector("details");
  assert.equal(first.open, false);
  first.open = true;
  for (const f of first.on.toggle) f();
  assert.equal((await draw()).querySelector("details").open, true);
});

test("full cards and the method sit in closed folds, the guide and the caveat outside them", async () => {
  const p = await open("?hero=juggernaut&pos=1&vs=axe", { split: { all: { 8: { g: 100, i: { bkb: 90 } } } } });
  assert.deepEqual(p.$(".build").kids.slice(0, 4).map(k => (k.tag === "h3" ? k.textContent : k.className)), ["What players usually buy on Juggernaut", "recs", "Best additions against them", "recs"]);
  const out = p.$("#out").kids, [show, how] = out.filter(k => k.tag === "details" && k.className === "xp");
  assert.deepEqual([show.kids[0].textContent, how.kids[0].textContent], ["Show details", "How we score this"]);
  assert.ok(!show.open && !how.open);
  assert.ok(show.kids.includes(p.$(".build")));
  assert.match(how.textContent, /Score = win chance the item adds/);
  assert.ok(out.some(k => k.textContent === "Not cause and effect."));
  assert.equal(out.filter(k => k.className === "dg-slot").length, 1);
});

const ITEMS = { a: ["Aaa", "a.png"], b: ["Bbb", "b.png"], c: ["Ccc", "c.png"], d: ["Ddd", "d.png"] };
const four = rows => ({ ...DATA, items: ITEMS, hero: { 8: rows } });
const FOUR = four({ a: [40, 400, 0, 0, 0, 22], b: [30, 400, 0, 0, 0, 12], c: [20, 400, 0, 0, 0, 0], d: [10, 400, 0, 0, 0, 30] });
const LINK = "?hero=juggernaut&pos=1&vs=axe";
const strip = p => p.$(".answer").querySelectorAll("button").map(b => b.textContent);
const listed = p => p.$(".build").querySelectorAll(".got b").map(b => b.textContent);

test("answer strip: the top three of the list in the list's order, and a tap goes to the row", async () => {
  const p = await open(LINK, { data: FOUR });
  assert.equal(p.$("#out").kids[0].textContent, "Juggernaut carry against Axe");
  assert.equal(p.$(".foe-names").textContent, " against Axe");
  assert.deepEqual(strip(p), ["Aaa ~22 min · 400 buys+4.0%", "Bbb ~12 min · 400 buys+3.0%", "Ccc 400 buys+2.0%"]);
  assert.deepEqual(listed(p), ["Aaa", "Bbb", "Ccc", "Ddd"]);
  await p.$(".answer").querySelectorAll("button")[1].click();
  const row = p.$(".build").querySelectorAll(".rec")[1];
  assert.equal(Node.active, row);
  assert.equal(row.scrolled, true);
});

test("usually bought first: said under a list with no core items, until a game minute is set", async () => {
  const p = await open(LINK, { data: FOUR });
  assert.match(p.$("#out").textContent, /Usually bought first: Bbb, around 12 min\./);
  await p.$(".clock").kids.at(-1).click();
  assert.doesNotMatch(p.$("#out").textContent, /Usually bought first/);
  const core = await open(LINK, { data: FOUR, split: { all: { 8: { g: 100, i: { d: 90 } } } } });
  assert.match(core.$("#out").textContent, /What players usually buy/);
  assert.doesNotMatch(core.$("#out").textContent, /Usually bought first/);   // a core list is already in buying order
});

test("answer strip: Behind re-ranks the strip and the list together, and the folded panel shows the choice", async () => {
  const ing = { all: { a: [40, { behind: [500, -10] }], d: [10, { behind: [500, 90] }] } };
  const p = await open(LINK, { data: FOUR, ing });
  await p.$(".states").kids[0].click();
  await new Promise(r => setTimeout(r, 10));
  assert.deepEqual(listed(p).slice(0, 3), ["Ddd", "Bbb", "Ccc"]);
  assert.deepEqual(strip(p).map(t => t.slice(0, 3)), ["Ddd", "Bbb", "Ccc"]);
  assert.match(p.$(".play").kids[0].textContent, /^Playing nowBehind$/);
});

test("answer strip: fewer than three, or none clearly good, is said plainly with no filler", async () => {
  const one = await open(LINK, { data: four({ a: [40, 400, 0, 0, 0, 22], b: [30, 40, 0, 0, 0, 12], c: [-20, 400, 0, 0, 0, 0] }) });
  assert.equal(strip(one).length, 1);
  assert.match(one.$(".answer").textContent, /Only 1 item clearly helps against this lineup\./);
  const none = await open(LINK, { data: four({ a: [-4, 400, 0, 0, 0, 22] }) });
  assert.equal(strip(none).length, 0);
  assert.equal(none.$(".answer").textContent, "No item clearly helps against this lineup. The full list is under Show details.");
});

// The fourth view: three free ones used, a new lineup in the address.
const FOURTH = { store: { "dwpa-draft-uses": spent() }, data: { ...DATA, pairs: ["axe-vs-juggernaut"] } };
test("at the limit the hero, role and enemy stay, with a locked panel and no ranking", async () => {
  for (const nav of ["navigate", "reload", "back_forward"]) {
    const p = await open(LINK, { ...FOURTH, nav });
    assert.equal(p.$("#limit-h").textContent, "Juggernaut vs Axe", nav);
    assert.match(p.$("#mine").textContent + p.$("#enemies").textContent, /Juggernaut.*Axe/);
    assert.equal(p.pos(), "1");
    assert.equal(p.url.search, LINK);
    assert.equal(p.built(), false);
    assert.doesNotMatch(p.body.textContent, /Black King Bar|Blink Dagger/);
    assert.match(p.$("#limit-what").textContent, /^You've used today's 3 free uses, so the lineup in this link is locked: 2 items ranked for Juggernaut carry against this lineup/);
    assert.equal(p.focused(), p.$("#limit-h"), nav);
    assert.equal(p.$("#limit-h").attrs["aria-describedby"], "limit-what limit-back");
    assert.match(p.$("#limit-back").textContent, /3 free uses come back at \d\d:\d\d your time/);
    assert.deepEqual(p.$("#limit-free").querySelectorAll("a").map(a => a.href), ["/heroes/juggernaut/", "/compare/axe-vs-juggernaut/"]);
  }
});

test("at the limit the example shows only after its button, and Recommend keeps the locked panel", async () => {
  const p = await open(LINK, FOURTH), eg = p.$(".draft-eg");
  await p.$("#go").click();
  assert.equal(eg.hidden, true);
  assert.equal(p.$("#limit").hidden, false);
  assert.equal(p.built(), false);
  await p.$("#limit-eg").click();
  assert.equal(eg.hidden, false);
});

test("a founder has no limit", async () => {
  const p = await open(LINK, { ...FOURTH, founder: true });
  assert.equal(p.built(), true);
  assert.equal(p.$("#limit").hidden, true);
  assert.match(p.$("#quota").textContent, /unlimited/);
});

test("the free quota line links Founders to /premium/, at the limit too", async () => {
  for (const state of [{ uses: 0 }, FOURTH]) {
    const p = await open(LINK, state);
    const a = p.$("#quota a");
    assert.equal(a.textContent, " Founders: unlimited");
    assert.equal(a.href, "/premium/");
    assert.match(p.$("#quota").textContent, state === FOURTH ? /^No free uses left today/ : /^2 of 3 free uses left today/);   // this build spent one
  }
});

const SITE_JS = readFileSync(new URL("../site/static/site.js", import.meta.url), "utf8");
const searchMatches = new Function(`/*${SITE_JS.split("/* search ranking")[1].split("/* end search ranking */")[0]}; return searchMatches;`)();
const ALIASES = JSON.parse(readFileSync(new URL("../site/search_aliases.json", import.meta.url), "utf8"));

test("hero pickers put the nicknamed hero first and never offer a picked one", async () => {
  const names = ["Ancient Apparition", "Shadow Shaman", "Skywrath Mage", "Wraith King", "Shadow Fiend", "Queen of Pain",
    "Keeper of the Light", "Monkey King", "Anti-Mage", "Phantom Assassin", "Windranger"];
  const heroes = names.map((name, i) => [i + 1, name, `h${i}`, "/h.png", ALIASES[name] || []]);
  const p = await open("", { data: { ...DATA, heroes }, search: searchMatches });
  const want = { sf: "Shadow Fiend", qop: "Queen of Pain", wk: "Wraith King", kotl: "Keeper of the Light", mk: "Monkey King",
    am: "Anti-Mage", pa: "Phantom Assassin", wr: "Windranger" };
  for (const box of ["q-mine", "q-enemy"]) for (const [q, name] of Object.entries(want))
    assert.equal(p.combos[box].options(q)[0].name, name, `${box} ${q}`);
  p.combos["q-enemy"].choose(p.combos["q-enemy"].options("pa")[0]);
  for (const box of ["q-mine", "q-enemy"]) assert.ok(!p.combos[box].options("pa").some(h => h.name === "Phantom Assassin"), box);
  for (const box of ["q-mine", "q-enemy"]) assert.equal(p.combos[box].picked().map(h => h.name).join(), "Phantom Assassin", box);
  for (const box of ["q-mine", "q-enemy"]) assert.equal(p.combos[box].empty, "No hero by that name", box);   // a picked one has its own text
});

test("the example hides once any own hero or enemy is picked", async () => {
  const p = await open(""), eg = p.$(".draft-eg");
  assert.equal(eg.hidden, false);
  p.combos["q-enemy"].choose({ id: 2, name: "Axe", slug: "axe", img: "/a.png" });
  assert.equal(eg.hidden, true);
  assert.equal((await open("?hero=juggernaut")).$(".draft-eg").hidden, true);
});

test("answer box: the core build comes first, with the buys behind it", async () => {
  const p = await open(LINK, { data: FOUR, split: { all: { 8: { g: 100, i: { a: 90 } } } } });
  const answer = p.$(".answer");
  assert.equal(answer.kids[0].textContent, "What players usually buy");
  assert.equal(answer.kids[1].textContent, "The number is for this matchup.");
  assert.match(answer.querySelector("ol").textContent, /[\d,]+ buys/);
});

test("a disabled Recommend button says what is missing", async () => {
  const why = async search => { const p = await open(search); return p.$("#go-why").hidden ? "" : p.$("#go-why").textContent; };
  assert.equal(await why(""), "Pick your hero and role first.");
  assert.equal(await why("?pos=1"), "Pick your hero first.");
  assert.equal(await why("?hero=juggernaut"), "Pick your role first.");
  assert.equal(await why("?hero=juggernaut&pos=1"), "");
});

test("a role that filled itself in says it is the hero's most played one", async () => {
  const split = { roles: { 8: { 1: { g: 900, i: {} }, 3: { g: 500, i: {} } } } };
  assert.match((await open("?hero=juggernaut", { split })).$("#role-note").textContent, /It is Juggernaut's most played role\./);
  assert.doesNotMatch((await open("?hero=juggernaut&pos=3", { split })).$("#role-note").textContent, /most played/);
});

test("the grade-your-items line shows under a result only", async () => {
  const p = await open("?hero=juggernaut&pos=1&vs=axe");
  const link = () => p.$("#out").querySelectorAll("a").filter(a => a.href === "/me/");
  assert.equal(link().length, 1);
  assert.equal(link()[0].textContent, "After the game, grade your items");
  const none = await open("?vs=axe");
  assert.equal(none.$("#out").childElementCount, 0);
});

const THREE = { ...DATA, heroes: [...DATA.heroes, [3, "Bane", "bane", "/n.png"]] };
const A = "?hero=juggernaut&pos=1&vs=axe", B = "?hero=juggernaut&pos=1&vs=bane";
const today = new Date().toISOString().slice(0, 10);
const usage = store => JSON.parse(store["dwpa-draft-uses"]);
const visit = (search, store) => open(search, { store, data: THREE });

test("A, B, then A again costs two free builds", async () => {
  const store = {};
  for (const search of [A, B, A]) assert.equal((await visit(search, store)).built(), true, search);
  assert.equal(usage(store).n, 2);
});

test("a lineup built earlier today still builds with no free builds left", async () => {
  const store = {};
  for (const search of [A, B, "?hero=juggernaut&pos=1&vs=axe,bane", A]) assert.equal((await visit(search, store)).built(), true, search);
  assert.equal(usage(store).n, 3);
});

test("the old saved shape, one lineup as a string, still counts as a repeat", async () => {
  const store = { "dwpa-draft-uses": JSON.stringify({ d: today, n: 3, k: "8,2" }) };
  const p = await visit(A, store);
  assert.equal(p.built(), true);
  assert.equal(usage(store).n, 3);
});

test("junk in the saved lineups or count neither repeats nor throws", async () => {
  for (const k of [7, { "8,2": 1 }, null]) {
    const store = { "dwpa-draft-uses": JSON.stringify({ d: today, n: 1, k }) };
    assert.equal((await visit(A, store)).built(), true, JSON.stringify(k));
    assert.equal(usage(store).n, 2, JSON.stringify(k));
  }
  for (const n of ["2", -5, 1.5, null, {}]) {
    const store = { "dwpa-draft-uses": JSON.stringify({ d: today, n }) };
    assert.equal((await visit(A, store)).built(), true, JSON.stringify(n));
    assert.equal(usage(store).n, 1, JSON.stringify(n));
  }
});
