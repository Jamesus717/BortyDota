import { describe, it, expect, vi, afterEach } from "vitest";
import { onRequestGet as games, dailyCap, source, CACHE_VERSION } from "../../functions/api/games";
import { accountId, fetchHistory, toGame, StratzError, QUERY } from "../../functions/_lib/stratz";
import { makeSession } from "../../functions/_lib/session";
import patch from "../../config/patch_window.json";

const SECRET = "x".repeat(32);
const ID = "7656119" + "8000000001";

const match = (id: number, start: number, buys: [number, number][] = [[1, 900]]) => ({
  id, startDateTime: start, durationSeconds: 2400, didRadiantWin: false,
  players: [{ heroId: 8, isRadiant: false, position: "POSITION_1", kills: 9, deaths: 2, assists: 11,
              stats: { itemPurchases: buys.map(([itemId, time]) => ({ itemId, time })) } }],
});
const sides = [{ heroId: 8, isRadiant: false }, { heroId: 5, isRadiant: false }, { heroId: 14, isRadiant: true }, { heroId: 26, isRadiant: true }];
const game = (m: ReturnType<typeof match>) => toGame(m, sides)!;
const reply = (matches: { id: number }[], anonymous = false) => new Response(JSON.stringify({ data: {
  mine: { steamAccount: { isAnonymous: anonymous }, matches },
  sides: { matches: matches.map((m) => ({ id: m.id, players: sides })) },
} }));

type Row = { data: string | null; fetched_at: number; tried_at: number };

/** A fake D1 holding one user and one report_cache row. */
function fakeDb(plan: string | null, opts: { row?: Row; noTable?: boolean; noWrite?: boolean; calls?: number } = {}) {
  const state = { row: opts.row ?? null as Row | null, calls: opts.calls ?? 0 };
  const db = {
    prepare: (sql: string) => ({
      bind: (...p: unknown[]) => ({
        first: async () => {
          if (sql.includes("FROM users")) return plan ? { plan } : null;
          if (opts.noTable) throw new Error("no such table: report_cache");
          return state.row;
        },
        run: async () => {
          if (sql.startsWith("INSERT INTO report_calls")) {
            if (state.calls >= (p[1] as number)) return { meta: { changes: 0 } };
            state.calls++;
            return { meta: { changes: 1 } };
          }
          if (sql.startsWith("UPDATE report_calls")) {
            if (state.calls > 0) state.calls--;
            return { meta: { changes: 1 } };
          }
          if (opts.noWrite && sql.startsWith("UPDATE report_cache SET data")) throw new Error("D1_ERROR");
          if (sql.startsWith("INSERT")) {
            const r = state.row;
            if (r && r.tried_at > r.fetched_at && r.tried_at > (p[2] as number)) return { meta: { changes: 0 } };
            state.row = { data: r?.data ?? null, fetched_at: r?.fetched_at ?? 0, tried_at: p[1] as number };
          }
          if (sql.startsWith("UPDATE report_cache SET tried_at")) state.row!.tried_at = state.row!.fetched_at;
          else if (sql.startsWith("UPDATE")) state.row = { data: p[1] as string, fetched_at: p[2] as number, tried_at: p[2] as number };
          return { meta: { changes: 1 } };
        },
      }),
    }),
  };
  return { db: db as unknown as D1Database, state };
}

const env = (db: D1Database, extra: Record<string, unknown> = {}) =>
  ({ DB: db, SESSION_SECRET: SECRET, STEAM_WEB_API_KEY: "k", STRATZ_TOKEN: "t", ...extra });

async function call(e: Record<string, unknown>, signedIn = true, url = "https://x.test/api/games") {
  const headers = signedIn ? { cookie: `wpa_session=${await makeSession(SECRET, ID)}` } : undefined;
  const r = await (games as unknown as (c: unknown) => Promise<Response>)({ request: new Request(url, { headers }), env: e });
  return { status: r.status, body: (await r.json()) as any };
}

const now = () => Math.floor(Date.now() / 1000);
const cachedRow = (age: number, ids = [30, 20, 10]): Row => ({
  data: JSON.stringify({ v: CACHE_VERSION, since: patch.min_start_time, private: false,
                         games: ids.map((id) => game(match(id, id))) }),
  fetched_at: now() - age, tried_at: now() - age,
});

afterEach(() => vi.unstubAllGlobals());

describe("STRATZ history", () => {
  it("turns a SteamID64 into the account id without losing precision", () => {
    expect(accountId("7656119" + "8000000001")).toBe(39734273);
    expect(accountId("7656119" + "7960265729")).toBe(1);
  });
  it("keeps the player's side, enemies and the first buy of each item", () => {
    const g = game(match(1, 100, [[44, 50], [1, 900], [44, 20]]));
    expect(g).toMatchObject({ won: true, hero: 8, position: 1, kda: [9, 2, 11], enemies: [14, 26] });
    expect(g.buys).toEqual([[44, 20], [1, 900]]);
  });
  it("asks only for the player's own parsed ranked All Pick games since the patch", async () => {
    const f = vi.fn(async () => reply([match(1, 100), match(2, 200)]));
    const h = await fetchHistory("t", ID, 123, f as unknown as typeof fetch);
    const [, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    const body = JSON.parse(init.body as string);
    expect(body.variables).toEqual({ id: 39734273, since: 123, take: 20 });
    expect(body.query).toContain("gameModeIds: [22]");
    expect(h.games.map((g) => g.id)).toEqual([2, 1]);
  });
  it("never stores matches it couldn't read the enemy team of", async () => {
    const noSides = (async () => new Response(JSON.stringify({ data: { mine: { matches: [match(1, 100)] }, sides: { matches: [] } } }))) as typeof fetch;
    await expect(fetchHistory("t", ID, 0, noSides)).rejects.toThrow("unreadable");
  });
  it("marks a private profile, and throws on errors", async () => {
    expect(await fetchHistory("t", ID, 0, (async () => reply([], true)) as typeof fetch)).toEqual({ private: true, games: [] });
    await expect(fetchHistory("t", ID, 0, (async () => new Response("no", { status: 429 })) as typeof fetch)).rejects.toThrow(StratzError);
    await expect(fetchHistory("t", ID, 0, (async () => new Response('{"errors":[{}]}')) as typeof fetch)).rejects.toThrow("GraphQL");
  });
});

describe("/api/games", () => {
  const stratz = (...matches: { id: number }[]) => {
    const f = vi.fn(async () => reply(matches));
    vi.stubGlobal("fetch", f);
    return f;
  };

  it("needs a session", async () => {
    expect((await call(env(fakeDb("premium").db), false)).status).toBe(401);
    expect((await call(env(fakeDb(null).db))).status).toBe(401);
  });

  it("gives a founder every game and caches the fetch", async () => {
    const f = stratz(match(1, 100), match(2, 200));
    const { db, state } = fakeDb("premium");
    const first = await call(env(db));
    expect(first.body).toMatchObject({ plan: "premium", total: 2, stale: false });
    expect(first.body.games).toHaveLength(2);
    const again = await call(env(db));
    expect(again.body.games).toHaveLength(2);
    expect(f).toHaveBeenCalledTimes(1);
    expect(state.row?.data).toBeTruthy();
  });

  it("gives a free account one game only: the newest with buys", async () => {
    stratz(match(3, 300, []), match(2, 200), match(1, 100));
    const r = await call(env(fakeDb("free").db));
    expect(r.body).toMatchObject({ plan: "free", total: 3 });
    expect(r.body.games.map((g: { id: number }) => g.id)).toEqual([2]);
    expect(JSON.stringify(r.body)).not.toContain('"id":1,');
  });

  it("leaks nothing but hero, won, start and K/D/A of a free account's locked games", async () => {
    stratz(match(3, 300, []), match(2, 200), match(1, 100));
    const { body } = await call(env(fakeDb("free").db));
    expect(Object.keys(body).sort()).toEqual(["enemies", "fetched_at", "games", "locked", "plan", "private", "stale", "total", "week"]);
    expect(body.locked.map((g: { start: number }) => g.start)).toEqual([300, 100]);
    for (const row of body.locked) expect(Object.keys(row).sort()).toEqual(["hero", "kda", "start", "won"]);
  });

  it("counts a free account's most met enemy on the server: id, counts, own hero and role only", async () => {
    stratz(match(3, 300, []), match(2, 200), match(1, 100));
    const { body } = await call(env(fakeDb("free").db));
    expect(body.enemies).toEqual({ of: 3, top: [{ id: 14, n: 3, won: 3, hero: 8, pos: 1 }] });
    for (const row of body.locked) expect(row).not.toHaveProperty("enemies");
  });

  it("sends no enemies when none was met 3 times, the profile is private, or the plan is premium", async () => {
    stratz(match(2, 200), match(1, 100));
    expect((await call(env(fakeDb("free").db))).body).not.toHaveProperty("enemies");
    vi.stubGlobal("fetch", vi.fn(async () => reply([], true)));
    expect((await call(env(fakeDb("free").db))).body).not.toHaveProperty("enemies");
    stratz(match(3, 300), match(2, 200), match(1, 100));
    expect((await call(env(fakeDb("premium").db))).body).not.toHaveProperty("enemies");
  });

  it("sends a founder no locked list", async () => {
    stratz(match(1, 100), match(2, 200));
    expect((await call(env(fakeDb("premium").db))).body).not.toHaveProperty("locked");
  });

  it("never looks up anyone but the signed-in player", async () => {
    const f = stratz(match(1, 100));
    await call(env(fakeDb("premium").db), true, "https://x.test/api/games?steam_id=7656119" + "8999999999");
    const [, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(JSON.parse(init.body as string).variables.id).toBe(accountId(ID));
  });

  it("gates a cached report by the current plan", async () => {
    const f = stratz();
    const row = cachedRow(60);
    expect((await call(env(fakeDb("free", { row }).db))).body.games).toHaveLength(1);
    expect((await call(env(fakeDb("premium", { row }).db))).body.games).toHaveLength(3);
    expect(f).not.toHaveBeenCalled();
  });

  it("calls STRATZ once when two loads arrive together", async () => {
    // STRATZ answers slowly, and both requests read the empty cache before either claims it.
    const f = vi.fn(async () => { await new Promise((done) => setTimeout(done, 30)); return reply([match(1, 100)]); });
    vi.stubGlobal("fetch", f);
    const { db } = fakeDb("premium");
    const both = await Promise.all([call(env(db)), call(env(db))]);
    expect(f).toHaveBeenCalledTimes(1);
    expect(both.map((r) => r.status).sort()).toEqual([200, 503]);
  });

  it("keeps a report for six hours", async () => {
    const f = stratz(match(1, 100));
    await call(env(fakeDb("premium", { row: cachedRow(5 * 3600) }).db));
    expect(f).not.toHaveBeenCalled();
    await call(env(fakeDb("premium", { row: cachedRow(7 * 3600) }).db));
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("serves old cached games and an old relay's answer without leads, and doesn't refetch for them", async () => {
    const f = stratz(match(1, 100));
    const old = await call(env(fakeDb("premium", { row: cachedRow(3600) }).db));
    expect(f).not.toHaveBeenCalled();
    expect("leads" in old.body.games[0]).toBe(false);
    const e = env(fakeDb("premium").db);
    await call(e);
    const again = await call(e);
    expect(f).toHaveBeenCalledTimes(1);
    expect("leads" in again.body.games[0]).toBe(false);
  });

  it("stops calling STRATZ at the daily cap: saved report, or try later", async () => {
    const f = stratz(match(1, 100));
    const used = { STRATZ_DAILY_CAP: "3" };
    const saved = await call(env(fakeDb("premium", { calls: 3, row: cachedRow(7 * 3600) }).db, used));
    expect(saved.body).toMatchObject({ stale: true, total: 3 });
    expect(await call(env(fakeDb("premium", { calls: 3 }).db, used))).toMatchObject({ status: 503, body: { error: "cap" } });
    expect(f).not.toHaveBeenCalled();
  });

  it("gives the counted call back when the relay is offline, and keeps the wait", async () => {
    const f = vi.fn(async () => new Response("", { status: 530 }));
    vi.stubGlobal("fetch", f);
    const { db, state } = fakeDb("free");
    const e = env(db, { STRATZ_RELAY_URL: "https://relay.x.test/report", STRATZ_RELAY_SECRET: "s", STRATZ_DAILY_CAP: "3" });
    for (let i = 0; i < 2; i++) {
      expect((await call(e)).body.error).toBe("offline");
      expect((await call(e)).body.error).toBe("busy");   // still inside the 60 s wait
      state.row!.tried_at -= 61;
    }
    expect([state.calls, f.mock.calls.length]).toEqual([0, 2]);
    f.mockImplementation(async () => reply([match(1, patch.min_start_time + 100)]));
    expect((await call(e)).status).toBe(200);
    expect(state.calls).toBe(1);
  });

  it("keeps the last third of the cap for founders", async () => {
    const f = stratz(match(1, 100));
    const used = { STRATZ_DAILY_CAP: "3" };
    expect((await call(env(fakeDb("free", { calls: 2 }).db, used))).status).toBe(503);
    expect((await call(env(fakeDb("premium", { calls: 2 }).db, used))).status).toBe(200);
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("doesn't hold a new founder back after a capped try as a free account", async () => {
    stratz(match(1, 100));
    const { db, state } = fakeDb("free", { calls: 2 });
    const used = { STRATZ_DAILY_CAP: "3" };
    expect((await call(env(db, used))).status).toBe(503);
    const founder = fakeDb("premium", { calls: 2, row: state.row! });
    expect((await call(env(founder.db, used))).status).toBe(200);
  });

  it("reads the cap setting, defaulting to 300", () => {
    expect([undefined, "", "lots", "-1"].map(dailyCap)).toEqual([300, 300, 300, 300]);
    expect(["0", "50"].map(dailyCap)).toEqual([0, 50]);
  });

  it("serves the old report when STRATZ fails, and waits before trying again", async () => {
    const f = vi.fn(async () => new Response("slow down", { status: 429 }));
    vi.stubGlobal("fetch", f);
    const { db } = fakeDb("premium", { row: cachedRow(7 * 3600) });
    expect((await call(env(db))).body).toMatchObject({ stale: true, total: 3 });
    expect((await call(env(db))).body).toMatchObject({ stale: true, total: 3 });
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("says busy when STRATZ fails and there's nothing saved", async () => {
    const f = vi.fn(async () => { throw new Error("down"); });
    vi.stubGlobal("fetch", f);
    const { db } = fakeDb("premium");
    expect(await call(env(db))).toMatchObject({ status: 503, body: { error: "busy" } });
    expect(await call(env(db))).toMatchObject({ status: 503, body: { error: "busy" } });
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("refuses without a token or the cache table, instead of calling STRATZ", async () => {
    const f = stratz(match(1, 100));
    expect((await call(env(fakeDb("premium").db, { STRATZ_TOKEN: undefined }))).status).toBe(503);
    expect((await call(env(fakeDb("premium", { noTable: true }).db))).status).toBe(503);
    expect(f).not.toHaveBeenCalled();
  });

  it("goes through the relay when it's set: secret header and the three numbers, no token, no query", async () => {
    const f = stratz(match(1, 100));
    const relay = { STRATZ_RELAY_URL: "https://relay.x.test/report", STRATZ_RELAY_SECRET: " r-secret " };
    const r = await call(env(fakeDb("premium").db, relay));
    expect(r.body).toMatchObject({ total: 1, stale: false });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit & { headers: Record<string, string> }];
    expect(url).toBe("https://relay.x.test/report");
    expect(init.headers["x-relay-secret"]).toBe("r-secret");
    expect(init.headers.authorization).toBeUndefined();
    expect(JSON.parse(init.body as string)).toEqual({ id: accountId(ID), since: patch.min_start_time, take: 20 });
  });

  it("picks the relay over the token, and needs both relay settings", () => {
    expect(source({ STRATZ_TOKEN: "t", STRATZ_RELAY_URL: "u", STRATZ_RELAY_SECRET: "s" })).toEqual({ relayUrl: "u", relaySecret: "s" });
    expect(source({ STRATZ_TOKEN: "t", STRATZ_RELAY_URL: "u" })).toBe("t");
    expect(source({ STRATZ_RELAY_URL: "u", STRATZ_RELAY_SECRET: " " })).toBeNull();
    expect(QUERY).toContain("lobbyTypeIds: [7], gameModeIds: [22]");
  });

  it("says offline when the relay can't be reached (tunnel down or PC off), saved report first", async () => {
    const relay = { STRATZ_RELAY_URL: "https://relay.x.test/report", STRATZ_RELAY_SECRET: "s" };
    vi.stubGlobal("fetch", vi.fn(async () => new Response("error code: 1033", { status: 530 })));
    expect(await call(env(fakeDb("premium").db, relay))).toMatchObject({ status: 503, body: { error: "offline" } });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("refused"); }));
    expect(await call(env(fakeDb("premium").db, relay))).toMatchObject({ status: 503, body: { error: "offline" } });
    expect((await call(env(fakeDb("premium", { row: cachedRow(7 * 3600) }).db, relay))).body).toMatchObject({ stale: true });
  });

  it("treats the relay's own errors (STRATZ timeout, cap, bad secret) as busy, not offline", async () => {
    const relay = { STRATZ_RELAY_URL: "https://relay.x.test/report", STRATZ_RELAY_SECRET: "s" };
    for (const status of [504, 429, 401]) {
      vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status, headers: { "x-relay": "1" } })));
      expect(await call(env(fakeDb("premium").db, relay))).toMatchObject({ status: 503, body: { error: "busy" } });
    }
  });

  const counted = async (headers: Record<string, string>) => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 429, headers })));
    const { db, state } = fakeDb("free");
    const r = await call(env(db, { STRATZ_RELAY_URL: "https://relay.x.test/report", STRATZ_RELAY_SECRET: "s" }));
    expect(r).toMatchObject({ status: 503, body: { error: "busy" } });
    return state.calls;
  };

  it("gives the counted call back when the relay itself refuses", async () => {
    expect(await counted({ "x-relay": "1", "x-relay-unsent": "1" })).toBe(0);
  });

  it("keeps the count when the relay forwards STRATZ's own 429", async () => {
    expect(await counted({ "x-relay": "1" })).toBe(1);
  });
});

describe("D1 write error after a good fetch", () => {
  it("logs it and still returns the games", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => reply([match(1, patch.min_start_time + 1)])));
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    const { status, body } = await call(env(fakeDb("premium", { noWrite: true }).db));
    expect(status).toBe(200);
    expect(body.games).toHaveLength(1);
    expect(log).toHaveBeenCalledWith("[report] report_cache write failed");
    log.mockRestore();
  });
});

describe("lead at each buy", () => {
  const leads = Array.from({ length: 41 }, (_, i) => i * 100);
  const at = (buys: [number, number][], extra: object, radiant = true) => {
    const m = match(1, 100, buys);
    m.players[0].isRadiant = radiant;
    const everyone = [...sides, { heroId: 99, isRadiant: !radiant }];
    return toGame({ ...m, durationSeconds: 2400, ...extra }, everyone)!;
  };
  const buys: [number, number][] = [[1, -60], [2, 125], [3, 2400]];

  it("keeps one value per buy, seen from the player's side", () => {
    expect(at(buys, { radiantNetworthLeads: leads }).leads).toEqual([0, 200, 4000]);
    expect(at(buys, { radiantNetworthLeads: leads }, false).leads).toEqual([0, -200, -4000]);
  });

  it("uses the last value for a buy in the final part minute", () => {
    expect(at(buys, { radiantNetworthLeads: leads.slice(0, 40) }).leads).toEqual([0, 200, 3900]);
  });

  it("leaves the field out when the array is missing, short or has a hole (old relay)", () => {
    for (const radiantNetworthLeads of [undefined, null, [], leads.slice(0, 10), leads.map(() => null)]) {
      expect("leads" in at(buys, { radiantNetworthLeads })).toBe(false);
    }
  });

  it("asks STRATZ for it", () => {
    expect(QUERY).toContain("radiantNetworthLeads");
  });
});
