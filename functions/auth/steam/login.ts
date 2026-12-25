import { callbackUrl, notConfigured, redirect, returnCookie, returnPath, type Handler } from "../../_lib/env";
import { steamLoginUrl } from "../../_lib/steam";

// GET /auth/steam/login → Steam's sign-in page, which returns to /auth/steam/callback.
export const onRequestGet: Handler = async ({ request, env }) => {
  const bad = notConfigured(env);
  if (bad) return bad;
  const url = new URL(request.url);
  const back = returnPath(url.searchParams.get("return"));
  // Always set or clear it, so an abandoned sign-in can't decide where a later one lands.
  return redirect(steamLoginUrl(callbackUrl(request), url.origin), [back === "/me/" ? returnCookie("", 0) : returnCookie(back, 600)]);
};
