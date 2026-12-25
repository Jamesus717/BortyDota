import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = p => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");

test("/grade/ says why a new minute may keep the same letter, by the minute fields", () => {
  assert.match(read("site/build_site.py"),
    /id="g-bought-box">[\s\S]{0,300}mostly about which items you bought[^<]*Two or more late buys can lower it\.<\/p>\s*<ul class="g-bought"/);
});

test("the search box example is short enough for a 320px screen", () => {
  const [, example] = read("site/sitekit/chrome.py").match(/type="search" placeholder="(Try [^"]*)"/);
  assert.ok(example.length <= 20, example);
});
