import { json, notConfigured, type Handler } from "../_lib/env";
import { COOKIE, getCookie, readSession } from "../_lib/session";
import { getFriendIds, logSteamError } from "../_lib/steam";
import { signedUp } from "../_lib/users";

// GET /api/friends → { friends: [...] }: only Steam friends who have also signed up.
// A private Steam friends list gives { friends: [], private: true }.
export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  const steamId = await readSession(env.SESSION_SECRET, getCookie(request, COOKIE));
  if (!steamId) return json({ error: "not signed in" }, 401);
  let all: string[] | null;
  try {
    all = await getFriendIds(env.STEAM_WEB_API_KEY, steamId);
  } catch (err) {
    return json({ error: "steam", status: logSteamError("friends", err) }, 502);
  }
  if (all === null) return json({ friends: [], private: true });
  const ids = all.slice(0, 2000)   // Steam's friends list maximum: at most 20 D1 queries;
  if (ids.length === 0) return json({ friends: [] });
  return json({ friends: await signedUp(env.DB, ids) });
};
