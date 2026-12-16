// Stripe webhook signature check (no SDK: Web Crypto only, so it runs in Pages Functions and in vitest).
// Header: Stripe-Signature: t=<unix secs>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">[,v1=...]
// https://docs.stripe.com/webhooks#verify-manually

const enc = new TextEncoder();

async function hmacHex(secret: string, msg: string): Promise<string> {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(msg)));
  return Array.from(sig, b => b.toString(16).padStart(2, "0")).join("");
}

function sameHex(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/** True when the header signs this exact body with the secret, within `toleranceSecs` of now. */
export async function verifyStripeSignature(
  body: string, header: string | null, secret: string, nowSecs = Math.floor(Date.now() / 1000), toleranceSecs = 300,
): Promise<boolean> {
  if (!header || !secret) return false;
  let t = "";
  const v1: string[] = [];
  for (const part of header.split(",")) {
    const [k, v] = part.split("=", 2).map(s => s.trim());
    if (k === "t") t = v;
    else if (k === "v1" && v) v1.push(v);
  }
  if (!/^\d+$/.test(t) || !v1.length) return false;
  if (Math.abs(nowSecs - Number(t)) > toleranceSecs) return false;
  const want = await hmacHex(secret, `${t}.${body}`);
  return v1.some(s => sameHex(s, want));
}

/** Build a valid header (tests, and local replays). */
export async function signStripePayload(body: string, secret: string, t = Math.floor(Date.now() / 1000)): Promise<string> {
  return `t=${t},v1=${await hmacHex(secret, `${t}.${body}`)}`;
}

/** Subscription statuses that keep Premium on. past_due keeps it while Stripe retries the card. */
export const PAID_STATUSES = new Set(["active", "trialing", "past_due"]);
