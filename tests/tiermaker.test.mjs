// /tier-list/make/ (site/static/tiermaker.js) on a stand-in DOM. Run: node --test tests/tiermaker.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";

test("Escape puts keyboard focus back on the tile that was picked", () => {
  const doc = { active: null };
  const make = () => ({
    kids: [], dataset: {}, on: {}, classList: { toggle() {} },
    append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; }, setAttribute() {},
    addEventListener(type, f) { this.on[type] = f; }, focus() { doc.active = this; }, value: "",
  });
  const root = make(), parts = {}, all = n => [n, ...(n.kids || []).flatMap(all)];
  root.querySelector = s => {
    const id = /data-id="(\d+)"/.exec(s);
    return id ? Object.values(parts).flatMap(all).find(n => n.dataset?.id === Number(id[1])) || null : (parts[s] ||= make());
  };
  const data = { textContent: JSON.stringify({ tiers: ["S"], items: [[1, "Blink", "b.png"], [2, "Force", "f.png"]], ours: {} }) };
  vm.runInNewContext(readFileSync(new URL("../site/static/tiermaker.js", import.meta.url), "utf8"), {
    document: { querySelector: () => root, getElementById: () => data, createElement: make },
    location: { hash: "" }, window: { addEventListener() {} }, URLSearchParams,
  });
  const tile = () => root.querySelector('.tm-item[data-id="2"]');
  const picked = tile();
  root.on.click({ target: { closest: () => picked } });
  doc.active = null;
  root.on.keydown({ key: "Escape", target: {} });
  assert.ok(tile() !== picked, "the tiles are drawn again");
  assert.ok(doc.active === tile(), "focus is on the same item's new tile");
});
