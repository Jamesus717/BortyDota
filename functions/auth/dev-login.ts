import { json, notConfigured, redirect, type Handler } from "../_lib/env";
import { DEV_STEAM_ID, devMode } from "../_lib/dev";
import { hintCookie, makeSession, sessionCookie } from "../_lib/session";

// GET /auth/dev-login?plan=premium|free: local premium tests only (functions/_lib/dev.ts). A 404 anywhere else.
// It signs you in as a made-up local tester and sets that user's real users.plan in the local D1,
// so every premium feature is tested through the real plan check. No Steam, no Stripe.
export const onRequestGet: Handler = async ({ request, env }) => {
  if (!devMode(env, request)) return json({ error: "not found" }, 404);
  const bad = notConfigured(env);
  if (bad) return bad;
  const plan = new URL(request.url).searchParams.get("plan") === "premium" ? "premium" : "free";
  // A local avatar, so /api/me never calls Steam for this user.
  await env.DB.prepare(
    `INSERT INTO users (steam_id, display_name, avatar_url, plan, last_seen_at) VALUES (?1, 'Local tester', '/assets/secretleague.png', ?2, datetime('now'))
     ON CONFLICT(steam_id) DO UPDATE SET display_name = excluded.display_name, avatar_url = excluded.avatar_url, plan = excluded.plan, last_seen_at = datetime('now')`,
  ).bind(DEV_STEAM_ID, plan).run();
  return redirect("/me/", [sessionCookie(await makeSession(env.SESSION_SECRET, DEV_STEAM_ID)), hintCookie]);
};
