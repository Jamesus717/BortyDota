import { callbackUrl, notConfigured, redirect, type Handler } from "../../_lib/env";
import { clearState, hintCookie, makeSession, readState, sessionCookie } from "../../_lib/session";
import { getPlayerSummary, logSteamError, verifySteamCallback } from "../../_lib/steam";

// GET /auth/steam/callback: Steam sends the user back here. Verify with Steam, save the profile, set the cookie.
export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  const params = new URL(request.url).searchParams;
  // This browser must have started the sign-in: its cookie matches the state in the return_to that Steam signed.
  const state = readState(request);
  const returned = new URLSearchParams((params.get("openid.return_to") ?? "").split("?")[1] ?? "").get("state");
  const ours = state !== null && returned === state;
  const steamId = ours ? await verifySteamCallback(params, callbackUrl(request)).catch(() => null) : null;
  if (!steamId) return redirect("/me/?error=steam");
  // Name and avatar are nice to have: a Steam API hiccup shouldn't block sign-in.
  const p = await getPlayerSummary(env.STEAM_WEB_API_KEY, steamId).catch((err) => (logSteamError("sign-in profile", err), null));
  try {
    await env.DB.prepare(
    `INSERT INTO users (steam_id, display_name, avatar_url, last_seen_at) VALUES (?1, ?2, ?3, datetime('now'))
     ON CONFLICT(steam_id) DO UPDATE SET display_name = excluded.display_name, avatar_url = excluded.avatar_url, last_seen_at = datetime('now')`,
    ).bind(steamId, p?.personaname ?? null, p?.avatarfull ?? null).run();
  } catch {
    return redirect("/me/?error=steam");
  }
  const token = await makeSession(env.SESSION_SECRET, steamId);
  return redirect("/me/", [sessionCookie(token), hintCookie, clearState]);
};
