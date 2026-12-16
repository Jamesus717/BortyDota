import { describe, it, expect, vi, afterEach } from "vitest";
import { DEV_STEAM_ID, devMode } from "../../functions/_lib/dev";
import { onRequestGet as devLogin } from "../../functions/auth/dev-login";
import { onRequestGet as games } from "../../functions/api/games";
import { makeSession } from "../../functions/_lib/session";
import fixture from "../../functions/_lib/dev_games.json";

// The local premium test flag (functions/_lib/dev.ts): it must do nothing unless DEV_TEST_MODE=1 AND the request is local.
const SECRET = "x".repeat(32);
const LOCAL = "http://localhost:8788";

/** A fake D1: records every query and its params; the users row says `plan`. */
function fakeDb(plan: string | null) {
  const calls: { sql: string; params: unknown[] }[] = [];
  const db = {
    prepare: (sql: string) => ({
      bind: (...params: unknown[]) => {
        calls.push({ sql, params });
        return { first: async () => (sql.includes("FROM users") && plan ? { plan } : null), run: async () => ({ meta: { changes: 1 } }) };
      },
    }),
  };
  return { db: db as unknown as D1Database, calls };
}
const env = (db: D1Database, extra: Record<string, unknown> = {}) => ({ DB: db, SESSION_SECRET: SECRET, STEAM_WEB_API_KEY: "k", ...extra });
const call = (h: unknown, request: Request, e: Record<string, unknown>) =>
  (h as (ctx: unknown) => Promise<Response>)({ request, env: e });

describe("devMode", () => {
  it("is off without the variable", () => {
    expect(devMode({}, new Request(`${LOCAL}/api/games`))).toBe(false);
    expect(devMode({ DEV_TEST_MODE: "0" }, new Request(`${LOCAL}/api/games`))).toBe(false);
  });
  it("is off on a deployed host even with DEV_TEST_MODE=1", () => {
    expect(devMode({ DEV_TEST_MODE: "1" }, new Request("https://secretstats.co.uk/api/games"))).toBe(false);
    expect(devMode({ DEV_TEST_MODE: "1" }, new Request("https://premium-match-report-card.dotawpa.pages.dev/api/games"))).toBe(false);
    expect(devMode({ DEV_TEST_MODE: "1" }, new Request("https://localhost.evil.test/api/games"))).toBe(false);
  });
  it("is on for localhost and 127.0.0.1 with DEV_TEST_MODE=1", () => {
    expect(devMode({ DEV_TEST_MODE: "1" }, new Request(`${LOCAL}/api/games`))).toBe(true);
    expect(devMode({ DEV_TEST_MODE: "1" }, new Request("http://127.0.0.1:8788/api/games"))).toBe(true);
  });
});

describe("/auth/dev-login", () => {
  it("is a 404 on a deployed host, even with the variable, and touches nothing", async () => {
    const { db, calls } = fakeDb(null);
    const r = await call(devLogin, new Request("https://secretstats.co.uk/auth/dev-login?plan=premium"), env(db, { DEV_TEST_MODE: "1" }));
    expect(r.status).toBe(404);
    expect(r.headers.get("set-cookie")).toBeNull();
    expect(calls).toEqual([]);
  });
  it("is a 404 locally without the variable", async () => {
    const { db, calls } = fakeDb(null);
    const r = await call(devLogin, new Request(`${LOCAL}/auth/dev-login?plan=premium`), env(db));
    expect(r.status).toBe(404);
    expect(calls).toEqual([]);
  });
  it("sets the tester's real plan in D1 and signs in", async () => {
    for (const [asked, saved] of [["premium", "premium"], ["free", "free"], ["gold", "free"]]) {
      const { db, calls } = fakeDb(null);
      const r = await call(devLogin, new Request(`${LOCAL}/auth/dev-login?plan=${asked}`), env(db, { DEV_TEST_MODE: "1" }));
      expect(r.status).toBe(302);
      expect(r.headers.get("location")).toBe("/me/");
      expect(calls[0].sql).toContain("INSERT INTO users");
      expect(calls[0].params).toEqual([DEV_STEAM_ID, saved]);
      const set: string[] = (r.headers as unknown as { getSetCookie(): string[] }).getSetCookie();
      expect(set.some((c) => c.startsWith("wpa_session="))).toBe(true);
      expect(set.some((c) => c.startsWith("wpa_hint=1"))).toBe(true);
    }
  });
});

describe("/api/games in dev mode", () => {
  afterEach(() => vi.unstubAllGlobals());
  const ask = async (plan: string, url: string, extra: Record<string, unknown> = { DEV_TEST_MODE: "1" }) => {
    const { db, calls } = fakeDb(plan);
    const fetch = vi.fn(async () => new Response("{}"));
    vi.stubGlobal("fetch", fetch);
    const cookie = `wpa_session=${await makeSession(SECRET, DEV_STEAM_ID)}`;
    const r = await call(games, new Request(url, { headers: { cookie } }), env(db, extra));
    return { r, calls, fetch };
  };
  it("premium gets 20 fixture games, with no STRATZ call and no cache write", async () => {
    const { r, calls, fetch } = await ask("premium", `${LOCAL}/api/games`);
    const body = (await r.json()) as { plan: string; total: number; games: { id: number }[] };
    expect(body.plan).toBe("premium");
    expect(body.total).toBe(20);
    expect(body.games.map((g) => g.id)).toEqual(fixture.games.slice(0, 20).map((g) => g.id));
    expect(fetch).not.toHaveBeenCalled();
    expect(calls.filter((c) => !c.sql.includes("FROM users"))).toEqual([]);
  });
  it("free gets one game through the same gate", async () => {
    const { r } = await ask("free", `${LOCAL}/api/games`);
    const body = (await r.json()) as { plan: string; total: number; games: unknown[] };
    expect([body.plan, body.total, body.games.length]).toEqual(["free", 20, 1]);
  });
  it("a deployed host with the variable set still needs STRATZ (no fixture)", async () => {
    const { r } = await ask("premium", "https://secretstats.co.uk/api/games");
    expect(r.status).toBe(503);   // no relay or token in this env: the normal path, not the fixture
  });
  it("the fixture has 24 games across the five test heroes", () => {
    const count = (h: number) => fixture.games.filter((g) => g.hero === h).length;
    expect(fixture.games.length).toBe(24);
    expect([count(8), count(26), count(14), count(1), count(74)]).toEqual([8, 6, 4, 3, 3]);
  });
});
