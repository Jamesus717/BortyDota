-- The "your games" report (functions/api/games.ts): a cache row per signed-in player, and a daily call count.
-- Run once on the remote database before deploying:
--   npx wrangler d1 execute wpa-profiles --remote --file=db/migrations/0002_report_cache.sql
CREATE TABLE IF NOT EXISTS report_cache (
  steam_id   TEXT PRIMARY KEY,            -- SteamID64
  data       TEXT,                        -- JSON: the player's recent ranked games (NULL until a fetch works)
  fetched_at INTEGER NOT NULL DEFAULT 0,  -- unix seconds of the data
  tried_at   INTEGER NOT NULL DEFAULT 0   -- unix seconds of the last STRATZ call
);
CREATE INDEX IF NOT EXISTS report_cache_tried ON report_cache (tried_at);
CREATE TABLE IF NOT EXISTS report_calls (  -- STRATZ calls the site has made, for the daily cap
  day   TEXT PRIMARY KEY,                  -- UTC date, e.g. 2026-12-05
  calls INTEGER NOT NULL
);
