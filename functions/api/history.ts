import patch from "../../config/patch_window.json";
import { devMode } from "../_lib/dev";
import devGames from "../_lib/dev_games.json";
import { json, notConfigured, type Handler } from "../_lib/env";
import { HISTORY_MAX, parseRows } from "../_lib/history";
import { COOKIE, getCookie, readSession } from "../_lib/session";
import type { History } from "../_lib/stratz";

// GET /api/history → the signed-in premium member's kept games this patch, for the hero pool coach on /me/.
//   { plan, total, games } — up to 200 games, newest first.
// Signed out → 401. Free → 403 {error:"premium"}: history is premium-only and is only ever written for premium
// (functions/api/games.ts). No STRATZ call here: it only reads what /api/games has already kept.
// No table (migration 0003 not run) → 503, and the panel falls back to the /api/games list.
const since: number = patch.min_start_time;

export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  const steamId = await readSession(env.SESSION_SECRET, getCookie(request, COOKIE));
  if (!steamId) return json({ error: "not signed in" }, 401);
  const user = await env.DB.prepare("SELECT plan FROM users WHERE steam_id = ?1").bind(steamId).first<{ plan: string }>();
  if (!user) return json({ error: "not signed in" }, 401);
  const premium = user.plan === "premium";
  if (!premium) return json({ error: "premium" }, 403);
  if (devMode(env, request)) {
    // Local premium tests (functions/_lib/dev.ts): all 24 fixture games, more than /api/games' 20.
    const games = (devGames as History).games.slice().sort((a, b) => b.start - a.start).slice(0, HISTORY_MAX);
    return json({ plan: "premium", total: games.length, games });
  }
  let rows: { data: string }[];
  try {
    const r = await env.DB.prepare(
      "SELECT data FROM game_history WHERE steam_id = ?1 AND start >= ?2 ORDER BY start DESC LIMIT ?3",
    ).bind(steamId, since, HISTORY_MAX).all<{ data: string }>();
    rows = r.results ?? [];
  } catch {
    console.error("[history] game_history table missing: run db/migrations/0003_game_history.sql");
    return json({ error: "unavailable" }, 503);
  }
  const games = parseRows(rows);
  return json({ plan: "premium", total: games.length, games });
};
