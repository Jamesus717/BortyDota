// "Behind or ahead?" on /me/ (site/static/behind.js behind()). Run: node --test tests/behind_ui.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { behind } = require("../site/static/behind.js");

const D = {
  items: { third: ["Third", "t.png", 2000], bought: ["Radiance", "r.png", 2000], other: ["Black King Bar", "b.png", 2000] },
  heroes: [[8, "Juggernaut", "juggernaut", "j.png"]],
  hero: { 8: { bought: [10, 500, 0, 0, 0, 20], other: [10, 500, 0, 0, 0, 20] } },
  vs: {}, item_all: { bought: [0, 9999], other: [0, 9999] },
};
const R = { ids: { 1: "bought", 2: "other" }, parts: {}, roles: { bought: "core", other: "core" },
            min_hero_buys: 100, min_item_buys: 100, small_hero_buys: 300 };
const cells = behindDw => ({ behind: [500, behindDw], even: [500, 1], ahead: [500, 1] });
const ING = { all: { bought: [1, cells(0)], other: [1, cells(3)] } };
const game = (id, lead) => ({ id, hero: 8, position: 1, enemies: [], buys: [[1, 1200]], ...(lead != null && { leads: [lead] }) });

/* Just enough DOM: nodes with children, found by class or data-g. */
function el(tag, cls, ...kids) {
  const node = {
    tag, cls: cls || "", kids: [], data: {}, parent: null, isConnected: true,
    append(...k) { for (const x of k) { if (typeof x === "object") x.parent = this; this.kids.push(x); } },
    before(x) { x.parent = this.parent; this.parent.kids.splice(this.parent.kids.indexOf(this), 0, x); },
    get firstElementChild() { return this.kids[0]; },
    querySelector(sel) {
      return sel.split(", ").map(s => all(this).find(n => (s[0] === "." ? n.cls.split(" ").includes(s.slice(1)) : s === `[data-g="${n.data.g}"]`)))
        .find(Boolean) || null;
    },
  };
  node.append(...kids);
  return node;
}
const all = n => n.kids.filter(k => typeof k === "object").flatMap(k => [k, ...all(k)]);
const text = n => (typeof n === "string" ? n : n.kids.map(text).join(""));

async function draw(list, buys) {
  const games = el("div", "", el("article", "rg", el("div", "tl"), el("div", "rg-calls")));
  const asked = [];
  globalThis.fetch = async url => { asked.push(url); return { ok: true, json: async () => ING }; };
  const said = await behind({
    D, R, data: { games: list }, games, buys, el, img: () => el("img"),
    folded: (cls, summary, ...kids) => el("details", cls, el("summary", "", summary), ...kids),
    groupHead: id => Object.assign(el("div", "rg-group"), { data: { g: id } }),
  });
  return { games, asked, said, line: games.querySelector(".rg-state"), box: games.querySelector(".rg-behind") };
}

test("finding: one line in the latest game, above the timeline, with the hero's build", async () => {
  const { games, line, box, asked } = await draw([game(1, -4200)]);
  assert.equal(text(line), "You were about 4k behind when you bought Radiance. " +
    "From behind, our games favour Black King Bar here (500 buys, all roles). Juggernaut build");
  assert.equal(line.kids.at(-1).href, "/heroes/juggernaut/");
  assert.deepEqual(games.kids[0].kids.map(k => k.cls), ["rg-call rg-state", "tl", "rg-calls"]);
  assert.equal(box, null, "one game is no summary");
  assert.deepEqual(asked, ["/data/ingame/8.json"]);
});

test("none: even lead adds nothing at all", async () => {
  const { games, line, box } = await draw([game(1, 0), game(2, 0)]);
  assert.deepEqual([line, box, games.kids.length, games.kids[0].kids.length], [null, null, 1, 2]);
});

test("old cached game without leads: nothing, and nothing fetched", async () => {
  const { line, box, asked } = await draw([game(1)]);
  assert.deepEqual([line, box, asked], [null, null, []]);
});

test("two games with a finding: summary under its heading, even when the latest has none", async () => {
  const { games, line, box } = await draw([game(1, 0), game(2, -5000), game(3, -3500)]);
  assert.equal(line, null);
  assert.equal(text(box.kids[0]), "When behind / when ahead: 2 games");
  assert.match(text(box), /Juggernaut, behind: favours Black King Bar \(2 games\)/);
  assert.equal(games.kids.at(-2).data.g, "work");
});

test("latest game swap names another item: both said, all players' games first", async () => {
  const { line } = await draw([game(1, -4200)], [{ key: "bought", swap: { key: "third" } }]);
  assert.equal(text(line), "All players' Juggernaut games: Third over Radiance." +
    "From this far behind (about 4k): Black King Bar (500 buys, all roles). Juggernaut build");
  assert.equal(line.kids[1].tag, "br");
});

test("latest game swap names the same item: said once, by the swap", async () => {
  const { line, said } = await draw([game(1, -4200)], [{ key: "bought", swap: { key: "other" } }]);
  assert.equal(line, null);
  assert.equal(said, undefined);
});

test("swap on another buy only: the line as before", async () => {
  const { line, said } = await draw([game(1, -4200)], [{ key: "other", swap: { key: "third" } }]);
  assert.equal(said, "bought");   // report.js: the free queue card then says no "buy Radiance sooner"
  assert.match(text(line), /^You were about 4k behind when you bought Radiance\./);
});
