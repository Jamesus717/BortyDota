import { describe, it, expect, vi, afterEach } from "vitest";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { onRequestGet as history } from "../../functions/api/history";
import { onRequestGet as games } from "../../functions/api/games";
import { onRequestGet as callback } from "../../functions/auth/steam/callback";
import { onRequestPost as webhook } from "../../functions/api/stripe-webhook";
import { FOUNDER_PRICE } from "../../functions/_lib/billing";
import { signStripePayload } from "../../functions/_lib/stripe";
import { HISTORY_MAX, parseRows, pruneHistory, saveHistory } from "../../functions/_lib/history";
import { makeSession } from "../../functions/_lib/session";
import { DEV_STEAM_ID } from "../../functions/_lib/dev";
import type { Game } from "../../functions/_lib/stratz";
import fixture from "../../functions/_lib/dev_games.json";
import patch from "../../config/patch_window.json";

// Hero pool coach history (premium feature 2). The SQL runs for real on Node's built-in SQLite (node:sqlite),
// through a small D1-shaped wrapper, with db/schema.sql loaded. No Stripe, no STRATZ, no relay.
// require, not import: vite can't resolve node:sqlite (too new for its built-in list).
const { DatabaseSync } = createRequire(import.meta.url)("node:sqlite") as typeof import("node:sqlite");
const SECRET = "x".repeat(32);
const ID = "7656119" + "8000000001";
const OTHER = "7656119" + "8000000002";
const since: number = patch.min_start_time;

/** D1's prepare/bind/first/all/run/batch on top of node:sqlite. D1's ?1 params become SQLite's ?1 too. */
function sqliteD1(schema = true) {
  const raw = new DatabaseSync(":memory:");
  if (schema) raw.exec(readFileSync("db/schema.sql", "utf-8"));
  const stmt = (sql: string, params: unknown[] = []) => ({
    sql, params,
    bind: (...p: unknown[]) => stmt(sql, p),
    first: async <T>() => (raw.prepare(sql).get(...params) ?? null) as T | null,
    all: async <T>() => ({ results: raw.prepare(sql).all(...params) as T[] }),
    run: async () => ({ meta: { changes: Number(raw.prepare(sql).run(...params).changes) } }),
  });
  const db = {
    prepare: (sql: string) => stmt(sql),
    batch: async (list: ReturnType<typeof stmt>[]) => {
      raw.exec("BEGIN");
      try {
        const out = [];
        for (const s of list) out.push(await s.run());
        raw.exec("COMMIT");
        return out;
      } catch (err) {
        raw.exec("ROLLBACK");
        throw err;
      }
    },
  };
  return { db: db as unknown as D1Database, raw };
}

const game = (id: number, start: number, hero = 8): Game =>
  ({ id, start, duration: 2400, won: id % 2 === 0, hero, position: 1, kda: [1, 2, 3], enemies: [1, 2, 3, 4, 5], buys: [[1, 900]] });
const user = (raw: InstanceType<typeof DatabaseSync>, id: string, plan: string) =>
  raw.prepare("INSERT INTO users (steam_id, plan) VALUES (?1, ?2)").run(id, plan);
const count = (raw: InstanceType<typeof DatabaseSync>, id = ID) =>
  (raw.prepare("SELECT COUNT(*) AS n FROM game_history WHERE steam_id = ?1").get(id) as { n: number }).n;

const env = (db: D1Database, extra: Record<string, unknown> = {}) => ({ DB: db, SESSION_SECRET: SECRET, STEAM_WEB_API_KEY: "k", ...extra });
async function ask(h: unknown, db: D1Database, opts: { id?: string | null; url?: string; extra?: Record<string, unknown> } = {}) {
  const id = opts.id === undefined ? ID : opts.id;
  const headers = id ? { cookie: `wpa_session=${await makeSession(SECRET, id)}` } : undefined;
  const r = await (h as (c: unknown) => Promise<Response>)({
    request: new Request(opts.url ?? "https://x.test/api/history", { headers }), env: env(db, opts.extra),
  });
  return { status: r.status, body: (await r.json()) as any };
}

afterEach(() => vi.restoreAllMocks());

describe("sign-in keeps the saved name and avatar", () => {
  const signIn = async (db: D1Database, summary: () => Response) => {
    vi.stubGlobal("fetch", async (u: string) => (String(u).includes("openid") ? new Response("is_valid:true\n") : summary()));
    const back = "https://x.test/auth/steam/callback";
    const q = new URLSearchParams({
      "openid.mode": "id_res", "openid.op_endpoint": "https://steamcommunity.com/openid/login", "openid.return_to": back,
      "openid.claimed_id": `https://steamcommunity.com/openid/id/${ID}`, "openid.identity": `https://steamcommunity.com/openid/id/${ID}`,
      "openid.signed": "op_endpoint,claimed_id,identity,return_to,response_nonce", "openid.response_nonce": `${new Date().toISOString().slice(0, 19)}Zabc`,
    });
    await (callback as unknown as (c: unknown) => Promise<Response>)({ request: new Request(`${back}?${q}`), env: env(db) });
    vi.unstubAllGlobals();
  };
  const down = () => new Response("", { status: 500 });
  const profile = (personaname: string, avatarfull: string) => () => Response.json({ response: { players: [{ steamid: ID, personaname, avatarfull }] } });
  const saved = (raw: InstanceType<typeof DatabaseSync>) => ({ ...(raw.prepare("SELECT display_name, avatar_url FROM users WHERE steam_id = ?1").get(ID) as object) });

  it("survives a failed profile call, and a good one still updates it", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { db, raw } = sqliteD1();
    await signIn(db, down);
    expect(saved(raw)).toEqual({ display_name: null, avatar_url: null });
    await signIn(db, profile("Old", "https://a/old.jpg"));
    await signIn(db, down);
    expect(saved(raw)).toEqual({ display_name: "Old", avatar_url: "https://a/old.jpg" });
    await signIn(db, profile("New", "https://a/new.jpg"));
    expect(saved(raw)).toEqual({ display_name: "New", avatar_url: "https://a/new.jpg" });
  });
});

describe("saveHistory / pruneHistory", () => {
  it("upserts games, so a refetched game is one row, not two", async () => {
    const { db, raw } = sqliteD1();
    expect(await saveHistory(db, ID, [game(1, since + 10), game(2, since + 20)], since)).toBe(true);
    expect(await saveHistory(db, ID, [game(2, since + 20), game(3, since + 30)], since)).toBe(true);
    expect(count(raw)).toBe(3);
  });
  it("keeps only this patch and the newest 200 per player, and leaves other players alone", async () => {
    const { db, raw } = sqliteD1();
    await saveHistory(db, OTHER, [game(9, since + 5)], since);
    for (let i = 0; i < 11; i++) {
      await saveHistory(db, ID, Array.from({ length: 20 }, (_, j) => game(i * 20 + j + 100, since + i * 20 + j)), since);
    }
    await saveHistory(db, ID, [game(1, since - 1)], since);   // before the patch: never kept
    expect(count(raw)).toBe(HISTORY_MAX);
    const oldest = raw.prepare("SELECT MIN(start) AS s FROM game_history WHERE steam_id = ?1").get(ID) as { s: number };
    expect(oldest.s).toBe(since + 20);   // 220 saved, the 20 oldest went
    expect(count(raw, OTHER)).toBe(1);
  });
  it("prune drops everything of a player whose report row is gone (30 days without a visit)", async () => {
    const { db, raw } = sqliteD1();
    raw.prepare("INSERT INTO report_cache (steam_id, tried_at) VALUES (?1, 1)").run(ID);
    await saveHistory(db, ID, [game(1, since + 1)], since);
    await saveHistory(db, OTHER, [game(2, since + 1)], since);
    await pruneHistory(db, since);
    expect([count(raw), count(raw, OTHER)]).toEqual([1, 0]);
  });
  it("never throws when the table is missing (migration 0003 not run)", async () => {
    const { db } = sqliteD1(false);
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(await saveHistory(db, ID, [game(1, since + 1)], since)).toBe(false);
    await expect(pruneHistory(db, since)).resolves.toBeUndefined();
  });
  it("parseRows skips a broken row and sorts newest first", () => {
    const rows = [{ data: JSON.stringify(game(1, 10)) }, { data: "{" }, { data: JSON.stringify(game(2, 20)) }];
    expect(parseRows(rows).map((g) => g.id)).toEqual([2, 1]);
  });
});

describe("GET /api/history", () => {
  it("signed out → 401", async () => {
    const { db } = sqliteD1();
    expect((await ask(history, db, { id: null })).status).toBe(401);
  });
  it("free → 403 premium, and never reads the history table", async () => {
    const { db, raw } = sqliteD1();
    user(raw, ID, "free");
    await saveHistory(db, ID, [game(1, since + 1)], since);   // e.g. kept from when they were premium
    const r = await ask(history, db);
    expect(r).toEqual({ status: 403, body: { error: "premium" } });
  });
  it("membership ends: 403 and the games stay; pays again: the same games come back", async () => {
    const { db, raw } = sqliteD1();
    raw.prepare("INSERT INTO users (steam_id, plan, stripe_customer_id) VALUES (?1, 'premium', 'cus_1')").run(ID);
    await saveHistory(db, ID, [game(1, since + 1), game(2, since + 2)], since);
    const WHSEC = "whsec_test_" + "a".repeat(24);
    const stripeSays = async (type: string, status: string) => {
      const object = { customer: "cus_1", status, items: { data: [{ price: { id: FOUNDER_PRICE } }] } };
      const body = JSON.stringify({ id: "evt", type, data: { object } });
      const r = await webhook({ request: new Request("https://x.test/api/stripe-webhook", {
        method: "POST", body, headers: { "stripe-signature": await signStripePayload(body, WHSEC) },
      }), env: env(db, { STRIPE_WEBHOOK_SECRET: WHSEC }) } as never);
      expect(r.status).toBe(200);
    };
    const before = (await ask(history, db)).body.games;

    await stripeSays("customer.subscription.deleted", "canceled");
    expect((await ask(history, db)).status).toBe(403);
    expect(count(raw)).toBe(2);

    await stripeSays("customer.subscription.updated", "active");
    expect((await ask(history, db)).body.games).toEqual(before);
    expect(before).toHaveLength(2);
  });
  it("premium → their games this patch, newest first, nobody else's", async () => {
    const { db, raw } = sqliteD1();
    user(raw, ID, "premium");
    await saveHistory(db, ID, [game(1, since + 1), game(3, since + 3), game(2, since + 2)], since);
    await saveHistory(db, OTHER, [game(4, since + 4)], since);
    const r = await ask(history, db);
    expect(r.status).toBe(200);
    expect(r.body.plan).toBe("premium");
    expect(r.body.games.map((g: Game) => g.id)).toEqual([3, 2, 1]);
  });
  it("a missing table → 503 (the panel falls back to /api/games)", async () => {
    const { db, raw } = sqliteD1(false);
    raw.exec("CREATE TABLE users (steam_id TEXT PRIMARY KEY, plan TEXT)");
    user(raw, ID, "premium");
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect((await ask(history, db)).status).toBe(503);
  });
  it("dev mode: the 24-game fixture locally, but only for premium and only on localhost", async () => {
    const { db, raw } = sqliteD1();
    user(raw, DEV_STEAM_ID, "premium");
    const local = await ask(history, db, { id: DEV_STEAM_ID, url: "http://localhost:8788/api/history", extra: { DEV_TEST_MODE: "1" } });
    expect(local.body.total).toBe(24);
    expect(local.body.games.length).toBe(fixture.games.length);
    const deployed = await ask(history, db, { id: DEV_STEAM_ID, url: "https://secretstats.co.uk/api/history", extra: { DEV_TEST_MODE: "1" } });
    expect(deployed.body.total).toBe(0);   // the real (empty) table, not the fixture
    raw.prepare("UPDATE users SET plan = 'free'").run();
    const free = await ask(history, db, { id: DEV_STEAM_ID, url: "http://localhost:8788/api/history", extra: { DEV_TEST_MODE: "1" } });
    expect(free.status).toBe(403);
  });
});

describe("/api/games keeps history for premium only", () => {
  const stratz = () => {
    const m = (id: number) => ({
      id, startDateTime: since + id, durationSeconds: 2400, didRadiantWin: false,
      players: [{ heroId: 8, isRadiant: false, position: "POSITION_1", kills: 1, deaths: 1, assists: 1,
                  stats: { itemPurchases: [{ itemId: 1, time: 900 }] } }],
    });
    const sides = [{ heroId: 8, isRadiant: false }, { heroId: 14, isRadiant: true }];
    const matches = [m(3), m(2), m(1)];
    return vi.fn(async () => new Response(JSON.stringify({ data: {
      mine: { steamAccount: { isAnonymous: false }, matches },
      sides: { matches: matches.map((x) => ({ id: x.id, players: sides })) },
    } })));
  };
  for (const [plan, kept] of [["premium", 3], ["free", 0]] as const) {
    it(`${plan}: a fresh fetch keeps ${kept} games`, async () => {
      const { db, raw } = sqliteD1();
      user(raw, ID, plan);
      vi.stubGlobal("fetch", stratz());
      const r = await ask(games, db, { url: "https://x.test/api/games", extra: { STRATZ_TOKEN: "t" } });
      vi.unstubAllGlobals();
      expect(r.status).toBe(200);
      expect(count(raw)).toBe(kept);
    });
  }
  it("still answers when the history table is missing", async () => {
    const { db, raw } = sqliteD1();
    raw.exec("DROP TABLE game_history");
    user(raw, ID, "premium");
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.stubGlobal("fetch", stratz());
    const r = await ask(games, db, { url: "https://x.test/api/games", extra: { STRATZ_TOKEN: "t" } });
    vi.unstubAllGlobals();
    expect([r.status, r.body.games.length]).toEqual([200, 3]);
  });
  // A free player pays while their report is still fresh: the cached games are kept on that first visit.
  const visit = async (db: D1Database) => (await ask(games, db, { url: "https://x.test/api/games", extra: { STRATZ_TOKEN: "t" } }));
  const founder = async (mock = stratz()) => {
    const { db, raw } = sqliteD1();
    user(raw, ID, "free");
    vi.stubGlobal("fetch", mock);
    await visit(db);
    raw.prepare("UPDATE users SET plan = 'premium'").run();
    const writes = vi.spyOn(db, "batch");
    return { db, raw, mock, writes };
  };
  it("new Founder inside the fresh cache: kept on the first visit, no STRATZ call, nothing written after", async () => {
    const { db, raw, mock, writes } = await founder();
    expect(count(raw)).toBe(0);
    expect((await visit(db)).status).toBe(200);
    expect(count(raw)).toBe(3);
    await visit(db);
    expect(writes).toHaveBeenCalledTimes(1);
    expect(mock).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });
  it("a free player's cached visit writes nothing", async () => {
    const { db, raw, writes } = await founder();
    raw.prepare("UPDATE users SET plan = 'free'").run();
    await visit(db);
    expect([count(raw), writes.mock.calls.length]).toEqual([0, 0]);
    vi.unstubAllGlobals();
  });
  it("private profile with no games: nothing written", async () => {
    const hidden = vi.fn(async () => new Response(JSON.stringify({ data: {
      mine: { steamAccount: { isAnonymous: true }, matches: [] }, sides: { matches: [] },
    } })));
    const { db, writes } = await founder(hidden);
    const r = await visit(db);
    expect([r.status, r.body.private, writes.mock.calls.length]).toEqual([200, true, 0]);
    vi.unstubAllGlobals();
  });
  it("cached answer still goes out when the history table is missing", async () => {
    const { db, raw } = await founder();
    raw.exec("DROP TABLE game_history");
    vi.spyOn(console, "error").mockImplementation(() => {});
    const r = await visit(db);
    expect([r.status, r.body.games.length]).toEqual([200, 3]);
    vi.unstubAllGlobals();
  });
  it("a report dropped after 30 days takes its games with it, even just after a prune", async () => {
    const { db, raw } = sqliteD1();
    user(raw, ID, "free");
    user(raw, OTHER, "free");
    vi.stubGlobal("fetch", stratz());
    await ask(games, db, { url: "https://x.test/api/games", extra: { STRATZ_TOKEN: "t" } });
    raw.prepare("INSERT INTO report_cache (steam_id, tried_at) VALUES ('gone', 1)").run();
    await saveHistory(db, "gone", [game(1, since + 1)], since);
    await ask(games, db, { id: OTHER, url: "https://x.test/api/games", extra: { STRATZ_TOKEN: "t" } });
    expect(count(raw, "gone")).toBe(0);
    vi.unstubAllGlobals();
  });
});
