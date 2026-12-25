import { FOUNDER_LIMIT, founderPrice, founderSubs, grantCheckout, logStripeError, PROJECT, requireMember, stripeApi, StripeError, STRIPE_TIMEOUT_MS, type Member } from "../_lib/billing";
import { json, sameOrigin, type Env, type Handler } from "../_lib/env";

// POST /api/checkout → { client_secret } for Stripe's embedded checkout form on our own page (static/founders.js).
//   409 { error: "already" | "full" }, 401 signed out, 503 no key (the page then uses the payment link).
// The paid session reaches /api/stripe-webhook with client_reference_id = the signed-in Steam ID, same as the link.
// Managed Payments (Stripe is the seller and handles tax) as on the payment link. It rejects automatic_tax,
// tax_id_collection and friends on a Checkout Session, so they are not sent.
//
// GET /api/checkout?session_id=cs_... → { status: "open" | "complete" | "expired" }, for your own session only.
//   A paid one whose subscription is running also turns Premium on, in case the webhook never arrives.

const CHECK_MS = 3000;          // longest the buyer waits on each call of the double-pay check
const SESSION_MINUTES = 31;   // Stripe's minimum is 30: short, so an old open form can't be paid long after the spots filled
const BUCKET_SECONDS = 60;    // the same request within one bucket gets the same session back from Stripe

type Session = { id: string; status: string; client_reference_id: string | null; customer: string | null; created: number; metadata?: Record<string, string> | null };

/** A form this site made for this buyer: the only kind we close. */
const ours = (s: Session, me: Member) => s.client_reference_id === me.steamId && s.metadata?.project === PROJECT;

/** One time limit shared by the calls of a loop: what is left of it, at most `max`. */
function deadline(): (max: number) => number {
  const until = Date.now() + STRIPE_TIMEOUT_MS;
  return max => Math.max(1, Math.min(max, until - Date.now()));
}

/** Closes a payment form. True if it couldn't be closed because it has been paid. Never throws. */
async function closeForm(env: Env, id: string, left: (max: number) => number): Promise<boolean> {
  try {
    await stripeApi(env, "POST", `/checkout/sessions/${id}/expire`, {}, left(CHECK_MS));
  } catch (err) {
    logStripeError("closing another payment form", err);
    try {
      return (await stripeApi<Session>(env, "GET", `/checkout/sessions/${id}`, {}, left(CHECK_MS))).status === "complete";
    } catch (again) {
      logStripeError("checking a form that didn't close", again);
    }
  }
  return false;
}

/** A first-time buyer has no stored customer until the webhook lands, so look at Stripe's latest checkout sessions:
    close this buyer's still-open forms (another tab). Returns null if one turns out to be paid while closing it or a
    paid one has a running subscription, else the
    IDs of this buyer's earlier sessions.
    ponytail: only the newest 100 sessions of the account; page through them if sales ever outrun that. */
async function paidElsewhere(env: Env, me: Member): Promise<string[] | null> {
  // The check must never stop a sale: if listing or closing fails or is slow, log it and carry on.
  let sessions: Session[] = [];
  try {
    sessions = (await stripeApi<{ data: Session[] }>(env, "GET", "/checkout/sessions", { limit: "100" }, CHECK_MS)).data;
  } catch (err) {
    logStripeError("session list, selling without the double-pay check", err);
  }
  const left = deadline();   // one limit for the whole loop, not one per session
  const mine = sessions.filter(s => s.client_reference_id === me.steamId);
  let paid = false;
  for (const s of mine) {
    if (s.status === "open") {
      if (ours(s, me) && await closeForm(env, s.id, left)) paid = true;
    } else if (s.status === "complete" && s.customer && s.customer !== me.customer && (await founderSubs(env, s.customer, left(STRIPE_TIMEOUT_MS))).length) return null;
  }
  return paid ? null : mine.map(s => s.id).sort();
}

/** Two requests either side of a bucket edge get two keys, so two forms: look again and leave only the newest open.
    Every request orders them the same way (created, then ID), so two of them never close each other.
    True if an older form turns out to be paid: then the newest is closed too. Failing here never stops a sale. */
async function closeOlderForms(env: Env, me: Member): Promise<boolean> {
  let open: Session[] = [];
  try {
    const { data } = await stripeApi<{ data: Session[] }>(env, "GET", "/checkout/sessions", { limit: "100" }, CHECK_MS);
    open = data.filter(s => s.status === "open" && ours(s, me)).sort((a, b) => b.created - a.created || b.id.localeCompare(a.id));
  } catch (err) {
    logStripeError("session list, not closing older payment forms", err);
  }
  const left = deadline();
  const [newest, ...older] = open;
  let paid = false;
  for (const s of older) if (await closeForm(env, s.id, left)) paid = true;
  if (paid) await closeForm(env, newest.id, left);
  return paid;
}

/** Stripe's Idempotency-Key. It covers every parameter (Stripe errors on the same key with other ones) and the buyer's
    earlier sessions, so once one has been closed or has expired the next try gets a new form, not the old one. */
async function idempotencyKey(params: Record<string, string>, seen: string[]): Promise<string> {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify([params, seen])));
  return "checkout-" + Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("");
}

export const onRequestPost: Handler = async ({ request, env }) => {
  if (!sameOrigin(request)) return json({ error: "wrong origin" }, 403);
  const me = await requireMember(request, env);
  if (me instanceof Response) return me;
  if (me.plan === "premium") return json({ error: "already" }, 409);
  // The payment link's 50-checkout limit doesn't cover sessions made here, so count founders ourselves.
  const taken = await env.DB.prepare("SELECT COUNT(*) AS n FROM users WHERE plan = 'premium'").bind().first<{ n: number }>();
  if ((taken?.n ?? 0) >= FOUNDER_LIMIT) return json({ error: "full" }, 409);
  try {
    // Paid but the webhook hasn't landed yet: don't sell a second subscription.
    if (me.customer && (await founderSubs(env, me.customer)).length) return json({ error: "already" }, 409);
    const seen = await paidElsewhere(env, me);
    if (!seen) return json({ error: "already" }, 409);
    const origin = new URL(request.url).origin;
    const params: Record<string, string> = {
      mode: "subscription",
      ui_mode: "form",
      "line_items[0][price]": founderPrice(env),
      "line_items[0][quantity]": "1",
      "managed_payments[enabled]": "true",
      client_reference_id: me.steamId,
      "metadata[project]": PROJECT,
      "metadata[tier]": "founder",
      "metadata[steam_id]": me.steamId,
      "subscription_data[metadata][project]": PROJECT,
      "subscription_data[metadata][steam_id]": me.steamId,
      return_url: `${origin}/me/?founder=1&session_id={CHECKOUT_SESSION_ID}`,
      integration_identifier: "dotawpa_founders",
      // From the bucket, not the clock, so two same-moment requests send identical parameters.
      expires_at: String((Math.floor(Date.now() / 1000 / BUCKET_SECONDS) + 1) * BUCKET_SECONDS + SESSION_MINUTES * 60),
    };
    const create = async (extra: Record<string, string>) => {
      const all = { ...params, ...extra };
      const key = await idempotencyKey(all, seen);
      for (let tries = 1; ; tries++) {
        try {
          return await stripeApi<{ client_secret?: string }>(env, "POST", "/checkout/sessions", all, STRIPE_TIMEOUT_MS, key);
        } catch (err) {
          // 409: the twin request is still being made. Wait for it, then the same key returns its session.
          if (!(err instanceof StripeError && err.status === 409) || tries >= 4) throw err;
          await new Promise(res => setTimeout(res, 500));
        }
      }
    };
    let session: { client_secret?: string };
    try {
      session = await create(me.customer ? { customer: me.customer } : {});
    } catch (err) {
      if (!(me.customer && err instanceof StripeError && err.code === "resource_missing" && err.param === "customer")) throw err;
      session = await create({});
    }
    if (!session.client_secret) throw new Error("no client_secret");
    if (await closeOlderForms(env, me)) return json({ error: "already" }, 409);
    return json({ client_secret: session.client_secret });
  } catch (err) {
    logStripeError("checkout", err);
    return json({ error: "payment form unavailable" }, 502);
  }
};

export const onRequestGet: Handler = async ({ request, env }) => {
  const me = await requireMember(request, env);
  if (me instanceof Response) return me;
  const id = new URL(request.url).searchParams.get("session_id") ?? "";
  if (!/^cs_[A-Za-z0-9_]{1,250}$/.test(id)) return json({ error: "bad session" }, 400);
  try {
    const s = await stripeApi<Session & { payment_status?: string; subscription?: string | null }>(env, "GET", `/checkout/sessions/${id}`);
    if (s.client_reference_id !== me.steamId) return json({ error: "not found" }, 404);
    const paid = s.payment_status === "paid" || s.payment_status === "no_payment_required";
    if (me.plan !== "premium" && s.status === "complete" && paid && s.customer && s.subscription) {
      // The webhook may be lost. Only this session's own subscription counts, running and at a founder price.
      try {
        if ((await founderSubs(env, s.customer)).some(x => x.id === s.subscription)) await grantCheckout(env, me.steamId, s.customer, id);
      } catch (err) {
        logStripeError("turning on a paid membership", err);
      }
    }
    return json({ status: s.status });
  } catch (err) {
    logStripeError("session lookup", err);
    return json({ error: "unavailable" }, 502);
  }
};
