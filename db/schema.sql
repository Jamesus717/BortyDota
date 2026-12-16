CREATE TABLE IF NOT EXISTS users (
  steam_id     TEXT PRIMARY KEY,          -- SteamID64
  discord_id   TEXT UNIQUE,
  display_name TEXT,
  avatar_url   TEXT,
  plan         TEXT NOT NULL DEFAULT 'free',   -- 'premium' set by functions/api/stripe-webhook.ts
  stripe_customer_id TEXT,                -- cus_..., matches subscription updates (db/migrations/0001)
  created_at   TEXT NOT NULL DEFAULT (datetime('now')),
  last_seen_at TEXT
);
CREATE TABLE IF NOT EXISTS discord_pending (  -- Discord sign-in before a Steam ID is linked
  discord_id   TEXT PRIMARY KEY,
  display_name TEXT,
  created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS users_stripe_customer ON users (stripe_customer_id);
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
CREATE TABLE IF NOT EXISTS game_history (  -- premium hero pool coach: kept games (db/migrations/0003)
  steam_id TEXT NOT NULL,                 -- SteamID64
  match_id INTEGER NOT NULL,
  start    INTEGER NOT NULL,              -- unix seconds the match started
  data     TEXT NOT NULL,                 -- JSON: one Game (functions/_lib/stratz.ts)
  PRIMARY KEY (steam_id, match_id)
);
CREATE INDEX IF NOT EXISTS game_history_start ON game_history (steam_id, start);
