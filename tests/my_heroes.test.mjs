// "Only my heroes" on /counter/ (site/static/site.js). Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const SITE_JS = readFileSync(new URL("../site/static/site.js", import.meta.url), "utf8");
const COUNTER_JS = readFileSync(new URL("../site/static/counter.js", import.meta.url), "utf8");
const CODE = SITE_JS.slice(SITE_JS.indexOf("/* clear first */"), SITE_JS.indexOf("/* A long list starts short")) + COUNTER_JS.slice(COUNTER_JS.indexOf("/* Counter heroes:"));

// Just enough of the DOM for the counter form.
function node(tag, more = {}) {
  const on = {};
  return {
    tag, children: [], dataset: {}, hidden: false, value: "", checked: false, text: "",
    get textContent() { return this.text + this.children.map(c => (typeof c === "string" ? c : c.textContent)).join(" "); },
    set textContent(v) { this.text = String(v); this.children = []; },
    get firstChild() { return this.children[0]; },
    append(...c) { this.children.push(...c); },
    replaceChildren(...c) { this.text = ""; this.children = c; },
    setAttribute() {}, focus() {},
    addEventListener(type, fn) { on[type] = fn; },
    fire(type) { on[type]?.({ preventDefault() {} }); },
    ...more,
  };
}

// [name, slug, games, win rate, low, high]; "4" has too few games overall, "5" has too few against hero 9.
const HERO = (name, wr) => [name, name.toLowerCase(), wr == null ? 40 : 5000, wr, wr, wr];
const DATA = {
  min: 100,
  heroes: { 1: HERO("Axe", 50), 2: HERO("Bane", 50), 3: HERO("Lich", 50), 4: HERO("Lion", null), 5: HERO("Luna", 50), 9: HERO("Pudge", 50) },
  h2h: { "1|9": [300, 58, 54, 62], "2|9": [300, 52, 47, 57], "3|9": [300, 45, 41, 49],
    "1|5": [300, 44, 40, 48], "2|5": [300, 45, 41, 49], "3|5": [300, 50, 45, 55] },
};

// 21 more heroes, enough to pass the limit of 20 saved ones.
const MANY = Array.from({ length: 21 }, (_, i) => String(101 + i));

async function open({ saved, blocked = false, many = false } = {}) {
  const data = many ? { ...DATA, heroes: { ...DATA.heroes, ...Object.fromEntries(MANY.map(id => [id, HERO(`H${id}`, 50)])) } } : DATA;
  const store = saved === undefined ? {} : { "dotawpa-my-heroes": saved };
  const storage = {
    getItem: k => { if (blocked) throw new Error("blocked"); return store[k] ?? null; },
    setItem: (k, v) => { if (blocked) throw new Error("blocked"); store[k] = v; },
  };
  const parts = Object.fromEntries(["only", "input[type=search]", "ul", "chips", "clear", "note", "count"].map(k => [k, node("div")]));
  const box = node("div", { querySelector: s => parts[s] || parts[s.replace(/^\[data-pool-|\]$/g, "")] });
  const enemy = Object.fromEntries(["input", "ul", "[data-enemy-chips]", "[data-enemy-count]", "button[type=submit]"].map(k => [k, node("div")]));
  const form = node("form", { querySelector: s => enemy[s] }), out = node("div");
  const links = Object.keys(data.heroes).map(id => node("a", { dataset: { id }, querySelector: () => ({ getAttribute: () => "/h.png" }) }));
  const document = {
    createElement: node,
    querySelector: s => (s === "[data-pool]" ? box : out),
    querySelectorAll: s => (s === "[data-counter]" ? [form] : links),
  };
  const pickers = [];   // the enemy box, then My heroes: set up in reverse order
  const combo = Object.assign((input, list, o) => { pickers.push(o); }, { said: { textContent: "" } });
  let focused = null;
  enemy["button[type=submit]"].focus = () => { focused = "Find counters"; combo.said.textContent = ""; };   // as the input's blur does
  new Function("document", "localStorage", "fetch", "signedNum", "FRESH", "combo", "heroRow", "searchMatches", CODE)(
    document, storage, async () => ({ json: async () => data }), v => String(v), {},
    combo, h => [h.name], list => list);
  await new Promise(r => setImmediate(r));
  const [picker, enemies] = pickers;
  return {
    out, parts, store,
    pick: id => enemies.choose({ id }),
    unpick: () => enemy["[data-enemy-chips]"].children[0].children[1].fire("click"),
    form: () => ({ count: enemy["[data-enemy-count]"].textContent, off: enemy.input.disabled, said: combo.said.textContent, focused }),
    find(...ids) {
      const chips = enemy["[data-enemy-chips]"];
      while (chips.children.length) chips.children[0].children[1].fire("click");
      ids.forEach(id => enemies.choose({ id }));
      form.fire("submit");
      return out.textContent;
    },
    only(on) { parts.only.checked = on; parts.only.fire("change"); return out.textContent; },
    add(id) { picker.choose({ id }); },
    offered: () => picker.options("x").map(h => h.id),
    picked: () => [picker.pickedAs, ...picker.picked().map(h => h.name)],
  };
}

test("removing an enemy empties the 5 of 5 message, and a new fifth pick says it again", async () => {
  const p = await open();
  p.find("1", "2", "3", "4", "5");
  assert.match(p.form().said, /^5 of 5 picked/);
  p.unpick();
  assert.equal(p.form().said, "");
  p.pick("9");
  assert.match(p.form().said, /^5 of 5 picked/);
});

const rows = out => {
  const found = [];
  const walk = n => { if (n.tag === "tr" && n.className) found.push(n.textContent); n.children?.forEach(walk); };
  walk(out);
  return found;
};

test("only my heroes: same order and numbers, just filtered; thin heroes listed, never ranked", async () => {
  const p = await open({ saved: '["3","1","4","5"]' });
  p.find("9");
  const all = rows(p.out);
  assert.equal(all.length, 3);
  p.only(true);
  assert.deepEqual(rows(p.out), all.filter(r => !r.startsWith("Bane")));
  assert.match(p.out.textContent, /Your heroes against Pudge/);
  assert.match(p.out.textContent, /Not enough games Lion, Luna\./);
  assert.ok(!rows(p.out).some(r => /Lion|Luna/.test(r)));
  p.only(false);
  assert.deepEqual(rows(p.out), all);
});

const card = out => {
  const find = n => (n.className === "qa" ? n : n.children?.map(find).find(Boolean));
  return find(out).textContent;
};

test("the top card calls a clearly bad hero Clearly bad, and says every range includes 0 only when true", async () => {
  const NOTE = /every range still includes 0/;
  // Against Luna: Axe and Bane are clearly bad, Lich is not sure.
  for (const [pool, bad, unsure] of [[["1"], 1, 0], [["1", "2"], 2, 0], [["1", "3"], 1, 1], [["3"], 0, 1]]) {
    const p = await open({ saved: JSON.stringify(pool) });
    p.only(true);
    p.find("5");
    const text = card(p.out);
    assert.match(text, /No clear counter yet/, `${pool}`);
    assert.equal(text.match(/Clearly bad/g)?.length ?? 0, bad, `${pool}: ${text}`);
    assert.equal(text.match(/Not sure yet/g)?.length ?? 0, unsure, `${pool}: ${text}`);
    assert.equal(NOTE.test(text), !bad, `${pool}: ${text}`);
  }
});

test("off by default: a saved list changes nothing until switched on", async () => {
  const plain = (await open()).find("9"), withList = (await open({ saved: '["1"]' })).find("9");
  assert.equal(withList, plain);
});

test("empty list, no enemy, enemy is own hero, nothing rankable", async () => {
  const p = await open();
  p.only(true);
  assert.equal(p.out.textContent, "");
  assert.match(p.find(), /Pick at least one enemy hero/);
  assert.match(p.find("9"), /Your hero list is empty/);
  p.add("9");
  assert.match(p.out.textContent, /None of your heroes can be ranked.*On the enemy team, so left out: Pudge\./);
  assert.doesNotMatch(p.out.textContent, /Not enough games/);
});

test("broken or stale saved values read as what is still good", async () => {
  for (const saved of ["{oops", "null", "5", '"1"', '{"a":1}'])
    assert.match((await open({ saved })).parts.count.textContent, /\(0\)/, saved);
  assert.match((await open({ saved: '["1","1","404",7,null,"toString"]' })).parts.count.textContent, /\(1\)/);
});

test("blocked storage: the list still works for this visit and says it is not saved", async () => {
  const p = await open({ blocked: true });
  p.add("1");
  assert.match(p.parts.note.textContent, /not saving/);
  p.only(true);
  assert.match(p.find("9"), /Your heroes against Pudge/);
  assert.equal(rows(p.out).length, 1);
});

test("add, remove, clear, limit of 20", async () => {
  const p = await open();
  p.add("1"); p.add("2");
  assert.equal(p.store["dotawpa-my-heroes"], '["1","2"]');
  assert.ok(!p.offered().includes("1"));
  p.parts.chips.children[0].children[1].fire("click");
  assert.equal(p.store["dotawpa-my-heroes"], '["2"]');
  p.parts.clear.fire("click");
  assert.equal(p.store["dotawpa-my-heroes"], "[]");
  assert.equal(p.parts.clear.hidden, true);

  const full = await open({ many: true });
  MANY.forEach(full.add);
  assert.deepEqual(JSON.parse(full.store["dotawpa-my-heroes"]), MANY.slice(0, 20));
  assert.match(full.parts.note.textContent, /That is 20 heroes, the most/);
  assert.match((await open({ many: true, saved: JSON.stringify(MANY) })).parts.count.textContent, /\(20\)/);   // a longer saved list is cut
});

test("the search knows which heroes are already in the pool", async () => {
  assert.deepEqual((await open({ saved: '["3","1"]' })).picked(), ["in your pool", "Lich", "Axe"]);
});

test("fifth enemy: said aloud, hinted, focus on Find counters; removing one opens the box again", async () => {
  const p = await open();
  ["1", "2", "3", "4"].forEach(p.pick);
  assert.deepEqual(p.form(), { count: "4 of 5", off: false, said: "", focused: null });
  p.pick("5");
  assert.deepEqual(p.form(), { count: "5 of 5. Remove one to change.", off: true, said: "5 of 5 picked. Remove one to change it.", focused: "Find counters" });
  p.unpick();
  assert.equal(p.form().count, "4 of 5");
  assert.equal(p.form().off, false);
});
