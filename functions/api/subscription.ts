import { founderSubs, isCancelling, logStripeError, requireMember, stripeApi, STRIPE_TIMEOUT_MS, summary, type Member, type Subscription } from "../_lib/billing";
import { json, sameOrigin, type Env, type Handler } from "../_lib/env";

// The signed-in founder's membership, for /me/.
//   GET  → { member: false } or { member: true, cancelling, until, renews }
//   POST { action: "cancel" | "resume" } → the same shape after the change.
// "cancel" ends at the end of the paid period (cancel_at_period_end); "resume" takes that back, whether it was
// set here or in the Stripe portal. The subscription is found by the stored customer ID: the browser never
// names one. Premium itself is still switched only by /api/stripe-webhook.

const subsOf = (env: Env, me: Member, timeoutMs?: number) => (me.customer ? founderSubs(env, me.customer, timeoutMs) : Promise.resolve([]));

const update = (env: Env, id: string, params: Record<string, string>, timeoutMs: number) =>
  stripeApi<Subscription>(env, "POST", `/subscriptions/${encodeURIComponent(id)}`, params, timeoutMs);

async function resume(env: Env, sub: Subscription, timeoutMs: number): Promise<Subscription> {
  // Only one of the two may be sent, and which one is set depends on where the cancel came from.
  const after = await update(env, sub.id, sub.cancel_at_period_end
    ? { cancel_at_period_end: "false" }
    : { cancel_at: "", proration_behavior: "none" }, timeoutMs);
  if (isCancelling(after)) throw new Error("still cancelling");
  return after;
}

export const onRequestGet: Handler = async ({ request, env }) => {
  const me = await requireMember(request, env);
  if (me instanceof Response) return me;
  try {
    return json(summary(await subsOf(env, me)));
  } catch (err) {
    logStripeError("membership lookup", err);
    return json({ error: "unavailable" }, 502);
  }
};

export const onRequestPost: Handler = async ({ request, env }) => {
  if (!sameOrigin(request)) return json({ error: "wrong origin" }, 403);
  const me = await requireMember(request, env);
  if (me instanceof Response) return me;
  const action = ((await request.json().catch(() => null)) as { action?: unknown } | null)?.action;
  if (action !== "cancel" && action !== "resume") return json({ error: "bad action" }, 400);
  const until = Date.now() + STRIPE_TIMEOUT_MS;   // one limit for the whole request, not one per Stripe call
  const left = () => Math.max(1, until - Date.now());
  try {
    const subs = await subsOf(env, me, left());
    if (!subs.length) return json({ error: "no membership" }, 404);
    const after: Subscription[] = [];
    for (const s of subs) {
      if (action === "cancel") after.push(isCancelling(s) ? s : await update(env, s.id, { cancel_at_period_end: "true" }, left()));
      else after.push(isCancelling(s) ? await resume(env, s, left()) : s);
    }
    return json(summary(after));
  } catch (err) {
    logStripeError(action, err);
    return json({ error: "unavailable" }, 502);
  }
};
