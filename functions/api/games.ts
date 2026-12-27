import patch from "../../config/patch_window.json";
import { devMode } from "../_lib/dev";
import devGames from "../_lib/dev_games.json";
import { json, notConfigured, type Env, type Handler } from "../_lib/env";
import { freeChallenge, freeTarget, habit, habitCount, type HabitData } from "../_lib/habit";   // loads usual.js too
import { pruneHistory, saveHistory, seedHistory } from "../_lib/history";
import { COOKIE, getCookie, readSession } from "../_lib/session";
import { fetchHistory, GAMES, StratzError, type Game, type History, type Source } from "../_lib/stratz";

// GET /api/games → the signed-in player's recent ranked games, for the "your games" report on /me/.
//   { plan, total, games, locked?, private, fetched_at, stale, habit?, target?, since?, week? }
// week (not when stale): free gets the last two weeks as counts (usual.js weekSummary); premium gets only the clock
// and coverage, and the page counts from its games.
// enemies (free only, when one was met 3+ times): { of: games counted, top: [{ id, n, won, hero, pos? }] }, the one enemy most lost to
// (hero, pos: the player's own hero in most of those games, and the role on it).
// Counted here because locked rows carry no enemies. Founders count from their games on the page.
// challenge (free only) is the week's one item-time challenge with its counts (_lib/habit.ts freeChallenge), null
// when there are too few games. Founders' are picked from their games on the page.
// target (free only) is one timing target, picked here (_lib/habit.ts freeTarget): no buys or match ids.
// ?since=<unix seconds> (the start of the newest game the browser last showed) adds since: { games, won, habit?: { late, of } },
// counts of the games started after it; it has no part in the cache. games and won are the same for both plans (locked
// rows show both). habit counts only the newer games the plan sees in full: free's one, so ?since= tells nothing about the rest.
// habit (_lib/habit.ts) is worked out from all cached games. Free gets its summary numbers only, never game ids.
// Premium gets every game. Free gets one in full (the newest with item buys) and, in `locked`, only hero, won,
// start and K/D/A of each other one: their buys, enemies, position, length and match id never leave the server.
// Only ever the signed-in Steam ID: there is no way to ask about someone else.
//
// Cache: one D1 row per player (db/migrations/0002), so page loads don't hammer STRATZ.
// STRATZ refuses calls from Cloudflare Workers, so prod goes through our relay (relay/README.md):
// STRATZ_RELAY_URL + STRATZ_RELAY_SECRET. Without them, STRATZ_TOKEN means a direct call (local dev).
// The STRATZ token is shared with the match collector, so the site stops itself at a daily number of calls
// (STRATZ_DAILY_CAP). Only the site's calls are counted. Free accounts stop at two thirds of that number,
// so free traffic can't use up the founders' share. STRATZ's own quota can still run out (then: saved report).
export const FRESH_SECONDS = 6 * 60 * 60;
export const PRIVATE_SECONDS = 30 * 60;  // shorter, so turning on public match data takes effect soon
export const DAILY_CAP = 300;
export const RETRY_SECONDS = 60;         // after a try (failed or still running), wait before the next one
export const KEEP_SECONDS = 30 * 24 * 60 * 60;
export const CACHE_VERSION = 1;          // bump when the cached shape or the query changes (not for Game.leads: optional, no refetch)
export const HABIT_WAIT_MS = 1500;       // /data/report.json slower than this: answer without the habit

type Row = { data: string | null; fetched_at: number; tried_at: number };
type Cached = History & { v: number; since: number };

const since: number = patch.min_start_time;
let prunedAt = 0;   // when this isolate last pruned game_history
declare const weekSummary: (games: Game[], at: number, full: boolean, patch: number,
  count?: (list: Game[]) => { late: number; of: number } | undefined) => object;
declare const enemiesMet: (games: Game[]) => { id: number; n: number; won: number; hero: number; pos?: number }[];

function parse(row: Row | null): Cached | null {
  if (!row?.data) return null;
  try {
    const c = JSON.parse(row.data) as Cached;
    return c.v === CACHE_VERSION && c.since === since ? c : null;
  } catch {
    return null;
  }
}

/** STRATZ_DAILY_CAP as a number; unset, blank or nonsense means the default. 0 stops all calls. */
export function dailyCap(value: string | undefined): number {
  const n = value?.trim() ? Number(value) : NaN;
  return Number.isInteger(n) && n >= 0 ? n : DAILY_CAP;
}

/** Count one STRATZ call against today (UTC). false when today's limit is used up. Atomic. */
async function spendCall(db: D1Database, now: number, limit: number): Promise<boolean> {
  if (limit < 1) return false;
  const day = new Date(now * 1000).toISOString().slice(0, 10);
  const r = await db.prepare(
    "INSERT INTO report_calls (day, calls) VALUES (?1, 1) " +
    "ON CONFLICT(day) DO UPDATE SET calls = calls + 1 WHERE report_calls.calls < ?2",
  ).bind(day, limit).run();
  return r.meta.changes > 0;
}

/** Give today's counted call back: the relay was never reached, so STRATZ saw nothing. Atomic, never below 0. */
async function refundCall(db: D1Database, now: number): Promise<void> {
  const day = new Date(now * 1000).toISOString().slice(0, 10);
  await db.prepare("UPDATE report_calls SET calls = calls - 1 WHERE day = ?1 AND calls > 0").bind(day).run();
}

/** The relay when both relay settings are there, else the token, else null (not configured). */
export function source(env: { STRATZ_RELAY_URL?: string; STRATZ_RELAY_SECRET?: string; STRATZ_TOKEN?: string }): Source | null {
  const url = env.STRATZ_RELAY_URL?.trim(), secret = env.STRATZ_RELAY_SECRET?.trim();
  if (url && secret) return { relayUrl: url, relaySecret: secret };
  return env.STRATZ_TOKEN?.trim() ? env.STRATZ_TOKEN : null;
}

type Locked = Pick<Game, "hero" | "won" | "start" | "kda">;

/** What this plan may see. */
export function gate(history: History, premium: boolean): { total: number; games: Game[]; locked?: Locked[] } {
  const total = history.games.length;
  if (premium) return { total, games: history.games };
  const teaser = history.games.find((g) => g.buys.length > 0) ?? history.games[0];
  // Fields are picked by name, so a new field on Game stays locked until someone adds it here.
  const locked = history.games.filter((g) => g !== teaser).map(({ hero, won, start, kda }) => ({ hero, won, start, kda }));
  return { total, games: teaser ? [teaser] : [], locked };
}

/** ?since= as whole unix seconds; missing, junk or in the future: null. */
export function sinceParam(url: string, now: number): number | null {
  const value = new URL(url).searchParams.get("since") ?? "";
  return /^\d+$/.test(value) && Number(value) <= now ? Number(value) : null;
}

/** The repeat habit this plan may see, and its count in the newer games. Any trouble with /data/report.json means no habit, never a failed report. */
async function habitFor(env: Env, request: Request, games: Game[], premium: boolean, newer: Game[]) {
  if (!env.ASSETS) return {};
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const load = env.ASSETS.fetch(new URL("/data/report.json", request.url).toString())
      .then((res) => (res.ok ? (res.json() as Promise<HabitData>) : null));
    const slow = new Promise<null>((done) => { timer = setTimeout(() => done(null), HABIT_WAIT_MS); });
    const data = await Promise.race([load, slow]);
    if (!data) return {};
    const target = premium ? undefined : freeTarget(data, games);
    const challenge = premium ? undefined : freeChallenge(data, games, Math.floor(Date.now() / 1000));
    const found = habit(data, games);
    if (!found) return { target, challenge };
    const { ids, ...summary } = found;
    const count = (list: Game[]) => habitCount(data, list, found.key);
    return { target, challenge, habit: premium ? found : summary, again: count(newer), count };
  } catch {
    return {};
  } finally {
    clearTimeout(timer ?? null);
  }
}

/** The free plan's one most lost to enemy: id, counts and the player's usual hero and role into it, nothing about which games. */
function freeEnemy(games: Game[]) {
  const [top] = enemiesMet(games);
  return top ? { of: games.length, top: [{ id: top.id, n: top.n, won: top.won, hero: top.hero, pos: top.pos }] } : undefined;
}

/** The habit and the week, plus the since block when the request asked for it. */
async function extras(env: Env, request: Request, history: History, premium: boolean, stale = false) {
  const { games } = history, at = Math.floor(Date.now() / 1000), full = history.full || games.length >= GAMES;
  const since = sinceParam(request.url, at);
  const newer = since === null ? [] : games.filter((g) => g.start > since);
  const open = gate(history, premium).games;
  const { habit, again, target, challenge, count } = await habitFor(env, request, games, premium, newer.filter((g) => open.includes(g)));
  const week = stale ? undefined : premium ? { at, full, patch: patch.min_start_time }
    : weekSummary(games, at, full, patch.min_start_time, count);
  return { habit, target, challenge, week, enemies: premium ? undefined : freeEnemy(games), since: since === null ? undefined : { games: newer.length, won: newer.filter((g) => g.won).length, habit: again } };
}

export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  const steamId = await readSession(env.SESSION_SECRET, getCookie(request, COOKIE));
  if (!steamId) return json({ error: "not signed in" }, 401);
  const user = await env.DB.prepare("SELECT plan FROM users WHERE steam_id = ?1").bind(steamId).first<{ plan: string }>();
  if (!user) return json({ error: "not signed in" }, 401);
  const premium = user.plan === "premium";
  const plan = premium ? "premium" : "free";
  if (devMode(env, request)) {
    // Local premium tests (functions/_lib/dev.ts): the made-up fixture, through the same gate. No STRATZ, no cache.
    const fixture = devGames as History;
    const history = { ...fixture, games: fixture.games.slice(0, GAMES) };   // the real fetch returns at most 20
    return json({ plan, ...gate(history, premium), ...await extras(env, request, history, premium),
                  private: history.private, fetched_at: Math.floor(Date.now() / 1000), stale: false });
  }
  const src = source(env);
  if (!src) {
    console.error("[report] neither STRATZ_RELAY_URL + STRATZ_RELAY_SECRET nor STRATZ_TOKEN is set");
    return json({ error: "unavailable" }, 503);
  }

  const now = Math.floor(Date.now() / 1000);
  let row: Row | null;
  try {
    row = await env.DB.prepare("SELECT data, fetched_at, tried_at FROM report_cache WHERE steam_id = ?1").bind(steamId).first<Row>();
  } catch {
    // No cache table (migration 0002 not run): refuse, rather than call STRATZ on every page load.
    console.error("[report] report_cache table missing: run db/migrations/0002_report_cache.sql");
    return json({ error: "unavailable" }, 503);
  }
  const cached = parse(row);
  const answer = async (c: History, fetchedAt: number, stale: boolean) =>
    json({ plan, ...gate(c, premium), ...await extras(env, request, c, premium, stale),
           private: c.private, fetched_at: fetchedAt, stale });

  // A cached answer: a new premium member's games are kept from it on their first visit (no STRATZ call).
  const fromCache = async (c: History, fetchedAt: number, stale: boolean) => {
    if (premium) await seedHistory(env.DB, steamId, c.games, since);
    return answer(c, fetchedAt, stale);
  };

  if (cached && row) {
    const ttl = cached.private ? PRIVATE_SECONDS : FRESH_SECONDS;
    if (now - row.fetched_at < ttl) return fromCache(cached, row.fetched_at, false);
  }
  // error "offline": the relay PC or its tunnel is down, so /me/ says the report is offline, not "try again soon".
  // error "cap": today's calls are used up until midnight UTC.
  const waiting = (error = "busy") =>
    cached && row ? fromCache(cached, row.fetched_at, true) : json({ error }, 503, { "retry-after": String(RETRY_SECONDS) });
  if (row && row.tried_at > row.fetched_at && now - row.tried_at < RETRY_SECONDS) return waiting();

  // Claim the try first, so reloads while STRATZ is slow or failing don't add more calls.
  // The WHERE makes the claim atomic: of two requests arriving together, only one changes the row.
  const claim = await env.DB.prepare(
    "INSERT INTO report_cache (steam_id, data, fetched_at, tried_at) VALUES (?1, NULL, 0, ?2) " +
    "ON CONFLICT(steam_id) DO UPDATE SET tried_at = ?2 " +
    "WHERE report_cache.tried_at <= report_cache.fetched_at OR report_cache.tried_at <= ?3",
  ).bind(steamId, now, now - RETRY_SECONDS).run();
  if (!claim.meta.changes) return waiting();
  const cap = dailyCap(env.STRATZ_DAILY_CAP);
  let allowed: boolean;
  try {
    allowed = await spendCall(env.DB, now, premium ? cap : Math.floor((cap * 2) / 3));
  } catch {
    console.error("[report] report_calls table missing: run db/migrations/0002_report_cache.sql");
    return json({ error: "unavailable" }, 503);
  }
  if (!allowed) {
    console.error("[report] daily STRATZ cap reached");
    // No call was made, so give the claim back: someone who has just become a founder isn't held for a minute.
    await env.DB.prepare("UPDATE report_cache SET tried_at = fetched_at WHERE steam_id = ?1").bind(steamId).run();
    return waiting("cap");
  }
  let history: History;
  try {
    history = await fetchHistory(src, steamId, since);
  } catch (err) {
    // Log the status only: never the token, the secret or the response body.
    console.error(`[report] STRATZ: ${err instanceof StratzError ? err.message : "failed"}`);
    if (!(err instanceof StratzError && (err.offline || err.unsent))) return waiting();
    // The claim stays, so this user still waits RETRY_SECONDS. A failed give-back only costs one call of today's count.
    await refundCall(env.DB, now).catch(() => console.error("[report] report_calls give-back failed"));
    return waiting(err.offline ? "offline" : "busy");
  }
  const data: Cached = { v: CACHE_VERSION, since, ...history };
  try {
    await env.DB.prepare("UPDATE report_cache SET data = ?2, fetched_at = ?3, tried_at = ?3 WHERE steam_id = ?1")
      .bind(steamId, JSON.stringify(data), now).run();
    // Housekeeping: drop reports nobody has refreshed in a month (the privacy page promises this).
    const dropped = await env.DB.prepare("DELETE FROM report_cache WHERE tried_at < ?1").bind(now - KEEP_SECONDS).run();
    // The coach's prune reads the whole table: run it when a report was just dropped (so its games go at once),
    // else at most daily per isolate (old-patch rows, or a prune that failed).
    if (dropped.meta.changes || now - prunedAt >= 86400) {
      prunedAt = now;
      await pruneHistory(env.DB, since);
    }
  } catch {
    // The games are already here: answer with them; the next visit fetches again.
    console.error("[report] report_cache write failed");
  }
  // Hero pool coach: keep a premium member's games (no extra STRATZ call), and prune with the same 30-day rule.
  if (premium) await saveHistory(env.DB, steamId, history.games, since);
  return answer(history, now, false);
};
