// Run with: node --test tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../site/static/site.js", import.meta.url), "utf-8");
const block = src.split("/* compare address")[1].split("/* end compare address */")[0];
const pairFromSearch = new Function(`/*${block}; return pairFromSearch;`)();
const rows = { 1: ["Anti-Mage", "anti-mage"], 2: ["Axe", "axe"] };

test("two known slugs give their ids, in order", () => {
  assert.deepEqual(pairFromSearch("?a=axe&b=anti-mage", rows), ["2", "1"]);
});

test("unknown, same, half or markup slugs give the plain form", () => {
  for (const q of ["", "?a=axe", "?b=axe", "?a=axe&b=nope", "?a=axe&b=axe", "?a=__proto__&b=constructor",
    "?a=%3Cimg%20src%3Dx%20onerror%3Dalert(1)%3E&b=axe", "?a=<img onerror>&b=<img onerror>"]) {
    assert.equal(pairFromSearch(q, rows), null, q);
  }
});

const showFaces = new Function(`/*${src.split("/* versus faces")[1]?.split("/* end versus faces */")[0]}; return showFaces;`)();

test("each picker side shows the portrait and name of its selected hero", () => {
  const side = (name, url) => {
    const parts = { select: { selectedOptions: [{ textContent: name, dataset: { img: url } }] }, img: {}, ".vs-name": {} };
    return { parts, querySelector: q => parts[q] };
  };
  const sides = [side("Axe", "/axe.webp"), side("Anti-Mage", "/am.webp")];
  showFaces(sides);
  assert.deepEqual(sides.map(s => [s.parts.img.src, s.parts[".vs-name"].textContent]), [["/axe.webp", "Axe"], ["/am.webp", "Anti-Mage"]]);
});
