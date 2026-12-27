// A signed-in player's recent matches from STRATZ: one GraphQL call returns up to 20 parsed
// Ranked All Pick games with the player's item buys and all ten heroes.
import reportQuery from "../../relay/report_query.json";

export const STRATZ_URL = "https://api.stratz.com/graphql";
export const GAMES = 20;

// The query lives in relay/report_query.json so the relay (which only ever sends that query) and this
// file can't drift apart. lobbyTypeIds 7 = ranked, gameModeIds 22 = ranked All Pick.
export const QUERY: string = reportQuery.lines.join("\n");

export interface Game {
  id: number;
  start: number;       // unix seconds
  duration: number;    // seconds
  won: boolean;
  hero: number;
  position: number | null;  // 1..5
  kda: [number, number, number];
  enemies: number[];   // enemy hero ids
  buys: [number, number][];  // [item id, game second], first buy of each item, in time order
  leads?: number[];    // the player's team net worth lead at each buy's minute, same order as buys; absent when STRATZ sent none
}

export interface History { private: boolean; games: Game[]; full?: boolean }   // full: STRATZ had GAMES or more

export class StratzError extends Error {
  /** offline: the relay couldn't be reached (PC off, tunnel down), so it's not STRATZ saying no.
   *  unsent: the relay refused the request itself, so STRATZ was never called. */
  constructor(readonly status: number | null, message: string, readonly offline = false, readonly unsent = false) {
    super(message);
  }
}

/**
 * How to reach STRATZ. Cloudflare Workers can't call STRATZ themselves: STRATZ answers every Worker request
 * with 403 "You can only use one Steam Account." (shared egress IPs). So prod goes through our relay
 * (relay/stratz-relay.mjs), which holds the token and sends the one report query. A bare token still means
 * "call STRATZ directly" (tests, local dev).
 */
export type Source = string | { relayUrl: string; relaySecret: string };

/** Cloudflare's answers when a tunnel's origin is down (502/503/504, 52x, 530). The relay marks its own
 *  answers with an x-relay header, so a 504 it sends (STRATZ timed out) still counts as a STRATZ failure. */
const OFFLINE_STATUSES = new Set([502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 530]);

/** SteamID64 → the 32-bit account id Dota APIs use. BigInt: a SteamID64 doesn't fit in a Number. */
export const accountId = (steamId64: string): number => Number(BigInt(steamId64) - 0x110000100000000n /* Steam64 base for individual accounts */);

interface RawPlayer {
  heroId: number; isRadiant: boolean; position?: string | null;
  kills?: number; deaths?: number; assists?: number;
  stats?: { itemPurchases?: { time: number; itemId: number }[] | null } | null;
}
interface Side { heroId: number; isRadiant: boolean }
interface RawMatch {
  id: number; startDateTime: number; durationSeconds: number; didRadiantWin: boolean;
  radiantNetworthLeads?: (number | null)[] | null;
  players?: RawPlayer[] | null;   // the signed-in player only
}

/** The player's team lead at each buy's minute (the data's minute rule: before the horn is 0, past the end
 *  is the last value), or undefined when the array is missing, stops short of the game or has a hole there. */
function leadsAt(m: RawMatch, radiant: boolean, buys: Game["buys"]): number[] | undefined {
  const all = m.radiantNetworthLeads;
  if (!Array.isArray(all) || !all.length || all.length < Math.floor(m.durationSeconds / 60)) return undefined;
  const out: number[] = [];
  for (const [, t] of buys) {
    const v = all[Math.min(Math.max(0, Math.floor(t / 60)), all.length - 1)];
    if (typeof v !== "number") return undefined;
    out.push(radiant || v === 0 ? v : -v);
  }
  return out;
}

/** One STRATZ match in our small shape, or null if the player or the enemy team is missing. */
export function toGame(m: RawMatch, everyone: Side[]): Game | null {
  const me = m.players?.[0];
  if (!me || !me.heroId) return null;
  const enemies = everyone.filter((p) => p.isRadiant !== me.isRadiant && p.heroId).map((p) => p.heroId);
  if (!enemies.length) return null;   // without the enemy team there's no matchup to compare
  const first = new Map<number, number>();
  for (const p of [...(me.stats?.itemPurchases ?? [])].sort((a, b) => a.time - b.time)) {
    if (p && !first.has(p.itemId)) first.set(p.itemId, p.time);
  }
  const pos = /^POSITION_([1-5])$/.exec(me.position ?? "");
  const buys = [...first].map(([id, t]): [number, number] => [id, t]);
  const leads = leadsAt(m, me.isRadiant, buys);
  return {
    id: m.id, start: m.startDateTime, duration: m.durationSeconds,
    won: m.didRadiantWin === me.isRadiant, hero: me.heroId, position: pos ? Number(pos[1]) : null,
    kda: [me.kills ?? 0, me.deaths ?? 0, me.assists ?? 0],
    enemies,
    buys,
    ...(leads && { leads }),
  };
}

/** The player's last parsed ranked games since `since`, newest first. Throws StratzError on any failure. */
export async function fetchHistory(source: Source, steamId64: string, since: number, fetchFn: typeof fetch = fetch): Promise<History> {
  const variables = { id: accountId(steamId64), since, take: GAMES };
  const relay = typeof source === "string" ? null : source;
  let res: Response;
  try {
    res = relay
      // The relay knows the query: it gets the three variables and the shared secret, nothing else.
      ? await fetchFn(relay.relayUrl, {
          method: "POST",
          headers: { "x-relay-secret": relay.relaySecret.trim(), "content-type": "application/json" },
          body: JSON.stringify(variables),
          signal: AbortSignal.timeout(15000),
        })
      : await fetchFn(STRATZ_URL, {
          method: "POST",
          // STRATZ asks API clients to send this exact User-Agent.
          headers: { authorization: `Bearer ${(source as string).trim()}`, "user-agent": "STRATZ_API", "content-type": "application/json" },
          body: JSON.stringify({ query: QUERY, variables }),
          signal: AbortSignal.timeout(15000),
        });
  } catch {
    throw new StratzError(null, relay ? "relay unreachable" : "network error", !!relay);
  }
  if (relay && OFFLINE_STATUSES.has(res.status) && !res.headers.get("x-relay")) {
    throw new StratzError(res.status, `relay offline (HTTP ${res.status})`, true);
  }
  const unsent = !!relay && !!res.headers.get("x-relay-unsent");
  if (relay && res.status === 401 && res.headers.get("x-relay")) {
    throw new StratzError(401, "relay refused the secret (STRATZ_RELAY_SECRET != relay.env RELAY_SECRET)", false, unsent);
  }
  if (!res.ok) throw new StratzError(res.status, `HTTP ${res.status}`, false, unsent);
  let body: Reply;
  try {
    body = await res.json();
  } catch {
    throw new StratzError(res.status, "not JSON");
  }
  if (body.errors?.length || !body.data) throw new StratzError(res.status, "GraphQL error");
  const { mine, sides } = body.data;
  const everyone = new Map((sides?.matches ?? []).map((m) => [m.id, m.players ?? []]));
  const raw = mine?.matches ?? [];
  const games = raw.map((m) => toGame(m, everyone.get(m.id) ?? [])).filter((g): g is Game => g !== null)
    .sort((a, b) => b.start - a.start);
  // Matches came back but none could be read: a changed answer shape, not an empty history. Don't cache that.
  if (raw.length && !games.length) throw new StratzError(res.status, "unreadable matches");
  return { private: raw.length === 0 && !!mine?.steamAccount?.isAnonymous, games, ...(raw.length >= GAMES && { full: true }) };
}

interface Reply {
  data?: {
    mine?: { steamAccount?: { isAnonymous?: boolean } | null; matches?: RawMatch[] | null } | null;
    sides?: { matches?: { id: number; players?: Side[] | null }[] | null } | null;
  } | null;
  errors?: unknown[];
}
