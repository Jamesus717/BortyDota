// "Build to Dota 2" on the draft page (site/static/guide.js): the pure helpers. The route is tested in
// tests/profiles/guide.test.ts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { guideUrl, guideFileName, guideFailMessage, guideRoles } = createRequire(import.meta.url)("../site/static/guide.js");

test("guideUrl: standard build has no vs, the lineup build lists the enemies", () => {
  assert.equal(guideUrl(8, "1", []), "/api/build?hero=8&pos=1");
  assert.equal(guideUrl(8, "all", [1, 14, 26]), "/api/build?hero=8&pos=all&vs=1%2C14%2C26");
});

test("guideFileName: takes a safe .build name from the header, else the fallback", () => {
  assert.equal(guideFileName('attachment; filename="juggernaut_1765700000.build"', "x.build"), "juggernaut_1765700000.build");
  assert.equal(guideFileName('attachment; filename="../evil.exe"', "x.build"), "x.build");
  assert.equal(guideFileName(null, "x.build"), "x.build");
});

test("guideRoles: all roles first, then most played", () => {
  const file = { positions: { 5: { games: 300 }, all: { games: 900 }, 4: { games: 600 } } };
  assert.deepEqual(guideRoles(file).map(r => r.pos), ["all", "4", "5"]);
  assert.deepEqual(guideRoles(null), []);
});

test("guideFailMessage: only a 2xx non-JSON/HTML body is saved as a .build", () => {
  assert.equal(guideFailMessage(200, "text/plain; charset=utf-8"), null);
  assert.match(guideFailMessage(403, "application/json"), /founders/);
  assert.ok(guideFailMessage(400, "application/json"));
  assert.ok(guideFailMessage(500, "text/plain"));
  assert.ok(guideFailMessage(200, "application/json; charset=utf-8"));
  assert.ok(guideFailMessage(200, "text/html"));
});
