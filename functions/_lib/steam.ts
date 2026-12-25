// Steam sign-in via OpenID 2.0. Steam returns the user's SteamID64 in openid.claimed_id.
export const STEAM_OPENID = "https://steamcommunity.com/openid/login";
const CLAIMED_ID_RE = /^https:\/\/steamcommunity\.com\/openid\/id\/(\d{17})$/;

/** Give up on a Steam call after this long, so a hanging Steam can't hang the page. */
const TIMEOUT_MS = 8000;

export function steamLoginUrl(returnTo: string, realm: string): string {
  const p = new URLSearchParams({
    "openid.ns": "http://specs.openid.net/auth/2.0",
    "openid.mode": "checkid_setup",
    "openid.return_to": returnTo,
    "openid.realm": realm,
    "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
    "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
  });
  return `${STEAM_OPENID}?${p.toString()}`;
}

/** Pull the SteamID64 out of a callback, without verifying it. */
export function steamIdFromParams(params: URLSearchParams): string | null {
  const m = CLAIMED_ID_RE.exec(params.get("openid.claimed_id") ?? "");
  return m ? m[1] : null;
}

/**
 * Check the callback with Steam (check_authentication). Returns the SteamID64, or null.
 * Also checks that return_to points back at us, so a callback from another site can't be replayed.
 */
export async function verifySteamCallback(
  params: URLSearchParams,
  expectedReturnTo: string,
  fetchFn: typeof fetch = fetch,
  now: number = Date.now(),
): Promise<string | null> {
  // A repeated key could be read one way here and another way by Steam: refuse the whole reply.
  const keys = [...params.keys()].filter((k) => k.startsWith("openid."));
  if (new Set(keys).size !== keys.length) return null;
  if (params.get("openid.mode") !== "id_res") return null;
  if (params.get("openid.op_endpoint") !== STEAM_OPENID) return null;
  // return_to must be exactly our callback (same origin and path), not just a prefix.
  try {
    const got = new URL(params.get("openid.return_to") ?? "");
    const want = new URL(expectedReturnTo);
    if (got.origin !== want.origin || got.pathname !== want.pathname) return null;
  } catch {
    return null;
  }
  // The fields we rely on must be covered by Steam's signature.
  const signed = new Set((params.get("openid.signed") ?? "").split(","));
  for (const f of ["op_endpoint", "claimed_id", "identity", "return_to", "response_nonce"]) if (!signed.has(f)) return null;
  // Replay guard: the nonce starts with a UTC timestamp; refuse anything older than 5 minutes.
  const nonceTime = Date.parse((params.get("openid.response_nonce") ?? "").slice(0, 20));
  if (!Number.isFinite(nonceTime) || Math.abs(now - nonceTime) > 5 * 60 * 1000) return null;
  const steamId = steamIdFromParams(params);
  if (!steamId || params.get("openid.identity") !== params.get("openid.claimed_id")) return null;

  const body = new URLSearchParams([...params].filter(([k]) => k.startsWith("openid.")));   // Steam's fields only, not our state
  body.set("openid.mode", "check_authentication");
  const res = await fetchFn(STEAM_OPENID, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: body.toString(),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!res.ok) return null;
  const text = await res.text();
  return /^is_valid\s*:\s*true$/m.test(text) ? steamId : null;
}

export interface SteamPlayer { steamid: string; personaname: string; avatarfull: string }

/** A failed Steam Web API call. 403 usually means Steam rejected the key (a wrong value, or stray spaces or quotes). */
export class SteamApiError extends Error {
  constructor(readonly endpoint: string, readonly status: number) {
    super(`Steam ${endpoint}: HTTP ${status}`);
  }
}

// Workers send no User-Agent by default; name ourselves so Steam sees a normal client.
const API_HEADERS = { "user-agent": "DotaWPA/1.0", accept: "application/json" };

/** The key as pasted into Cloudflare, without stray whitespace or quotes (either makes Steam answer 403). */
export const cleanKey = (key: string) => key.trim().replace(/^["']|["']$/g, "");

function apiUrl(path: string, key: string, params: Record<string, string>): string {
  const q = new URLSearchParams({ key: cleanKey(key), ...params });
  return `https://api.steampowered.com/${path}?${q.toString()}`;
}

/** The player's name and avatar. null if Steam has no such player; throws SteamApiError if the call fails. */
export async function getPlayerSummary(key: string, steamId: string, fetchFn: typeof fetch = fetch): Promise<SteamPlayer | null> {
  const res = await fetchFn(apiUrl("ISteamUser/GetPlayerSummaries/v2/", key, { steamids: steamId }), { headers: API_HEADERS, signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!res.ok) throw new SteamApiError("GetPlayerSummaries", res.status);
  const j = (await res.json()) as { response?: { players?: SteamPlayer[] } };
  return j.response?.players?.[0] ?? null;
}

/**
 * Steam friends' SteamID64s. null when the list is private (Steam answers 401 for that).
 * Throws SteamApiError on anything else, e.g. 403 when Steam rejects the key, so it isn't shown as "private".
 */
export async function getFriendIds(key: string, steamId: string, fetchFn: typeof fetch = fetch): Promise<string[] | null> {
  const res = await fetchFn(apiUrl("ISteamUser/GetFriendList/v1/", key, { steamid: steamId, relationship: "friend" }), { headers: API_HEADERS, signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (res.status === 401) return null;
  if (!res.ok) throw new SteamApiError("GetFriendList", res.status);
  const j = (await res.json()) as { friendslist?: { friends?: { steamid: string }[] } };
  return (j.friendslist?.friends ?? []).map((f) => f.steamid);
}

/** Log a failed Steam call for Pages real-time logs: endpoint and status only, never the URL (it holds the key). */
export function logSteamError(where: string, err: unknown): number | null {
  const status = err instanceof SteamApiError ? err.status : null;
  console.error(`[steam] ${where}: ${err instanceof SteamApiError ? err.message : "network error"}`);
  return status;
}
