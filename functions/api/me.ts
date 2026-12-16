import { json, notConfigured, type Handler } from "../_lib/env";
import { COOKIE, clearHint, getCookie, readSession } from "../_lib/session";
import { getPlayerSummary, logSteamError } from "../_lib/steam";

type User = { steam_id: string; display_name: string | null; avatar_url: string | null; plan: string };

// GET /api/me → { signedIn: false } or { signedIn: true, user: { steam_id, display_name, avatar_url, plan } }.
// If sign-in couldn't fetch the Steam name/avatar, try again here; on failure add steam_error: <HTTP status or null>.
export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  const steamId = await readSession(env.SESSION_SECRET, getCookie(request, COOKIE));
  if (!steamId) return json({ signedIn: false }, 200, { "set-cookie": clearHint });
  const user = await env.DB.prepare("SELECT steam_id, display_name, avatar_url, plan FROM users WHERE steam_id = ?1")
    .bind(steamId).first<User>();
  if (!user) return json({ signedIn: false }, 200, { "set-cookie": clearHint });
  if (user.display_name && user.avatar_url) return json({ signedIn: true, user });
  try {
    const p = await getPlayerSummary(env.STEAM_WEB_API_KEY, steamId);
    if (p) {
      user.display_name = p.personaname ?? null;
      user.avatar_url = p.avatarfull ?? null;
      await env.DB.prepare("UPDATE users SET display_name = ?2, avatar_url = ?3 WHERE steam_id = ?1")
        .bind(steamId, user.display_name, user.avatar_url).run();
    }
    return json({ signedIn: true, user });
  } catch (err) {
    return json({ signedIn: true, user, steam_error: logSteamError("profile refresh", err) });
  }
};
