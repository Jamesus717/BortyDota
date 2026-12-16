// A small signed session cookie: "<steamId>.<expiresEpoch>.<hmac>". No server-side store needed.
const enc = new TextEncoder();
export const COOKIE = "wpa_session";
const MAX_AGE = 60 * 60 * 24 * 30; // 30 days

async function hmac(secret: string, data: string): Promise<string> {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(data)));
  return btoa(String.fromCharCode(...sig)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function safeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

export async function makeSession(secret: string, steamId: string, now = Date.now()): Promise<string> {
  const exp = Math.floor(now / 1000) + MAX_AGE;
  const payload = `${steamId}.${exp}`;
  return `${payload}.${await hmac(secret, payload)}`;
}

export async function readSession(secret: string, token: string | null | undefined, now = Date.now()): Promise<string | null> {
  if (!token) return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  const [steamId, exp, sig] = parts;
  if (!/^\d{17}$/.test(steamId) || !/^\d+$/.test(exp)) return null;
  if (Number(exp) < Math.floor(now / 1000)) return null;
  return safeEqual(sig, await hmac(secret, `${steamId}.${exp}`)) ? steamId : null;
}

export function sessionCookie(value: string): string {
  return `${COOKIE}=${value}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${MAX_AGE}`;
}
export const clearCookie = `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;

// A readable "signed in" hint (no id, no secret) so static pages only call /api/me when it's worth it.
export const HINT = "wpa_hint";
export const hintCookie = `${HINT}=1; Path=/; Secure; SameSite=Lax; Max-Age=${MAX_AGE}`;
export const clearHint = `${HINT}=; Path=/; Secure; SameSite=Lax; Max-Age=0`;

export function getCookie(req: Request, name: string): string | null {
  const h = req.headers.get("cookie") ?? "";
  for (const part of h.split(/;\s*/)) {
    const i = part.indexOf("=");
    if (i > 0 && part.slice(0, i) === name) return part.slice(i + 1);
  }
  return null;
}
