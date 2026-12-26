// Run: node --test tests/herogrid.test.mjs   (no install needed, Node 18+)
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { mergeGrid, MAX_BYTES } = createRequire(import.meta.url)("../site/static/herogrid.js");
const cfg = (name, ids = [1]) => ({ config_name: name, categories: [{ category_name: "A", x_position: 0, y_position: 0, width: 100, height: 100, hero_ids: ids }] });
const ours = { version: 3, configs: [cfg("BortyDota 7.42a", [2])] };

test("merge keeps own grids and replaces only an older BortyDota one", () => {
  const own = { version: 3, configs: [cfg("Mine"), cfg("BortyDota 7.41", [9]), cfg("BortyDota favourites")] };
  const out = JSON.parse(mergeGrid("\uFEFF" + JSON.stringify(own), ours));
  assert.deepEqual(out.configs, [own.configs[0], own.configs[2], ours.configs[0]]);
  assert.equal(out.version, 3);
  assert.deepEqual(JSON.parse(mergeGrid(JSON.stringify(out), ours)), out);   // merging twice adds nothing
});

test("bad or huge files give a plain error", () => {
  for (const text of ["", "nope", "null", "[]", "{}", '{"configs":1}', '{"configs":[null]}', '{"configs":[{"config_name":"x"}]}']) {
    assert.throws(() => mergeGrid(text, ours), /not a Dota hero grid file/, text);
  }
  assert.throws(() => mergeGrid(" ".repeat(MAX_BYTES + 1), ours), /too big/);
});
