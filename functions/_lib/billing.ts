// Stripe REST calls for the founder membership (no SDK: fetch only, so it runs in Pages Functions and in vitest).
// Never log the key, request headers or Stripe's free-text messages: only the HTTP status, error type and code.
import site from "../../site/site_config.json";
import { json, notConfigured, type Env } from "./env";
import { COOKIE, getCookie, readSession } from "./session";
import { PAID_STATUSES } from "./stripe";

export const API = "https://api.stripe.com/v1";
export const STRIPE_VERSION = "2026-11-18.endive";   // the same release train as js.stripe.com/endive/stripe.js
export const FOUNDER_PRICE = "price_1UkuD6J7i6CeYCAT5Jq3drGX";   // the price on the founders payment link (an ID, not a secret)
// Prices no longer sold that founders still pay on: their subscriptions stay founder memberships.
export const OLD_FOUNDER_PRICES = ["price_1Uhx0DJ7i6CeYCATWWyH0Rs3"];
export const FOUNDER_LIMIT: number = site.founders.limit;
export const STRIPE_TIMEOUT_MS = 8000;   // no Stripe call may hang the page or the webhook

export const founderPrice = (env: Env) => env.STRIPE_FOUNDER_PRICE_ID || FOUNDER_PRICE;
export const PROJECT = "dotawpa";   // checkout marks our subscriptions with this (metadata.project)

type Priced = { metadata?: Record<string, string> | null; items?: { data?: { price?: { id?: string } }[] } };

/** Is this subscription ours (Premium / Founder), and not another product on the same Stripe account? Any item at a price we
    sell or sold counts, and so does our checkout's mark, which outlives a price change. With no price to judge by, it counts. */
export function isOurs(env: Env, sub: Priced): boolean {
  if (sub.metadata?.project === PROJECT) return true;
  const ids = (sub.items?.data ?? []).flatMap(i => i.price?.id ?? []);
  if (!ids.length) {
    console.warn("stripe: subscription without a price, counted as ours");
    return true;
  }
  const ours = [founderPrice(env), FOUNDER_PRICE, ...OLD_FOUNDER_PRICES];
  return ids.some(id => ours.includes(id));
}

export class StripeError extends Error {
  constructor(public status: number, public type: string, public code: string, public param: string) {
    super(`stripe ${status} ${type} ${code}`.trim());
  }
}

export async function stripeApi<T>(env: Env, method: "GET" | "POST", path: string, params: Record<string, string> = {}, timeoutMs = STRIPE_TIMEOUT_MS, idempotencyKey?: string): Promise<T> {
  const form = new URLSearchParams(params).toString();
  const headers: Record<string, string> = { authorization: `Bearer ${env.STRIPE_SECRET_KEY}`, "stripe-version": STRIPE_VERSION };
  if (method === "POST") headers["content-type"] = "application/x-www-form-urlencoded";
  if (idempotencyKey) headers["idempotency-key"] = idempotencyKey;
  const r = await fetch(`${API}${path}${method === "GET" && form ? `?${form}` : ""}`,
    { method, headers, body: method === "POST" ? form : undefined, signal: AbortSignal.timeout(timeoutMs) });
  const body = (await r.json().catch(() => null)) as (T & { error?: { type?: string; code?: string; param?: string } }) | null;
  if (!r.ok || !body) {
    throw new StripeError(r.status, body?.error?.type ?? "", body?.error?.code ?? "", body?.error?.param ?? "");
  }
  return body;
}

export function logStripeError(what: string, err: unknown): void {
  console.error(`stripe: ${what} failed:`, err instanceof StripeError ? `${err.message} ${err.param}`.trim() : "network or unexpected error");
}

export type Member = { steamId: string; plan: string; customer: string | null };

/** The signed-in member (the Steam ID comes from the session cookie only, never from the browser's input),
    or the response to send instead: 500 not set up, 503 no Stripe key, 401 signed out. */
export async function requireMember(request: Request, env: Env): Promise<Member | Response> {
  const bad = notConfigured(env);
  if (bad) return bad;
  if (!env.STRIPE_SECRET_KEY) return json({ error: "payments not configured" }, 503);
  const steamId = await readSession(env.SESSION_SECRET, getCookie(request, COOKIE));
  const row = steamId
    ? await env.DB.prepare("SELECT plan, stripe_customer_id FROM users WHERE steam_id = ?1")
      .bind(steamId).first<{ plan: string; stripe_customer_id: string | null }>()
    : null;
  if (!steamId || !row) return json({ error: "signed out" }, 401);
  return { steamId, plan: row.plan, customer: row.stripe_customer_id };
}

export type Subscription = {
  id: string;
  status: string;
  cancel_at: number | null;
  cancel_at_period_end: boolean;
  metadata?: Record<string, string>;
  items: { data: { price: { id: string }; current_period_end?: number }[] };
};

/** This customer's subscriptions that are still running, whatever the price (ended ones aren't listed). */
export async function runningSubs(env: Env, customer: string, timeoutMs?: number): Promise<Subscription[]> {
  let list: { data: Subscription[] };
  try {
    list = await stripeApi<{ data: Subscription[] }>(env, "GET", "/subscriptions", { customer, limit: "20" }, timeoutMs);
  } catch (err) {
    if (err instanceof StripeError && err.code === "resource_missing") return [];   // a customer Stripe no longer has
    throw err;
  }
  return list.data.filter(s => PAID_STATUSES.has(s.status));
}

const founderOnly = (env: Env, subs: Subscription[]) => subs.filter(s => isOurs(env, s));

/** The running ones that are founder memberships. */
export async function founderSubs(env: Env, customer: string, timeoutMs?: number): Promise<Subscription[]> {
  return founderOnly(env, await runningSubs(env, customer, timeoutMs));
}

/** Store what a paid checkout session means for this Steam ID. The webhook and GET /api/checkout both use it, so running
    it twice changes nothing. With STRIPE_SECRET_KEY the plan follows what is running now. Returns null and writes nothing
    when the customer is only paying for something else on this Stripe account. Throws if Stripe can't be asked. */
export async function grantCheckout(env: Env, steamId: string, customer: string | null, ref?: string): Promise<"premium" | "free" | null> {
  let cust = customer;
  let plan: "premium" | "free" = "premium";
  if (cust && env.STRIPE_SECRET_KEY) {
    const stored = (await env.DB.prepare("SELECT stripe_customer_id FROM users WHERE steam_id = ?1")
      .bind(steamId).first<{ stripe_customer_id: string | null }>())?.stripe_customer_id;
    const running = await runningSubs(env, cust);
    const here = founderOnly(env, running).length > 0;
    if (!here && running.length) {
      console.error("stripe: paid checkout for another price, nothing changed", ref);
      return null;
    }
    const stays = stored && stored !== cust ? await runningSubs(env, stored) : [];
    const there = founderOnly(env, stays).length > 0;
    // Paying twice: we can only store one customer, so flag it. Cancelling or refunding is done by hand.
    if (here && there) console.error("stripe: two running subscriptions for one buyer, check by hand", ref);
    if (there) cust = stored!;   // never replace a customer who is still paying (a second payment, or an old event)
    else if (!here) {
      if (stays.length) return null;   // only something else runs there: leave the plan as it is
      else plan = "free";
    }
  }
  await env.DB.prepare(
    `INSERT INTO users (steam_id, plan, stripe_customer_id) VALUES (?1, ?3, ?2)
     ON CONFLICT(steam_id) DO UPDATE SET plan = ?3, stripe_customer_id = COALESCE(?2, stripe_customer_id)`,
  ).bind(steamId, cust, plan).run();
  return plan;
}

/** The stored customer has stopped paying: does another customer of the same buyer (a second payment) still pay?
    If so it is stored instead. Throws if Stripe can't be asked.
    ponytail: looks at the newest 1000 checkout sessions of the account; store the buyer's customers if sales outrun that. */
export async function moveToPayingCustomer(env: Env, ended: string): Promise<string | null> {
  const row = await env.DB.prepare("SELECT steam_id FROM users WHERE stripe_customer_id = ?1").bind(ended).first<{ steam_id: string }>();
  if (!row) return null;
  const params: Record<string, string> = { limit: "100" };
  for (let page = 0; page < 10; page++) {   // Workers limit the calls one request may make
    const { data, has_more } = await stripeApi<{ data: { id: string; status: string; client_reference_id: string | null; customer: string | null }[]; has_more?: boolean }>(
      env, "GET", "/checkout/sessions", params);
    for (const s of data) {
      if (s.client_reference_id !== row.steam_id || s.status !== "complete" || !s.customer || s.customer === ended) continue;
      if (!(await founderSubs(env, s.customer)).length) continue;
      await env.DB.prepare("UPDATE users SET stripe_customer_id = ?2 WHERE steam_id = ?1").bind(row.steam_id, s.customer).run();
      console.error("stripe: premium moved to the buyer's other running subscription, check by hand");
      return s.customer;
    }
    if (!has_more || !data.length) return null;
    params.starting_after = data[data.length - 1].id;
  }
  console.error("stripe: more checkout sessions than were searched for a second payment, check by hand");
  return null;
}

/** Scheduled to end? The portal sets cancel_at (flexible billing), our button sets cancel_at_period_end. */
export const isCancelling = (s: Subscription) => s.cancel_at_period_end || s.cancel_at != null;

const periodEnd = (s: Subscription) => s.items.data[0]?.current_period_end ?? null;

/** What /me/ shows. With more than one running subscription, "cancelling" means all of them are. */
export function summary(subs: Subscription[]) {
  if (!subs.length) return { member: false as const };
  const running = subs.filter(s => !isCancelling(s));
  const dates = (running.length ? running.map(periodEnd) : subs.map(s => s.cancel_at ?? periodEnd(s)))
    .filter((t): t is number => t != null);
  return {
    member: true as const,
    cancelling: !running.length,
    until: running.length || !dates.length ? null : Math.max(...dates),     // access ends (unix seconds)
    renews: running.length && dates.length ? Math.min(...dates) : null,     // next payment
  };
}
