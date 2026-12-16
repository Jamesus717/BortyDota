-- Hero pool coach (premium): the games /api/games fetches for a premium member, kept for this patch so the
-- coach can look past the latest 20. Written only for premium; read by functions/api/history.ts.
-- At most 200 rows per player; rows from before the patch window go, and so does everything for a player
-- whose report_cache row was dropped (30 days without a visit, the same rule as the report).
-- Run once on the remote database before deploying:
--   npx wrangler d1 execute wpa-profiles --remote --file=db/migrations/0003_game_history.sql
CREATE TABLE IF NOT EXISTS game_history (
  steam_id TEXT NOT NULL,                 -- SteamID64
  match_id INTEGER NOT NULL,
  start    INTEGER NOT NULL,              -- unix seconds the match started
  data     TEXT NOT NULL,                 -- JSON: one Game (functions/_lib/stratz.ts)
  PRIMARY KEY (steam_id, match_id)
);
CREATE INDEX IF NOT EXISTS game_history_start ON game_history (steam_id, start);
