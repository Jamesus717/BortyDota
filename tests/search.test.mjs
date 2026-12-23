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
  const box = { append(el) { this.child = el; } };
  const input = { value: "<b>obs", dispatchEvent(e) { this.sent = e.type; }, focus() {} };
  nothingFound(box, "<b>obs", input);
  assert.equal(box.textContent, "Nothing found for “<b>obs”. ");
  assert.equal(box.child.textContent, "Clear search");
  button.click();
  assert.deepEqual([input.value, input.sent], ["", "input"]);
});
