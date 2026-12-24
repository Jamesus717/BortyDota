import { describe, it, expect } from "vitest";
import { onRequestGet as games, CACHE_VERSION } from "../../functions/api/games";
import { makeSession } from "../../functions/_lib/session";
import patch from "../../config/patch_window.json";
// @ts-expect-error plain browser script, loaded for its pure functions
import report from "../../site/static/report.js";

const secret = "x".repeat(32), t0 = patch.min_start_time;
const game = (id: number, won: boolean, minute: number) => ({
  id, start: t0 + id, duration: 2400, won, hero: 8, position: 1, kda: [1, 2, 3], enemies: [14], buys: [[1, minute * 60]],
});
const history = { v: CACHE_VERSION, since: t0, private: false,
                  games: [game(400, true, 16), game(300, false, 12), game(200, true, 16), game(100, true, 16)] };
const file = JSON.stringify({ ids: { "1": "treads" }, parts: {}, pos_minutes: { "8:1:treads": [10, 500] } });

/** One answer from a cached report; no STRATZ is stubbed, so a call to it would fail the test. */
async function ask(plan: string, query: string) {
  const db = { prepare: (sql: string) => ({ bind: () => ({
    first: async () => sql.includes("FROM users") ? { plan }
      : { data: JSON.stringify(history), fetched_at: Math.floor(Date.now() / 1000), tried_at: 0 },
  }) }) };
  const env = { SESSION_SECRET: secret, DB: db, STEAM_WEB_API_KEY: "k", STRATZ_TOKEN: "t",
                ASSETS: { fetch: async () => new Response(file) } };
  const request = new Request(`https://secretstats.co.uk/api/games${query}`,
    { headers: { cookie: `wpa_session=${await makeSession(secret, "7656119" + "8000000001")}` } });
  const res = await games({ request, env } as unknown as Parameters<typeof games>[0]);
  return (await res.json()) as Record<string, unknown>;
}

describe("/api/games?since=", () => {
  it("counts the newer games and the habit item in them", async () => {
    for (const plan of ["free", "premium"]) {
      expect((await ask(plan, `?since=${t0 + 200}`)).since).toEqual({ games: 2, won: 1, habit: { late: 1, of: 2 } });
    }
    expect((await ask("free", `?since=${t0 + 400}`)).since).toEqual({ games: 0, won: 0 });
  });
  it("ignores a missing, junk or future value", async () => {
    for (const q of ["", "?since=", "?since=abc", "?since=1.5", "?since=-1", "?since=1e9", "?since=9999999999"]) {
      expect(await ask("free", q)).not.toHaveProperty("since");
    }
  });
  it("gives free nothing private beyond the usual answer", async () => {
    const { since, ...rest } = await ask("free", `?since=${t0}`);
    const { fetched_at: a, ...withIt } = rest, { fetched_at: b, ...without } = await ask("free", "");
    expect(withIt).toEqual(without);
    expect(since).toEqual({ games: 4, won: 3, habit: { late: 3, of: 4 } });
  });
});

describe("last visit", () => {
  const now = 1_800_000_000, hour = 3600;
  const saved = (at: unknown, since: unknown = null) => JSON.stringify({ at, since });
  it("starts fresh on a first visit or junk", () => {
    for (const raw of [null, "nonsense", "null", "7", saved("x"), saved(now + hour), saved(-5)]) {
      expect(report.visit(raw, now)).toEqual({ at: now, since: null });
    }
  });
  it("keeps the older time on a reload within 6 hours, then moves on", () => {
    const raw = saved(now - 5 * hour, now - 90 * hour);
    expect(report.visit(raw, now)).toEqual({ at: now - 5 * hour, since: now - 90 * hour });
    expect(report.visit(raw, now + 2 * hour)).toEqual({ at: now + 2 * hour, since: now - 5 * hour });
  });
});

describe("since line", () => {
  const now = Date.UTC(2026, 11, 24, 12) / 1000, tuesday = now - 2 * 86400;
  const line = (block: unknown, total = 20, since = tuesday) => report.sinceText(block, total, "BKB", since, now);
  it("words one game and many", () => {
    expect(line({ games: 6, won: 4, habit: { late: 1, of: 3 } }))
      .toBe("Since Tuesday: 6 new games, 4 won. BKB later than usual in 1 of 3.");
    expect(line({ games: 1, won: 0 })).toBe("Since Tuesday: 1 new game, 0 won.");
  });
  it("says nothing with no new games, and doesn't overclaim when all 20 are new", () => {
    expect(line({ games: 0, won: 0 })).toBe("");
    expect(line(undefined)).toBe("");
    expect(line({ games: 20, won: 9 })).toBe("Since Tuesday: your latest 20 games are all new, 9 won.");
    expect(line({ games: 2, won: 1 }, 2, now - 30 * 86400)).toBe("Since 24 November: 2 new games, 1 won.");
  });
});
