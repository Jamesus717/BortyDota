// Shared bits for the profile routes (Cloudflare Pages Functions).
// Files in functions/_lib/ export no onRequest handlers, so Pages doesn't turn them into routes.
export interface Env {
  DB: D1Database;
  ASSETS: Fetcher;                 // the static site (Pages gives every Function this binding): /api/build reads /data/builds/
  SESSION_SECRET: string;
  STEAM_WEB_API_KEY: string;
  STRATZ_TOKEN?: string;           // only /api/games needs it (direct calls: local dev; Workers are refused)
  STRATZ_RELAY_URL?: string;       // relay/stratz-relay.mjs, e.g. https://relay.secretstats.co.uk/report (relay host unchanged by the BortyDota rename)
  STRATZ_RELAY_SECRET?: string;    // shared with the relay (its RELAY_SECRET)
  STRATZ_DAILY_CAP?: string;       // site STRATZ calls per UTC day (default 300)
  STRIPE_WEBHOOK_SECRET?: string;  // only /api/stripe-webhook needs it
  STRIPE_SECRET_KEY?: string;      // restricted key: /api/checkout and /api/subscription
  STRIPE_FOUNDER_PRICE_ID?: string; // overrides the live founder price (test mode)
  DEV_TEST_MODE?: string;          // "1" only in .dev.vars: local premium tests (functions/_lib/dev.ts)
}

export type Handler = PagesFunction<Env>;

export const json = (data: unknown, status = 200, extra: HeadersInit = {}) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", ...extra },
  });

/** A 500 when the secret is missing or short (< 32 chars) or D1 isn't bound, else null. */
export function notConfigured(env: Partial<Env>): Response | null {
  if (!env.SESSION_SECRET || env.SESSION_SECRET.length < 32 || !env.DB || !env.STEAM_WEB_API_KEY) {
    return json({ error: "server not configured" }, 500);
  }
  return null;
}

/** True unless the browser says the request came from another site. Guards the POSTs that act on a member's money. */
export function sameOrigin(req: Request): boolean {
  const origin = req.headers.get("origin");
  return !origin || origin === new URL(req.url).origin;
}

/** Our Steam callback on whatever host served the request (bortybranch, production, localhost). */
export const callbackUrl = (req: Request) => `${new URL(req.url).origin}/auth/steam/callback`;

/** A redirect with any number of Set-Cookie headers. */
export function redirect(location: string, cookies: string[] = []): Response {
  const h = new Headers({ location, "cache-control": "no-store" });
  for (const c of cookies) h.append("set-cookie", c);
  return new Response(null, { status: 302, headers: h });
}

/* Where sign-in may land besides /me/: our own pages only, matched exactly, never a URL taken from the request. */
const RETURN_PATHS = ["/founders/"];
export const RETURN_COOKIE = "wpa_return";
export const returnPath = (asked: string | null) => RETURN_PATHS.find((p) => p === asked) ?? "/me/";
export const returnCookie = (value: string, maxAge: number) =>
  `${RETURN_COOKIE}=${value}; Path=/auth/steam; HttpOnly; Secure; SameSite=Lax; Max-Age=${maxAge}`;
