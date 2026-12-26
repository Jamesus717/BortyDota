import { describe, it, expect } from "vitest";
import { onRequestGet as games, CACHE_VERSION } from "../../functions/api/games";
import { habit, LATE_MINUTES, type HabitData } from "../../functions/_lib/habit";
import type { Game } from "../../functions/_lib/stratz";
import { makeSession } from "../../functions/_lib/session";
import patch from "../../config/patch_window.json";
// @ts-expect-error plain browser script, loaded for its exported constant
import report from "../../site/static/report.js";

const data: HabitData = {
  ids: { "1": "treads", "2": "bkb", "3": "ogre" },
  parts: { bkb: ["ogre"] },
  pos_minutes: { "8:1:treads": [10, 500], "8:1:bkb": [20, 500], "8:1:ogre": [8, 500] },
};
/** A game with [item id, minute] buys. */
const game = (id: number, buys: [number, number][], position: number | null = 1): Game => ({
  id, start: patch.min_start_time + id, duration: 2400, won: true, hero: 8, position, kda: [1, 2, 3], enemies: [14],
  buys: buys.map(([item, m]) => [item, m * 60]),
});

describe("habit rule", () => {
  it("uses the same lateness limit as the report page", () => {
    expect(LATE_MINUTES).toBe(report.LATE_MINUTES);
  });
  it("counts late games for the item, and only the late ones in the average", () => {
    const got = habit(data, [game(1, [[1, 15]]), game(2, [[1, 17]]), game(3, [[1, 12]])]);
    expect(got).toEqual({ key: "treads", late: 2, of: 3, minutes: 6, looked: 3, ids: [1, 2] });
  });
  it("breaks a tie on the bigger average delay", () => {
    const list = [1, 2, 3].map((id) => game(id, [[1, 14], [2, 30]]));
    expect(habit(data, list)?.key).toBe("bkb");
  });
  it("says nothing on thin samples, missing position, or nothing late", () => {
    expect(habit(data, [game(1, [[1, 20]]), game(2, [[1, 20]])])).toBeNull();                   // bought in 2 games only
    expect(habit(data, [1, 2, 3].map((id) => game(id, [[1, 20]], null)))).toBeNull();           // no position
    expect(habit(data, [1, 2, 3].map((id) => game(id, [[1, 20]], 2)))).toBeNull();              // no sample for pos 2
    expect(habit(data, [1, 2, 3].map((id) => game(id, [[1, 12]])))).toBeNull();                 // 2 min behind: not late
    expect(habit(data, [20, 10, 10, 10, 20].map((m, id) => game(id, [[1, m === 20 ? 20 : 10]])))).toBeNull();  // 2 of 5
  });
  it("skips a part built straight into its bigger item", () => {
    expect(habit(data, [1, 2, 3].map((id) => game(id, [[3, 20], [2, 20]])))).toBeNull();
  });
});

describe("/api/games habit", () => {
  const secret = "x".repeat(32), id = "7656119" + "8000000001";
  // An old cached row: same cache version and shape as before this change.
  const history = { v: CACHE_VERSION, since: patch.min_start_time, private: false,
                    games: [game(101, [[1, 12]]), game(102, [[1, 16]]), game(103, [[1, 16]])] };
  async function ask(plan: string, assets?: () => Promise<Response>) {
    const db = { prepare: (sql: string) => ({ bind: () => ({
      first: async () => sql.includes("FROM users") ? { plan }
        : { data: JSON.stringify(history), fetched_at: Math.floor(Date.now() / 1000), tried_at: 0 },
    }) }) };
    const env = { SESSION_SECRET: secret, DB: db, STEAM_WEB_API_KEY: "k", STRATZ_TOKEN: "t", ASSETS: assets && { fetch: assets } };
    const request = new Request("https://secretstats.co.uk/api/games",
      { headers: { cookie: `wpa_session=${await makeSession(secret, id)}` } });
    const res = await games({ request, env } as unknown as Parameters<typeof games>[0]);
    expect(res.status).toBe(200);
    return (await res.json()) as { games: { id: number }[]; habit?: Record<string, unknown> };
  }
  const file = async () => new Response(JSON.stringify(data));

  it("free gets summary numbers only: nothing about the locked games", async () => {
    const body = await ask("free", file);
    expect(body.habit).toEqual({ key: "treads", late: 2, of: 3, minutes: 6, looked: 3 });
    expect(body.games.map((g) => g.id)).toEqual([101]);
    JSON.stringify(body, (_key, value) => {   // no field anywhere is a locked game id (times may contain the digits)
      expect([102, 103, "102", "103"]).not.toContain(value);
      return value;
    });
  });
  it("founders also get the game ids", async () => {
    expect((await ask("premium", file)).habit?.ids).toEqual([102, 103]);
  });
  it("free gets one weekly challenge as counts only; founders none", async () => {
    const got = (await ask("free", file)) as { challenge?: unknown };
    expect(got.challenge).toEqual({ hero: 8, pos: 1, key: "treads", minute: 10, made: expect.any(Number), of: expect.any(Number), run: 0 });
    expect(await ask("premium", file)).not.toHaveProperty("challenge");
  });
  it("answers as before when report.json is missing, broken or slow", async () => {
    for (const assets of [undefined, async () => new Response("no", { status: 404 }),
                          async () => new Response("<html>"), () => new Promise<Response>(() => {})]) {
      const body = await ask("free", assets);
      expect(body.games.length).toBe(1);
      expect(body).not.toHaveProperty("habit");
    }
  });
});
