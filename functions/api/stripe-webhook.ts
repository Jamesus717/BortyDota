import { logStripeError, runningSubs } from "../_lib/billing";
import { json, type Handler } from "../_lib/env";
import { PAID_STATUSES, verifyStripeSignature } from "../_lib/stripe";

// POST /api/stripe-webhook: Stripe tells us about founder payments. Sets users.plan to 'premium' or 'free'.
//  - checkout.session.completed: client_reference_id is the buyer's SteamID64 (me.js adds it to the payment link).
//    Upserts the user (they may pay before their first sign-in finishes) and stores the Stripe customer ID.
//    checkout.session.async_payment_succeeded (delayed methods, e.g. bank debit) is handled the same way.
//    These can be late or resent too, so with STRIPE_SECRET_KEY the plan follows what is running now.
//  - customer.subscription.updated / .deleted: no Steam ID in these, so match on the stored customer ID.
//    Events can arrive late, twice or out of order, and a customer can have two subscriptions, so with
//    STRIPE_SECRET_KEY set we ask Stripe what is running now. If that fails: 500 and no change, Stripe sends it again
//    (for up to 3 days). Without the key the event decides.
// Secret: STRIPE_WEBHOOK_SECRET (whsec_...) in Cloudflare Pages env vars, never in the repo.
// Any 2xx tells Stripe to stop retrying, so return 400 only for bad signatures and 500 only for real failures.

type Obj = Record<string, unknown>;
type Event = { id?: string; type?: string; data?: { object?: Obj } };

const STEAM_ID = /^\d{17}$/;
const str = (v: unknown) => (typeof v === "string" && v ? v : null);
// customer can be an ID or an expanded object.
const customerId = (o: Obj) => str(o.customer) ?? str((o.customer as Obj | null)?.id);

export const onRequestPost: Handler = async ({ request, env }) => {
  const secret = env.STRIPE_WEBHOOK_SECRET;
  if (!secret || !env.DB) return json({ error: "server not configured" }, 500);
  const body = await request.text();
  if (!(await verifyStripeSignature(body, request.headers.get("stripe-signature"), secret))) {
    return json({ error: "bad signature" }, 400);
  }
  let event: Event;
  try { event = JSON.parse(body); } catch { return json({ error: "bad json" }, 400); }
  const o = event.data?.object ?? {};

  if (event.type === "checkout.session.completed" || event.type === "checkout.session.async_payment_succeeded") {
    const steamId = str(o.client_reference_id);
    const paid = o.payment_status === "paid" || o.payment_status === "no_payment_required";
    if (!steamId || !STEAM_ID.test(steamId)) {
      console.warn("stripe-webhook: checkout without a Steam ID", event.id);  // the buyer wasn't signed in: fix by hand
      return json({ ok: true, matched: false });
    }
    if (!paid) return json({ ok: true, matched: false, reason: "not paid" });
    let cust = customerId(o);
    let plan = "premium";
    if (cust && env.STRIPE_SECRET_KEY) {
      try {
        const stored = (await env.DB.prepare("SELECT stripe_customer_id FROM users WHERE steam_id = ?1")
          .bind(steamId).first<{ stripe_customer_id: string | null }>())?.stripe_customer_id;
        const here = (await runningSubs(env, cust)).length > 0;
        const there = !!stored && stored !== cust && (await runningSubs(env, stored)).length > 0;
        // Paying twice: we can only store one customer, so say which two. Cancelling or refunding is done by hand.
        if (here && there) console.error("stripe-webhook: two running subscriptions for one buyer, check by hand", stored, cust, event.id);
        if (!here) {
          if (there) cust = stored!;   // an old event: keep the customer who is paying now
          else plan = "free";
        }
      } catch (err) {
        logStripeError("webhook lookup", err);
        return json({ error: "could not ask Stripe" }, 500);
      }
    }
    await env.DB.prepare(
      `INSERT INTO users (steam_id, plan, stripe_customer_id) VALUES (?1, ?3, ?2)
       ON CONFLICT(steam_id) DO UPDATE SET plan = ?3, stripe_customer_id = COALESCE(?2, stripe_customer_id)`,
    ).bind(steamId, cust, plan).run();
    return json({ ok: true, matched: true, plan });
  }

  if (event.type === "customer.subscription.updated" || event.type === "customer.subscription.deleted") {
    const cust = customerId(o);
    if (!cust) return json({ ok: true, matched: false });
    let paid = event.type === "customer.subscription.updated" && PAID_STATUSES.has(String(o.status));
    if (env.STRIPE_SECRET_KEY) {
      try { paid = (await runningSubs(env, cust)).length > 0; } catch (err) {
        logStripeError("webhook lookup", err);
        return json({ error: "could not ask Stripe" }, 500);
      }
    }
    const plan = paid ? "premium" : "free";
    const r = await env.DB.prepare("UPDATE users SET plan = ?2 WHERE stripe_customer_id = ?1").bind(cust, plan).run();
    const matched = ((r as { meta?: { changes?: number } }).meta?.changes ?? 0) > 0;
    if (!matched) console.warn("stripe-webhook: no user for customer", cust, event.id);
    return json({ ok: true, matched, plan });
  }

  return json({ ok: true, ignored: event.type ?? null });
};
