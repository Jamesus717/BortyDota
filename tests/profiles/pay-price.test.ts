import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { onRequestPost as webhook } from "../../functions/api/stripe-webhook";
import { FOUNDER_PRICE, OLD_FOUNDER_PRICES, PROJECT } from "../../functions/_lib/billing";
import { signStripePayload } from "../../functions/_lib/stripe";

// Only our own Premium / Founder subscriptions count. Stripe is mocked: no network, no real keys.
const WHSEC = "whsec_test_" + "a".repeat(24);
const ID = "7656119" + "8000000001";
const KEY = { STRIPE_SECRET_KEY: "rk_test_not_a_real_key" };
const UPDATED = "customer.subscription.updated";
const DELETED = "customer.subscription.deleted";

const sub = (prices: string[] = [FOUNDER_PRICE], extra: Record<string, unknown> = {}) =>
  ({ customer: "cus_1", status: "active", items: { data: prices.map(id => ({ price: { id } })) }, ...extra });
const other = (extra: Record<string, unknown> = {}) => sub(["price_other"], extra);

/** Stripe answering with these running subscriptions per customer. Returns the customers asked about. */
function stripe(subs: Record<string, unknown[]>, status = 200) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", async (url: string) => {
    const customer = new URL(url).searchParams.get("customer")!;
    asked.push(customer);
    return new Response(JSON.stringify({ data: subs[customer] ?? [] }), { status });
  });
  return asked;
}

async function send(type: string, object: unknown, env: Record<string, unknown> = KEY, stored = "cus_1") {
  const writes: unknown[][] = [];
  const DB = { prepare: () => ({ bind: (...p: unknown[]) => ({
    first: async () => ({ stripe_customer_id: stored }),
    run: async () => { writes.push(p); return { meta: { changes: 1 } }; },
  }) }) };
  const body = JSON.stringify({ id: "evt_1", type, data: { object } });
  const request = new Request("https://x.test/api/stripe-webhook",
    { method: "POST", body, headers: { "stripe-signature": await signStripePayload(body, WHSEC) } });
  const r = await (webhook as unknown as (c: unknown) => Promise<Response>)({ request, env: { DB, STRIPE_WEBHOOK_SECRET: WHSEC, ...env } });
  return { status: r.status, writes };
}

let said: unknown[][];
beforeEach(() => {
  said = [];
  for (const level of ["warn", "error"] as const) vi.spyOn(console, level).mockImplementation((...a) => { said.push(a); });
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe("another product on the same Stripe account", () => {
  it.each([[UPDATED, "active"], [UPDATED, "canceled"], [DELETED, "canceled"]])("%s (%s): plan unchanged, 200, one log line", async (type, status) => {
    for (const env of [KEY, {}]) {
      said = [];
      const asked = stripe({}, 500);   // Stripe being down must not make it retry
      expect(await send(type, other({ status }), env)).toEqual({ status: 200, writes: [] });
      expect(asked).toEqual([]);
      expect(said).toHaveLength(1);
      expect(JSON.stringify(said)).not.toContain("cus_1");
    }
  });
  it("paid checkout for it changes nothing", async () => {
    stripe({ cus_new: [other()] });
    const session = { client_reference_id: ID, customer: "cus_new", payment_status: "paid" };
    for (const type of ["checkout.session.completed", "checkout.session.async_payment_succeeded"]) {
      expect(await send(type, session)).toEqual({ status: 200, writes: [] });
    }
    expect(JSON.stringify(said)).not.toContain("cus_");
  });
  it("our own ended subscription drops to free even though the other product still runs", async () => {
    stripe({ cus_1: [other()] });
    expect((await send(DELETED, sub(undefined, { status: "canceled" }))).writes).toEqual([["cus_1", "free"]]);
  });
  it("an old checkout event doesn't turn Premium on because the stored customer pays for something else", async () => {
    stripe({ cus_1: [other()] });
    const session = { client_reference_id: ID, customer: "cus_old", payment_status: "paid" };
    expect(await send("checkout.session.completed", session)).toEqual({ status: 200, writes: [] });
  });
});

describe("existing payers keep access", () => {
  it.each([
    ["the founder price", sub()],
    ["an old price", sub([...OLD_FOUNDER_PRICES])],
    ["our price next to another item", sub(["price_other", FOUNDER_PRICE])],
    ["our checkout's mark on a price no longer configured", other({ metadata: { project: PROJECT } })],
    ["no price on the subscription", { customer: "cus_1", status: "active" }],
  ])("%s", async (_name, s) => {
    stripe({ cus_1: [s] });
    expect((await send(UPDATED, s)).writes).toEqual([["cus_1", "premium"]]);
    expect((await send(UPDATED, s, {})).writes).toEqual([["cus_1", "premium"]]);
  });
  it("the built-in price still counts when the configured price is changed", async () => {
    stripe({ cus_1: [sub()] });
    expect((await send(UPDATED, sub(), { ...KEY, STRIPE_FOUNDER_PRICE_ID: "price_new" })).writes).toEqual([["cus_1", "premium"]]);
  });
  it("with no price configured, the built-in one is what counts", async () => {
    stripe({ cus_1: [sub()] });
    expect((await send(UPDATED, sub(), { ...KEY, STRIPE_FOUNDER_PRICE_ID: "" })).writes).toEqual([["cus_1", "premium"]]);
  });
});
