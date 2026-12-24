import { describe, it, expect } from "vitest";
import { fileName, guideText, kv, parseHero, parsePos, parseVs, previewMoves, vsGroups, type HeroBuildFile } from "../../functions/_lib/guide";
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
  it("is KeyValues with the internal hero name and item_ names", () => {
    const t = guideText(FILE, "all", NOW);
    expect(t.startsWith('"guidedata"\n{\n\t"Hero"\t\t"npc_dota_hero_juggernaut"')).toBe(true);
    expect(t).toContain('"item"\t\t"item_bfury"');
    expect(t).toContain('"GuideFormatVersion"\t\t"2"');
    expect(t).toContain('"Title"\t\t"BortyDota Juggernaut all roles"');
    expect(t.split("{").length).toBe(t.split("}").length);   // balanced braces
    expect(t).not.toContain("Vs ");
  });
  it("lists each item once: the Vs picks aren't repeated under Situational", () => {
    const t = guideText(FILE, "1", NOW, [1, 14, 26]);
    const items = [...t.matchAll(/"item"\t\t"(item_\w+)"/g)].map((m) => m[1]);
    expect(new Set(items).size).toBe(items.length);
  });
  it("never writes a signed zero: no enemy effect is said in words", () => {
    const t = guideText(FILE, "1", NOW, [1, 14, 26]);
    expect(t).not.toMatch(/[+-]0\.0(?!\d)/);
    expect(t).toContain("no change from these enemies");
  });
  it("labels the vs data as across all heroes, and names the enemies", () => {
    const t = guideText(FILE, "1", NOW, [1, 14, 26]);
    expect(t).toContain('"Vs Anti-Mage, Pudge, Lion"');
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
const lineupKeys = (text: string) => [...cat(text, "Core on "), ...cat(text, "Vs "), ...cat(text, "Situational")];

describe("the lineup guide lists what the counter build page lists", () => {
  // 30 items of every kind: core and not, rare with and without an enemy bonus, thin, Travel, early signs
  const keys = [...Array.from({ length: 29 }, (_, i) => `item_${i}`), "travel_boots"];
  const row = (h: number, i: number) => [((i * 7 + h) % 23) - 8, [20, 45, 99, 150, 900][(i + h) % 5], 0, 0, 0, 10 + ((i * 11 + h) % 30)];
  const share = (h: number, i: number) => [0.02, 0.08, 0.2, 0.4, 0.55, 0.7, 0.9][(i * 3 + h) % 7];
  const heroes = [2, 8];
  const D = {
    items: Object.fromEntries(keys.map((k) => [k, [k]])),
    hero: Object.fromEntries(heroes.map((h) => [h, Object.fromEntries(keys.map((k, i) => [k, row(h, i)]))])),
    vs: Object.fromEntries(keys.map((k, i) => [k, { 1: [(i % 9) - 3, 200], 14: [(i % 5) * 2 - 2, 80] }]).concat([["elsewhere", { 1: [40, 9000], 14: [-30, 9000] }]])),
    all: Object.fromEntries(heroes.map((h) => [h, { g: 1000, i: Object.fromEntries(keys.map((k, i) => [k, Math.round(share(h, i) * 1000)])) }])),
    roles: Object.fromEntries(heroes.map((h) => [h, Object.fromEntries([1, 3].map((p) => [p, { g: p === 1 ? 800 : 200,
      i: Object.fromEntries(keys.flatMap((k, i) => ((i + p) % 4 ? [[k, [((i * 5 + p) % 19) - 6, Math.round(share(h, i + p) * (p === 1 ? 800 : 200))]]] : []))) }]))])),
  };
  it.each([[2, "all", [1]], [2, "1", [1, 14]], [2, "3", [14]], [8, "all", [1, 14]], [8, "1", [14]], [8, "3", [1]]] as const)(
    "hero %i, pos %s, against %j", (h, pos, enemies) => {
      // the file as site/guide_data.py writes it
      const { elsewhere, ...vs } = D.vs;   // the file carries its own items' rows only, so the average comes with it
      const file = { ...FILE, id: h, positions: { [pos]: FILE.positions["1"] }, vs, vsAvg: draft.vsAverages(D.vs), roles: D.roles[h], all: D.all[h],
        draft: Object.fromEntries(Object.entries(D.hero[h]).filter(([, r]) => r[1] >= 30)) } as unknown as HeroBuildFile;
      const page = draft.groupRows(draft.scoreDraft(D, h, [...enemies], pos === "all" ? undefined : pos));
      const names = (rows: { key: string }[]) => rows.map((r) => r.key);
      const text = guideText(file, pos, NOW, [...enemies]);
      expect(cat(text, "Core on ")).toEqual(names(page.core));
      expect(cat(text, "Vs ")).toEqual(names(page.best));
      expect(cat(text, "Situational")).toEqual(names(page.rare));
      expect([page.core.length > 0, page.best.length]).toEqual([true, 10]);
      expect(previewMoves(file, pos, [...enemies]).count).toBeLessThanOrEqual(lineupKeys(text).length);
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
    expect(await r.text()).toContain('"Vs Anti-Mage, Pudge, Lion"');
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
      expect(body).toEqual(previewMoves(FILE, "1", [1, 14, 26]));
      expect(calls).toEqual([]);
    }
  });
  it("counts what the enemies change, and names the biggest effect that matches its direction", () => {
    const p = previewMoves(FILE, "1", [1, 14, 26]);
    expect(p).toMatchObject({ item: "black_king_bar", dir: "up" });
    expect(p.count).toBeGreaterThan(0);
  });
  it("counts an item only these enemies put in the guide", () => {
    const file = { ...FILE, all: { g: 1000, i: { pipe: 20 } }, draft: { pipe: [1, 200] }, vs: { pipe: { "1": [6, 200] } } };
    expect(previewMoves(file as unknown as HeroBuildFile, "1", [1])).toEqual({ count: 1, item: "pipe", dir: "up" });
  });
  it("counts a reordered list", () => {
    const file = { ...FILE, all: null, draft: { abyssal_blade: [-1, 200], black_king_bar: [-2, 200] }, vs: { black_king_bar: { "1": [2, 200] } } };
    expect(previewMoves(file as unknown as HeroBuildFile, "1", [1])).toEqual({ count: 2, item: "black_king_bar", dir: "up" });
  });
  it("says 0 with no enemy data, or an enemy with no effect", () => {
    const none = { count: 0, item: null, dir: null };
    expect(previewMoves({ ...FILE, vs: {} }, "1", [1, 14, 26])).toEqual(none);
    expect(previewMoves(FILE, "1", [86])).toEqual(none);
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
