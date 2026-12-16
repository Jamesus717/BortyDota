import { callbackUrl, notConfigured, redirect, type Handler } from "../../_lib/env";
import { steamLoginUrl } from "../../_lib/steam";

// GET /auth/steam/login → Steam's sign-in page, which returns to /auth/steam/callback.
export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  return redirect(steamLoginUrl(callbackUrl(request), new URL(request.url).origin));
};
