// Run: node --test tests/sort.test.mjs   (no install needed, Node 18+)
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const { parseNum, cleanName, cellValue, isThin, compareRows, thinLastFor } = createRequire(import.meta.url)("../site/static/sort.js");

test("parseNum reads the site's number formats", () => {
  assert.equal(parseNum("+4.5"), 4.5);
  assert.equal(parseNum("−2.8"), -2.8);          // unicode minus
  assert.equal(parseNum("−2.8%"), -2.8);
  assert.equal(parseNum("0.5%"), 0.5);
  assert.equal(parseNum("41m"), 41);
  assert.equal(parseNum("1,353"), 1353);
  assert.equal(parseNum("12,345,678"), 12345678);
  assert.equal(parseNum("✓+1.8%Clearly helps"), 1.8); // ΔW chip text: mark, value, screen-reader label
  assert.equal(parseNum("✗−3.1%Clearly hurts"), -3.1);
  assert.equal(parseNum("52.3%bought at 50%"), 52.3);      // headline first, range line after
  assert.equal(parseNum(".5"), 0.5);
});

test("parseNum gives null for no value", () => {
  assert.equal(parseNum("–"), null);   // en dash = missing
  assert.equal(parseNum(""), null);
  assert.equal(parseNum(null), null);
  assert.equal(parseNum("Too few games"), null);
});

test("cleanName drops the tier rank and extra spaces", () => {
  assert.equal(cleanName("  12.  Phantom   Assassin "), "Phantom Assassin");
  assert.equal(cleanName("Black King Bar"), "Black King Bar");
});

// Tiny stand-ins for DOM cells and rows.
const cell = (text, { sort, lead, name } = {}) => ({
  textContent: text,
  getAttribute: a => (a === "data-sort" ? sort ?? null : null),
  querySelector: sel => (sel === ".name" ? (name ? { textContent: name } : null) : lead ? { textContent: lead } : null),
});
const row = ({ cls = "", v = null, thinChip = false } = {}) => ({
  classList: { contains: c => cls.split(" ").includes(c) },
  getAttribute: a => (a === "data-v" ? v : null),
  querySelector: () => (thinChip ? {} : null),
});

test("cellValue: data-sort first, then the headline number, then the text", () => {
  assert.equal(cellValue(cell("whatever", { sort: "7" }), true), 7);
  assert.equal(cellValue(cell("+2.0%+1.0 to +3.0", { lead: "+2.0%" }), true), 2);
  assert.equal(cellValue(cell("1,353"), true), 1353);
  assert.equal(cellValue(cell("3. AxeClearly helps", { name: "3. Axe" }), false), "Axe");
  assert.equal(cellValue(null, true), null);
});

test("isThin spots every way the site marks too few games", () => {
  assert.equal(isThin(row({ cls: "thin" })), true);
  assert.equal(isThin(row({ v: "thin" })), true);
  assert.equal(isThin(row({ thinChip: true })), true);
  assert.equal(isThin(row({ cls: "helps", v: "helps" })), false);
});

test("thin-last applies to ΔW, edge and win rate columns only", () => {
  const th = (text, className = "") => ({ textContent: text, className });
  assert.equal(thinLastFor(th("ΔW", "col-dw")), true);
  assert.equal(thinLastFor(th("ΔW to end", "col-dwend r")), true);
  assert.equal(thinLastFor(th("Win %", "col-wr r")), true);
  assert.equal(thinLastFor(th("Edge (likely range)", "r")), true);
  assert.equal(thinLastFor(th("Buys", "col-n r")), false);
  assert.equal(thinLastFor(th("Median minute", "col-min r")), false);
});

const sortBy = (rows, dir, numeric, thinLast) =>
  rows.map((r, index) => ({ ...r, index })).sort((a, b) => compareRows(a, b, dir, numeric, thinLast)).map(r => r.id);

const ITEMS = [
  { id: "bkb", value: 2.1, thin: false },
  { id: "thinBig", value: 9.9, thin: true },
  { id: "blink", value: -1.4, thin: false },
  { id: "none", value: null, thin: false },
  { id: "thinLow", value: -8, thin: true },
  { id: "tie", value: 2.1, thin: false },
];

test("numbers sort both ways, ties keep the server order", () => {
  assert.deepEqual(sortBy(ITEMS, -1, true, false), ["thinBig", "bkb", "tie", "blink", "thinLow", "none"]);
  assert.deepEqual(sortBy(ITEMS, 1, true, false), ["thinLow", "blink", "bkb", "tie", "thinBig", "none"]);
});

test("too-few-games rows sort below the rest in both directions", () => {
  assert.deepEqual(sortBy(ITEMS, -1, true, true), ["bkb", "tie", "blink", "none", "thinBig", "thinLow"]);
  assert.deepEqual(sortBy(ITEMS, 1, true, true), ["blink", "bkb", "tie", "none", "thinLow", "thinBig"]);
});

test("names sort A to Z, ignoring case", () => {
  const names = [{ id: "c", value: "eul's Scepter" }, { id: "a", value: "Aghanim's Shard" }, { id: "b", value: "Black King Bar" }]
    .map(r => ({ ...r, thin: false }));
  assert.deepEqual(sortBy(names, 1, false, false), ["a", "b", "c"]);
  assert.deepEqual(sortBy(names, -1, false, false), ["c", "b", "a"]);
});

test("a hidden new-item rate has no sort number: last both ways, never 0%", () => {
  const value = cellValue(cell("New, small sample"), true);
  assert.equal(value, null);
  for (const dir of [1, -1]) {
    const rows = [{ value, index: 0 }, { value: 0, index: 1 }, { value: 12.5, index: 2 }];
    assert.equal(rows.sort((a, b) => compareRows(a, b, dir, true, false))[2].value, null);
  }
});

test("setup reads every table's styles and layout before it changes any of them", () => {
  const log = [];
  const el = () => ({
    children: [], className: "",
    classList: { add(c) { log.push("write"); this.of.className += ` ${c}`; }, contains: () => false },
    append(c) { log.push("write"); this.children.push(c); }, prepend(c) { log.push("write"); this.children.unshift(c); },
    setAttribute: () => log.push("write"), addEventListener() {},
  });
  const create = () => { const e = el(); e.classList.of = e; return e; };
  const table = () => {
    const ths = ["left", "right"].map(align => Object.assign(create(), { align, textContent: "Buys", className: "", hasAttribute: () => false }));
    return {
      ths, tHead: { rows: [{ cells: ths }] }, tBodies: [{ rows: [] }], closest: () => null,
      dataset: new Proxy({}, { set: (o, k, v) => { log.push("write"); o[k] = v; return true; } }),
      getClientRects: () => { log.push("read"); return [1]; },
    };
  };
  const tables = [table(), table()];
  runInNewContext(readFileSync(new URL("../site/static/sort.js", import.meta.url), "utf8"), {
    document: { querySelectorAll: () => tables, createElement: create },
    getComputedStyle: th => { log.push("read"); return { textAlign: th.align }; },
  });
  assert.ok(log.lastIndexOf("read") < log.indexOf("write"), log.join(" "));
  assert.equal(log.filter(x => x === "read").length, 6);
  for (const { ths } of tables) {
    const marks = ths.map(th => th.children.at(-1).children.map(c => c.className).join());
    assert.deepEqual(marks, ["sort-mark", "sort-mark before"]);
  }
});

test("the Sort menu keeps too-few-games rows last on ΔW and win rate, not on games", () => {
  const src = readFileSync(new URL("../site/static/site.js", import.meta.url), "utf8")
    .split("  function order() {")[1].split("  // A filter that would")[0];
  const rows = [["thinHigh", "thin", 9, 73, 950], ["a", "helps", 2, 55, 900], ["b", "unsure", -1, 48, 500], ["thinLow", "thin", -9, 30, 34]]
    .map(([id, v, dw, wr, n]) => ({ id, dataset: { v, dw, wr, n } }));
  const sorted = value => {
    let out;
    new Function("sort", "body", "rows", `function order() {${src} order();`)({ value }, { dataset: {}, append: (...r) => { out = r.map(x => x.id); } }, rows);
    return out;
  };
  assert.deepEqual(sorted("wr:1"), ["a", "b", "thinHigh", "thinLow"]);
  assert.deepEqual(sorted("dw:1"), ["a", "b", "thinHigh", "thinLow"]);
  assert.deepEqual(sorted("dw:-1"), ["b", "a", "thinLow", "thinHigh"]);
  assert.deepEqual(sorted("n:1"), ["thinHigh", "a", "b", "thinLow"]);
});
