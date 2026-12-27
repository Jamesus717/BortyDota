import { describe, it, expect } from "vitest";
import { onRequestGet as games, CACHE_VERSION } from "../../functions/api/games";
import { freeTarget } from "../../functions/_lib/habit";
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
async function ask(plan: string, query: string, cached = history) {
  const db = { prepare: (sql: string) => ({ bind: () => ({
    first: async () => sql.includes("FROM users") ? { plan }
      : { data: JSON.stringify(cached), fetched_at: Math.floor(Date.now() / 1000), tried_at: 0 },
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
    expect((await ask("premium", `?since=${t0 + 200}`)).since).toEqual({ games: 2, won: 1, habit: { late: 1, of: 2 } });
    expect((await ask("free", `?since=${t0 + 200}`)).since).toEqual({ games: 2, won: 1, habit: { late: 1, of: 1 } });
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
    expect(since).toEqual({ games: 4, won: 3, habit: { late: 1, of: 1 } });
  });
  it("tells free nothing about which locked game had the late item", async () => {
    // Same habit totals (late in 3 of 4), but a different locked game is the one on time.
    const other = { ...history, games: [game(400, true, 16), game(300, false, 16), game(200, true, 12), game(100, true, 16)] };
    for (const at of [0, 100, 200, 300, 400]) {
      const q = `?since=${t0 + at}`, one = (await ask("free", q)).since;
      expect((await ask("free", q, other)).since).toEqual(one);
      expect((one as { habit?: object }).habit).toEqual(at < 400 ? { late: 1, of: 1 } : undefined);
    }
  });
});

describe("last visit", () => {
  const now = 1_800_000_000, hour = 3600;
  const pair = (at: number, newest: number) => ({ at, newest });
  const report_ = (...starts: number[]) => ({ games: starts.map((start) => ({ start })) });
  it("treats junk and the old format as a first visit", () => {
    for (const raw of [null, "nonsense", "null", "7", JSON.stringify({ at: now - 90 * hour, since: null }),
                       JSON.stringify(pair(now + hour, 5)), JSON.stringify(pair(now - hour, -5))]) {
      expect(report.visit(raw, now)).toEqual({ at: now, newest: null, prev: null });
    }
  });
  it("saves nothing for a report with no games, and counts free's locked games as shown", () => {
    const first = report.visit(null, now);
    expect(report.seenAfter(first, report_())).toBeNull();
    expect(report.seenAfter(first, { ...report_(10), locked: [{ start: 30 }] }).newest).toBe(30);
  });
  it("keeps both values of the visit before on a reload within 6 hours", () => {
    const raw = JSON.stringify({ ...pair(now - 5 * hour, 500), prev: pair(now - 90 * hour, 100) });
    expect(report.visit(raw, now).prev).toEqual(pair(now - 90 * hour, 100));
    expect(report.visit(raw, now + 2 * hour).prev).toEqual(pair(now - 5 * hour, 500));
  });
  it("counts a game that reached the report late exactly once", () => {
    // Visit 1 shows the game from 30h ago. The one from 2h before that visit isn't in the cached report yet.
    const shown = now - 30 * hour, late = now - 2 * hour;
    const one = report.seenAfter(report.visit(null, now), report_(shown));
    const two = report.visit(JSON.stringify(one), now + 24 * hour);
    expect(late > two.prev.newest).toBe(true);   // new, though it started before visit 1
    const kept = report.seenAfter(two, report_(late, shown));
    const three = report.visit(JSON.stringify(kept), now + 48 * hour);
    expect(late > three.prev.newest).toBe(false);
  });
});

describe("since line", () => {
  const now = Date.UTC(2026, 11, 24, 12) / 1000, tuesday = now - 2 * 86400;
  const line = (block: unknown, total = 20, since = tuesday) => report.sinceText(block, total, "BKB", since, now);
  it("words one game and many", () => {
    expect(line({ games: 6, won: 4, habit: { late: 1, of: 3 } }))
      .toBe("Since Tuesday: 6 new games, 4 won. BKB later than usual in 1 of 3.");
    // Free counts the habit only in the one game it can open, and the line says so.
    const free = (late: number) => report.sinceText({ games: 6, won: 4, habit: { late, of: 1 } }, 20, "BKB", tuesday, now, true);
    expect(free(1)).toBe("Since Tuesday: 6 new games, 4 won. BKB was later than usual in the full game in your free report.");
    expect(free(0)).toBe("Since Tuesday: 6 new games, 4 won. BKB was not later than usual in the full game in your free report.");
    expect(line({ games: 1, won: 0 })).toBe("Since Tuesday: 1 new game, 0 won.");
  });
  it("says nothing with no new games, and doesn't overclaim when all 20 are new", () => {
    expect(line({ games: 0, won: 0 })).toBe("");
    expect(line(undefined)).toBe("");
    expect(line({ games: 20, won: 9 })).toBe("Since Tuesday: your latest 20 games are all new, 9 won.");
    expect(line({ games: 2, won: 1 }, 2, now - 30 * 86400)).toBe("Since 24 November: 2 new games, 1 won.");
  });
});

describe("free timing target", () => {
  it("is one item with no buys or ids, and only for free", async () => {
    // treads: games at 16, 12, 16, 16 minutes against a usual 10
    expect((await ask("free", "")).target).toEqual(
      { hero: 8, pos: 1, key: "treads", usual: 10, you: 16, games: 4, late: true });
    expect(await ask("premium", "")).not.toHaveProperty("target");
  });
  it("picks the biggest gap on the most played hero, and needs 3 games, a usual minute and a role", () => {
    const data = { ids: { "1": "a", "2": "b" }, parts: {}, pos_minutes: { "8:1:a": [10, 500], "8:1:b": [20, 500],
      "9:1:a": [1, 500] } as Record<string, [number, number]> };
    const of = (hero: number, position: number | null, n: number) => Array.from({ length: n }, (_, i) =>
      ({ ...game(i, true, 0), hero, position, buys: [[1, 12 * 60], [2, 29 * 60]] })) as unknown as Parameters<typeof freeTarget>[1];
    expect(freeTarget(data, [...of(8, 1, 4), ...of(9, 1, 3)])).toEqual(
      { hero: 8, pos: 1, key: "b", usual: 20, you: 29, games: 4, late: true });
    expect(freeTarget(data, of(8, 1, 2))).toBeUndefined();
    expect(freeTarget(data, of(8, null, 4))).toBeUndefined();
    expect(freeTarget({ ...data, pos_minutes: {} }, of(8, 1, 4))).toBeUndefined();
  });
});
