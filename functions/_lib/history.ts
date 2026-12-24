// Game history for the premium hero pool coach (db/migrations/0003_game_history.sql).
// /api/games keeps a premium member's games here, so the coach can look past the latest 20.
// No extra STRATZ calls: only games /api/games already fetched are kept.
import type { Game } from "./stratz";

export const HISTORY_MAX = 200;   // games kept per player (the privacy page says so)

/** Upsert a premium member's games, then trim theirs to this patch and the newest HISTORY_MAX.
 *  false when it didn't work (table missing: run migration 0003). It never throws: the report still answers. */
export async function saveHistory(db: D1Database, steamId: string, games: Game[], since: number): Promise<boolean> {
  try {
    const up = db.prepare(
      "INSERT INTO game_history (steam_id, match_id, start, data) VALUES (?1, ?2, ?3, ?4) " +
      "ON CONFLICT(steam_id, match_id) DO UPDATE SET start = ?3, data = ?4",
    );
    await db.batch([
      ...games.filter((g) => g.start >= since).map((g) => up.bind(steamId, g.id, g.start, JSON.stringify(g))),
      db.prepare(
        "DELETE FROM game_history WHERE steam_id = ?1 AND (start < ?2 OR match_id NOT IN " +
        "(SELECT match_id FROM game_history WHERE steam_id = ?1 ORDER BY start DESC, match_id DESC LIMIT ?3))",
      ).bind(steamId, since, HISTORY_MAX),
    ]);
    return true;
  } catch {
    console.error("[history] game_history table missing: run db/migrations/0003_game_history.sql");
    return false;
  }
}

/** Someone who became premium while their report was still fresh has nothing kept yet: keep the cached games.
 *  Writes only when they have no rows and there is something to keep. Never throws. */
export async function seedHistory(db: D1Database, steamId: string, games: Game[], since: number): Promise<void> {
  if (!games.some((g) => g.start >= since)) return;
  try {
    if (await db.prepare("SELECT 1 FROM game_history WHERE steam_id = ?1 LIMIT 1").bind(steamId).first()) return;
  } catch {
    return;   // no table yet: saveHistory logs that after the next fresh fetch
  }
  await saveHistory(db, steamId, games, since);
}

/** Housekeeping, after report_cache's own: drop games from before the patch window, and every game of a player
 *  whose report row is gone (30 days without a visit, the same rule as the report). Never throws. */
export async function pruneHistory(db: D1Database, since: number): Promise<void> {
  try {
    await db.prepare(
      "DELETE FROM game_history WHERE start < ?1 OR steam_id NOT IN (SELECT steam_id FROM report_cache)",
    ).bind(since).run();
  } catch {
    // no table yet: nothing to prune
  }
}

/** Rows from the table → games, newest first. A row that doesn't parse is skipped. */
export function parseRows(rows: { data: string }[]): Game[] {
  return rows.flatMap((r) => {
    try {
      return [JSON.parse(r.data) as Game];
    } catch {
      return [];
    }
  }).sort((a, b) => b.start - a.start);
}
