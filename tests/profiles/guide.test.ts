import { describe, it, expect } from "vitest";
import { fileName, guideText, kv, parseHero, parsePos, parseVs, previewLineup, lineupBlocks, type HeroBuildFile } from "../../functions/_lib/guide";
// @ts-ignore: the counter build page's plain script
import draft from "../../site/static/draft.js";
import { onRequestGet as build } from "../../functions/api/build";
import { makeSession } from "../../functions/_lib/session";
import { DEV_STEAM_ID } from "../../functions/_lib/dev";
import fixture from "./fixtures/guide_hero.json";
import goldenStandard from "./fixtures/juggernaut_pos1.build?raw";
import goldenVs from "./fixtures/juggernaut_pos1_vs.build?raw";

// "Build to Dota 2" (premium feature 3): the .build writer and GET /api/build.
// No Stripe, no network: a fake D1 and a fake ASSETS binding that serves the fixture.
const FILE = fixture as unknown as HeroBuildFile;
const NOW = 1765700000;
const SECRET = "x".repeat(32);

describe("input checks", () => {
  it("hero must be a positive id", () => {
    expect(parseHero("8")).toEqual({ ok: true, value: 8 });
    for (const bad of [null, "", "0", "-1", "8a", "1234", "8.0"]) expect(parseHero(bad).ok).toBe(false);
  });
  it("pos is all or 1-5, default all", () => {
    expect(parsePos(null)).toEqual({ ok: true, value: "all" });
    expect(parsePos("3")).toEqual({ ok: true, value: "3" });
    for (const bad of ["0", "6", "carry", ""]) expect(parsePos(bad).ok).toBe(false);
  });
  it("vs: 1 to 5 different heroes, never your own", () => {
    expect(parseVs(null, 8)).toBeNull();
    expect(parseVs("1,14,26", 8)).toEqual({ ok: true, value: [1, 14, 26] });
    expect(parseVs("1,2,3,4,5", 8)?.ok).toBe(true);
    for (const bad of ["", "1,2,3,4,5,6", "1,1", "8", "1,8", "a", "1,,2", "0"]) expect(parseVs(bad, 8)?.ok).toBe(false);
  });
});

describe("the guide file", () => {
  it("matches the golden standard build", () => {
    expect(guideText(FILE, "1", NOW)).toBe(goldenStandard);
  });
  it("matches the golden vs-lineup build", () => {
    expect(guideText(FILE, "1", NOW, [1, 14, 26])).toBe(goldenVs);
  });
  it("says avg after a minute marked as an average, and only then", () => {
    const f = structuredClone(FILE), tips = f.positions["1"].tips, key = Object.keys(tips)[0];
    expect(guideText(f, "1", NOW)).not.toContain("min avg");
    tips[key] = [tips[key][0], tips[key][1], tips[key][2], 1];
    expect(guideText(f, "1", NOW)).toContain(`~${tips[key][1]} min avg · `);
  });
  it("is KeyValues with the internal hero name and item_ names", () => {
    const t = guideText(FILE, "all", NOW);
    expect(t.startsWith('"guidedata"\n{\n\t"Hero"\t\t"npc_dota_hero_juggernaut"')).toBe(true);
    expect(t).toContain('"item"\t\t"item_bfury"');
    expect(t).toContain('"GuideFormatVersion"\t\t"2"');
    expect(t).toContain('"Title"\t\t"BortyDota Juggernaut all roles"');
    expect(t.split("{").length).toBe(t.split("}").length);   // balanced braces
    expect(t).not.toContain("Against ");
  });
  it("never writes a signed zero", () => {
    expect(guideText(FILE, "1", NOW, [1, 14, 26])).not.toMatch(/[+-]0\.0(?!\d)/);
  });
  it("labels the vs data as across all heroes, and names the enemies", () => {
    const t = guideText(FILE, "1", NOW, [1, 14, 26]);
    expect(t).toContain('"Against Anti-Mage, Pudge, Lion"');
    expect(t).toContain("across all heroes in our data (per-hero enemy data isn't ready yet)");
    expect(t).toContain('"Title"\t\t"BortyDota Juggernaut pos 1 vs lineup"');
  });
  it("marks a thin role and uses the support role for pos 4-5", () => {
    const t = guideText(FILE, "3", NOW);
    expect(t).toContain("Smaller sample");
    expect(t).toContain('"Core items (best ΔW)"');
    const sup = guideText({ ...FILE, positions: { ...FILE.positions, 5: FILE.positions["1"] } }, "5", NOW);
    expect(sup).toContain("#DOTA_HeroGuide_Role_Support");
  });
  it("never lets a quote or newline break the file", () => {
    expect(kv('a "b"\nc\\')).toBe('"a b c"');
  });
  it("names the download <hero>_<unix time>.build", () => {
    expect(fileName(FILE, NOW)).toBe("juggernaut_1765700000.build");
  });
});

/** The item keys in the guide category whose name starts with `name` ([] when it has none). */
function cat(text: string, name: string): string[] {
  const block = new RegExp(`\t\t\t"${name}[^\n]*"\n\t\t\t\\{\n([\\s\\S]*?)\n\t\t\t\\}`).exec(text)?.[1] ?? "";
  return [...block.matchAll(/"item_(\w+)"/g)].map((m) => m[1]);
}
/** The .build text without the lineup blocks: what must equal the standard guide. */
const items = (text: string) => text.slice(text.indexOf('"Items"'), text.indexOf('"ItemTooltips"'))
  .replace(/\t\t\t"(Against|Weaker against) [^\n]*\n\t\t\t\{\n[\s\S]*?\n\t\t\t\}\n/g, "");

describe("the lineup blocks", () => {
  // one item per rule: [shift tenths, hero buys, enemy-cell buys]
  const spec: Record<string, [number, number, number]> = {
    a: [3, 100, 100], b: [9, 500, 500], c: [2, 500, 500], thin_hero: [9, 99, 500], thin_cell: [9, 500, 99],
    d: [4, 500, 500], e: [5, 500, 500], f: [6, 500, 500], g: [7, 500, 500], h: [8, 500, 500], travel_boots: [20, 500, 500],
    w1: [-3, 500, 500], w2: [-5, 500, 500], w3: [-9, 500, 500], w4: [-4, 500, 500], w_not_in_guide: [-20, 500, 500], w_thin: [-20, 500, 99],
  };
  const guide = { ...FILE.positions["1"], start: ["w1"], early: ["w2"], boots: "w3", core: ["b", "w4"], situational: ["w_thin"] };
  const file = { ...FILE, positions: { 1: guide }, roles: {}, vsAvg: { "1": 0 }, all: { g: 10000, i: { travel_boots: 10 } },
    draft: Object.fromEntries(Object.entries(spec).map(([k, [, n]]) => [k, [0, n, 0, 0, 0, 20]])),
    vs: Object.fromEntries(Object.entries(spec).map(([k, [v, , n]]) => [k, { "1": [v, n] }])) } as unknown as HeroBuildFile;
  const keys = (rows: { key: string }[]) => rows.map((r) => r.key);

  it("keeps thin samples and small shifts out, best first, capped, core items allowed", () => {
    const { against, weaker } = lineupBlocks(file, "1", [1]);
    expect(keys(against)).toEqual(["b", "h", "g", "f", "e", "d"]);   // a is over the cap
    expect(keys(weaker)).toEqual(["w3", "w2", "w4"]);                // only standard-guide items
    expect(keys(lineupBlocks({ ...file, draft: { a: file.draft.a, c: file.draft.c } }, "1", [1]).against)).toEqual(["a"]);
  });
  it("needs every enemy cell", () => {
    expect(lineupBlocks(file, "1", [1, 14])).toEqual({ against: [], weaker: [] });
  });
  it("writes both blocks after the unchanged standard guide", () => {
    const t = guideText(file, "1", NOW, [1]);
    expect(cat(t, "Against ")).toEqual(["b", "h", "g", "f", "e", "d"]);
    expect(cat(t, "Weaker against this enemy")).toEqual(["w3", "w2", "w4"]);
    expect(items(t)).toBe(items(guideText(file, "1", NOW)));
  });
  it("preview equals the file", () => {
    for (const f of [file, FILE]) {
      const t = guideText(f, "1", NOW, [1]);
      const all = [...cat(t, "Against "), ...cat(t, "Weaker against ")];
      expect(previewLineup(f, "1", [1])).toMatchObject({ count: all.length, item: all[0] ?? null });
    }
    expect(previewLineup({ ...file, draft: { w1: file.draft.w1 } }, "1", [1])).toEqual({ count: 1, item: "w1", dir: "down" });
  });
  it("adds no block when nothing passes, and says so", () => {
    const t = guideText(FILE, "1", NOW, [86]);
    expect(t).not.toContain('"Against ');
    expect(t).not.toContain('"Weaker ');
    expect(t).toContain("No change against");
    expect(previewLineup(FILE, "1", [86])).toEqual({ count: 0, item: null, dir: null });
  });
  it("has the same shifts as the counter build page for this lineup", () => {
    const D = { items: Object.fromEntries(Object.keys(file.draft).map((k) => [k, [k]])), hero: { [file.id]: file.draft }, vs: file.vs };
    const page = new Map(draft.scoreDraft(D, file.id, [1]).map((r: { key: string; score: number; base: number }) => [r.key, r.score - r.base]));
    const { against, weaker } = lineupBlocks({ ...file, vsAvg: draft.vsAverages(file.vs) }, "all", [1]);
    expect(against.length).toBeGreaterThan(0);
    for (const r of [...against, ...weaker]) expect(r.score - r.base).toBe(page.get(r.key));
  });
  it("leaves the standard items identical for 10 heroes", () => {
    for (let h = 1; h <= 10; h++) {
      const f = { ...file, id: h, positions: { 1: { ...guide, core: [`x${h}`, "b"] } } } as unknown as HeroBuildFile;
      expect(items(guideText(f, "1", NOW, [1]))).toBe(items(guideText(f, "1", NOW)));
    }
  });
});

/** A fake D1 whose users row says `plan` (null: no row). */
function fakeDb(plan: string | null) {
  const calls: string[] = [];
  const db = {
    prepare: (sql: string) => ({
      bind: () => {
        calls.push(sql);
        return { first: async () => (sql.includes("FROM users") && plan ? { plan } : null) };
      },
    }),
  };
  return { db: db as unknown as D1Database, calls };
}
const assets = {
  fetch: async (url: string) =>
    new URL(url).pathname === "/data/builds/8.json" ? new Response(JSON.stringify(fixture)) : new Response("<html>", { status: 404 }),
};
const call = (request: Request, env: Record<string, unknown>) =>
  (build as unknown as (ctx: unknown) => Promise<Response>)({ request, env });
const env = (plan: string | null, extra: Record<string, unknown> = {}) => {
  const { db, calls } = fakeDb(plan);
  return { env: { DB: db, SESSION_SECRET: SECRET, STEAM_WEB_API_KEY: "k", ASSETS: assets, ...extra }, calls };
};
const req = async (qs: string, signedIn = true) =>
  new Request(`https://secretstats.co.uk/api/build?${qs}`, {
    headers: signedIn ? { cookie: `wpa_session=${await makeSession(SECRET, DEV_STEAM_ID)}` } : {},
  });

describe("GET /api/build", () => {
  it("gives anyone the standard build, signed out too, without touching D1", async () => {
    const { env: e, calls } = env(null);
    const r = await call(await req("hero=8&pos=1", false), e);
    expect(r.status).toBe(200);
    expect(r.headers.get("content-disposition")).toMatch(/^attachment; filename="juggernaut_\d+\.build"$/);
    expect(await r.text()).toContain('"Hero"\t\t"npc_dota_hero_juggernaut"');
    expect(calls).toEqual([]);
  });
  it("works for the standard build even where D1 or the secret isn't set up (preview builds)", async () => {
    const r = await call(await req("hero=8", false), { ASSETS: assets });
    expect(r.status).toBe(200);
  });
  it("refuses the vs variant to free and signed-out users with 403 premium", async () => {
    for (const [plan, signedIn] of [["free", true], [null, true], ["premium", false]] as const) {
      const { env: e } = env(plan);
      const r = await call(await req("hero=8&pos=1&vs=1,14,26", signedIn), e);
      expect(r.status).toBe(403);
      expect(await r.json()).toEqual({ error: "premium" });
    }
  });
  it("gives premium the vs variant, checked through users.plan", async () => {
    const { env: e, calls } = env("premium");
    const r = await call(await req("hero=8&pos=1&vs=1,14,26"), e);
    expect(r.status).toBe(200);
    expect(await r.text()).toContain('"Against Anti-Mage, Pudge, Lion"');
    expect(calls[0]).toContain("SELECT plan FROM users WHERE steam_id = ?1");
  });
  it("is a 400 on bad input", async () => {
    const { env: e } = env("premium");
    for (const qs of ["hero=abc", "hero=9", "hero=8&pos=6", "hero=8&pos=2", "hero=8&vs=1,2,3,4,5,6", "hero=8&vs=8", "hero=8&vs=999"]) {
      const r = await call(await req(qs), e);
      expect(r.status, qs).toBe(400);
    }
  });
});

describe("GET /api/build preview=1 (free lineup preview)", () => {
  const url = "hero=8&pos=1&vs=1,14,26&preview=1";
  it("gives signed-out, free and founder users only count, item and dir", async () => {
    for (const [plan, signedIn] of [[null, false], ["free", true], ["premium", true]] as const) {
      const { env: e, calls } = env(plan);
      const r = await call(await req(url, signedIn), e);
      expect(r.status).toBe(200);
      expect(r.headers.get("content-disposition")).toBeNull();
      const body = (await r.json()) as Record<string, unknown>;
      expect(Object.keys(body).sort()).toEqual(["count", "dir", "item"]);
      expect(body).toEqual(previewLineup(FILE, "1", [1, 14, 26]));
      expect(calls).toEqual([]);
    }
  });
  it("is a 400 on junk or missing data, never a file", async () => {
    const { env: e } = env(null);
    for (const qs of ["hero=8&preview=1", "hero=8&vs=&preview=1", "hero=8&vs=999&preview=1", "hero=8&vs=8&preview=1",
      "hero=abc&vs=1&preview=1", "hero=9&vs=1&preview=1", "hero=8&pos=2&vs=1&preview=1"]) {
      const r = await call(await req(qs, false), e);
      expect(r.status, qs).toBe(400);
    }
  });
});
