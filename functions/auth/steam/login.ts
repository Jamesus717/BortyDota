import { callbackUrl, notConfigured, redirect, type Handler } from "../../_lib/env";
import { readState, stateCookie } from "../../_lib/session";
import { steamLoginUrl } from "../../_lib/steam";

// GET /auth/steam/login → Steam's sign-in page, which returns to /auth/steam/callback?state=...
export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  const state = readState(request) ?? crypto.randomUUID();
  return redirect(steamLoginUrl(`${callbackUrl(request)}?state=${state}`, new URL(request.url).origin), [stateCookie(state)]);
};
