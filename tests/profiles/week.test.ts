import { describe, it, expect } from "vitest";
import { onRequestGet as games, CACHE_VERSION } from "../../functions/api/games";
import type { HabitData } from "../../functions/_lib/habit";
import type { Game } from "../../functions/_lib/stratz";
import { makeSession } from "../../functions/_lib/session";
import patch from "../../config/patch_window.json";
// @ts-expect-error plain browser script, loaded for its exported functions
import report from "../../site/static/report.js";

const { weekSummary, weekList } = globalThis as unknown as Record<string, (...a: unknown[]) => any>;
const DAY = 86400, NOW = patch.min_start_time + 40 * DAY;
const g = (age: number, won = true, buy = 16, id = 1000 + age * 10): Game => ({
  id, start: NOW - Math.round(age * DAY), duration: 2400, won, hero: 8, position: 1, kda: [1, 2, 3], enemies: [14],
  buys: [[1, buy * 60], [2, 30 * 60]],
});
const sum = (list: Game[], full = false, start: number = patch.min_start_time) => weekSummary(list, NOW, full, start);
const say = (list: Game[], full = false, start?: number) => {
  const l = report.weekLines(sum(list, full, start), null);
  return l ? [...l.weeks.map((w: Record<string, string>) => `${w.label}: ${[w.games, w.won].filter(Boolean).join(", ")}.`), l.note].join(" ").trim() : undefined;
};

describe("your week", () => {
  it("counts a game exactly 7 days old once, in the older week", () => {
    expect(say([g(1), g(7, false), g(14)])).toBe("Last 7 days: 1 game, 1 won. 7 days before: 1 game, 0 won.");
  });
  it("never shows a cut week as a full one", () => {
    expect(say([g(1), g(10)], true)).toBe("Last 7 days: 1 game, 1 won. From your latest 20 games, so the week before isn't shown.");
    expect(say([g(1), g(2, false)], true)).toBe("Your latest games: 2 games, 1 won. All in the last 7 days, so the week before isn't shown.");
    expect(say([g(1), g(15)], true)).toBe("Last 7 days: 1 game, 1 won. 7 days before: no games.");
    expect(say([g(1)], false, NOW - 10 * DAY)).toContain("goes back past this patch");
    expect(say([g(1)], false, NOW - 3 * DAY)).toMatch(/^Since the patch: 1 game/);
    expect(weekList([g(1), g(16), g(23)], NOW, true, 0).map((w: { cut: string | null }) => w.cut)).toEqual([null, null, null, "games"]);
  });
  it("hides the card with no games, keeps the week before when only the last is empty", () => {
    expect(say([])).toBeUndefined();
    expect(say([g(20)])).toBeUndefined();
    expect(say([g(9)])).toBe("Last 7 days: no games. 7 days before: 1 game, 1 won.");
  });
  it("shows the item only with 3+ games in the week, and no verdict words", () => {
    const habit = { last: { late: 2, of: 5 }, before: { late: 3, of: 4 } };
    const s = { ...sum([g(1), g(9)]), habit };
    expect(report.weekLines(s, "Battle Fury").habit).toBe("Battle Fury late 2\u00a0of\u00a05 (before: 3\u00a0of\u00a04)");
    expect(JSON.stringify(report.weekLines(s, "x"))).not.toMatch(/improved|better|worse/i);
    const two = weekSummary([g(1), g(2), g(3), g(8), g(9)], NOW, false, 0, (l: Game[]) => ({ late: 1, of: l.length }));
    expect(two.habit).toEqual({ last: { late: 1, of: 3 }, before: undefined });
  });
  it("gives founders every core item by hero, week by week, past 20 games", () => {
    const D = { items: { treads: ["Treads"], bkb: ["BKB"] } };
    const R = { ids: { 1: "treads", 2: "bkb" }, parts: {}, pos_minutes: { "8:1:treads": [10, 500], "8:1:bkb": [30, 500] } };
    const list = Array.from({ length: 24 }, (_, i) => g(i * 0.5, true, i % 2 ? 16 : 10));
    const rows = report.weekRows(D, R, list, { at: NOW, full: true, patch: 0 });
    expect(rows.length).toBe(1);   // the second week goes back past the oldest game
    expect(rows[0].items).toEqual([{ hero: 8, key: "treads", late: 7, of: 14 }, { hero: 8, key: "bkb", late: 0, of: 14 }]);
    expect(report.oneItem(D, R, "bkb")(list)).toEqual({ late: 0, of: 24 });
  });
});

describe("/api/games week", () => {
  const secret = "x".repeat(32), id = "7656119" + "8000000001";
  const data: HabitData = { ids: { "1": "treads", "2": "bkb" }, parts: {}, pos_minutes: { "8:1:treads": [10, 500], "8:1:bkb": [30, 500] } };
  async function ask(plan: string, age = 0) {
    const now = Math.floor(Date.now() / 1000);
    const list = [1, 2, 3, 8, 9, 10].map((d) => ({ ...g(0, d < 8, 16, 500 + d), start: now - d * DAY }));
    const history = { v: CACHE_VERSION, since: patch.min_start_time, private: false, games: list };
    const db = { prepare: (sql: string) => ({ bind: () => ({
      first: async () => sql.includes("FROM users") ? { plan } : { data: JSON.stringify(history), fetched_at: now - age, tried_at: now },
    }) }) };
    const env = { SESSION_SECRET: secret, DB: db, STEAM_WEB_API_KEY: "k", STRATZ_TOKEN: "t",
                  ASSETS: { fetch: async () => new Response(JSON.stringify(data)) } };
    const request = new Request("https://secretstats.co.uk/api/games", { headers: { cookie: `wpa_session=${await makeSession(secret, id)}` } });
    return (await (await games({ request, env } as unknown as Parameters<typeof games>[0])).json()) as { week?: any };
  }
  it("free gets counts only: no buys, ids or second item", async () => {
    const { week } = await ask("free");
    expect(week.last).toEqual({ games: 3, won: 3 });
    expect(week.habit.last).toEqual({ late: 3, of: 3 });
    expect(JSON.stringify(week)).not.toMatch(/bkb|treads|buys|50[0-9]/);
  });
  it("founders get only the clock, and a stale report has no week", async () => {
    expect(Object.keys((await ask("premium")).week)).toEqual(["at", "full", "patch"]);
    expect((await ask("free", 7 * 3600)).week).toBeUndefined();
  });
});
