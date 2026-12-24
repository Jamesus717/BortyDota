import { FOUNDER_LIMIT, founderPrice, founderSubs, logStripeError, requireMember, stripeApi, StripeError, STRIPE_TIMEOUT_MS, type Member } from "../_lib/billing";
import { json, sameOrigin, type Env, type Handler } from "../_lib/env";

// POST /api/checkout → { client_secret } for Stripe's embedded checkout form on our own page (static/founders.js).
//   409 { error: "already" | "full" }, 401 signed out, 503 no key (the page then uses the payment link).
// The paid session reaches /api/stripe-webhook with client_reference_id = the signed-in Steam ID, same as the link.
// Managed Payments (Stripe is the seller and handles tax) as on the payment link. It rejects automatic_tax,
// tax_id_collection and friends on a Checkout Session, so they are not sent.
//
// GET /api/checkout?session_id=cs_... → { status: "open" | "complete" | "expired" }, for your own session only.

const CHECK_MS = 3000;          // longest the buyer waits on each call of the double-pay check
const SESSION_MINUTES = 31;   // Stripe's minimum is 30: short, so an old open form can't be paid long after the spots filled

type Session = { id: string; status: string; client_reference_id: string | null; customer: string | null };

/** A first-time buyer has no stored customer until the webhook lands, so look at Stripe's latest checkout sessions:
    close this buyer's still-open forms (another tab), and report a paid one whose subscription is running.
    ponytail: only the newest 100 sessions of the account; page through them if sales ever outrun that. */
async function paidElsewhere(env: Env, me: Member): Promise<boolean> {
  // The check must never stop a sale: if listing or closing fails or is slow, log it and carry on.
  let sessions: Session[] = [];
  try {
    sessions = (await stripeApi<{ data: Session[] }>(env, "GET", "/checkout/sessions", { limit: "100" }, CHECK_MS)).data;
  } catch (err) {
    logStripeError("session list, selling without the double-pay check", err);
  }
  const until = Date.now() + STRIPE_TIMEOUT_MS;   // one limit for the whole loop, not one per session
  const left = (max: number) => Math.max(1, Math.min(max, until - Date.now()));
  for (const s of sessions.filter(s => s.client_reference_id === me.steamId)) {
    if (s.status === "open") {
      await stripeApi(env, "POST", `/checkout/sessions/${s.id}/expire`, {}, left(CHECK_MS))
        .catch(err => logStripeError("closing another payment form", err));
    } else if (s.status === "complete" && s.customer && s.customer !== me.customer && (await founderSubs(env, s.customer, left(STRIPE_TIMEOUT_MS))).length) return true;
  }
  return false;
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
    if (await paidElsewhere(env, me)) return json({ error: "already" }, 409);
    const origin = new URL(request.url).origin;
    const params: Record<string, string> = {
      mode: "subscription",
      ui_mode: "form",
      "line_items[0][price]": founderPrice(env),
      "line_items[0][quantity]": "1",
      "managed_payments[enabled]": "true",
      client_reference_id: me.steamId,
      "metadata[project]": "dotawpa",
      "metadata[tier]": "founder",
      "metadata[steam_id]": me.steamId,
      "subscription_data[metadata][project]": "dotawpa",
      "subscription_data[metadata][steam_id]": me.steamId,
      return_url: `${origin}/me/?founder=1&session_id={CHECKOUT_SESSION_ID}`,
      integration_identifier: "dotawpa_founders",
      expires_at: String(Math.floor(Date.now() / 1000) + SESSION_MINUTES * 60),
    };
    const create = (extra: Record<string, string>) =>
      stripeApi<{ client_secret?: string }>(env, "POST", "/checkout/sessions", { ...params, ...extra });
    let session: { client_secret?: string };
    try {
      session = await create(me.customer ? { customer: me.customer } : {});
    } catch (err) {
      if (!(me.customer && err instanceof StripeError && err.code === "resource_missing" && err.param === "customer")) throw err;
      session = await create({});
    }
    if (!session.client_secret) throw new Error("no client_secret");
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
    const s = await stripeApi<{ status: string; client_reference_id: string | null }>(env, "GET", `/checkout/sessions/${id}`);
    if (s.client_reference_id !== me.steamId) return json({ error: "not found" }, 404);
    return json({ status: s.status });
  } catch (err) {
    logStripeError("session lookup", err);
    return json({ error: "unavailable" }, 502);
  }
};
