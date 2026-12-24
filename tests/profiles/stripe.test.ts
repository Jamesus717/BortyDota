import { describe, it, expect, vi, afterEach } from "vitest";
import { onRequestPost as webhook } from "../../functions/api/stripe-webhook";
import { signStripePayload, verifyStripeSignature } from "../../functions/_lib/stripe";

const WHSEC = "whsec_test_" + "a".repeat(24);
const ID = "7656119" + "8000000001";

/** A fake D1 that records each query's SQL and bound params. `changes` is what run() reports. */
function fakeDb(changes = 1) {
  const calls: { sql: string; params: unknown[] }[] = [];
  const db = {
    prepare: (sql: string) => ({
      bind: (...params: unknown[]) => {
        calls.push({ sql, params });
        return { run: async () => ({ meta: { changes } }) };
      },
    }),
  };
  return { db: db as unknown as D1Database, calls };
}

const call = (request: Request, env: Record<string, unknown>) =>
  (webhook as unknown as (ctx: unknown) => Promise<Response>)({ request, env });

async function post(event: unknown, env: Record<string, unknown>, sign: (b: string) => Promise<string> = b => signStripePayload(b, WHSEC)) {
  const body = JSON.stringify(event);
  const req = new Request("https://x.test/api/stripe-webhook", {
    method: "POST", body, headers: { "stripe-signature": await sign(body), "content-type": "application/json" },
  });
  return call(req, env);
}

const completed = (extra: Record<string, unknown> = {}) => ({
  id: "evt_1", type: "checkout.session.completed",
  data: { object: { client_reference_id: ID, customer: "cus_123", payment_status: "paid", mode: "subscription", ...extra } },
});
const sub = (type: string, status: string) => ({ id: "evt_2", type, data: { object: { customer: "cus_123", status } } });

afterEach(() => vi.restoreAllMocks());

describe("stripe signature", () => {
  it("accepts its own signature and rejects a changed body, wrong secret or old timestamp", async () => {
    const body = '{"a":1}';
    const h = await signStripePayload(body, WHSEC);
    expect(await verifyStripeSignature(body, h, WHSEC)).toBe(true);
    expect(await verifyStripeSignature('{"a":2}', h, WHSEC)).toBe(false);
    expect(await verifyStripeSignature(body, h, "whsec_other")).toBe(false);
    const old = await signStripePayload(body, WHSEC, Math.floor(Date.now() / 1000) - 3600);
    expect(await verifyStripeSignature(body, old, WHSEC)).toBe(false);
    expect(await verifyStripeSignature(body, null, WHSEC)).toBe(false);
    expect(await verifyStripeSignature(body, "garbage", WHSEC)).toBe(false);
  });
  it("accepts any matching v1 (Stripe sends several while a secret is rolled)", async () => {
    const body = "{}";
    const good = await signStripePayload(body, WHSEC, 1000);
    const h = `t=1000,v1=${"0".repeat(64)},${good.split(",")[1]}`;
    expect(await verifyStripeSignature(body, h, WHSEC, 1000)).toBe(true);
  });
});

describe("/api/stripe-webhook", () => {
  it("rejects a bad signature with 400 and touches nothing", async () => {
    const { db, calls } = fakeDb();
    const r = await post(completed(), { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC }, b => signStripePayload(b, "whsec_wrong"));
    expect(r.status).toBe(400);
    expect(calls).toHaveLength(0);
  });
  it("is a 500 without the secret configured", async () => {
    const { db, calls } = fakeDb();
    const r = await post(completed(), { DB: db });
    expect(r.status).toBe(500);
    expect(calls).toHaveLength(0);
  });
  it("checkout.session.completed makes the Steam ID premium and stores the customer", async () => {
    const { db, calls } = fakeDb();
    const r = await post(completed(), { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC });
    expect(r.status).toBe(200);
    expect(await r.json()).toMatchObject({ matched: true, plan: "premium" });
    expect(calls).toHaveLength(1);
    expect(calls[0].sql).toMatch(/INSERT INTO users[\s\S]*ON CONFLICT\(steam_id\) DO UPDATE SET plan = \?3/);
    expect(calls[0].params).toEqual([ID, "cus_123", "premium"]);
  });
  it("checkout without a valid Steam ID or unpaid changes nothing but still 200s (no retries)", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    for (const ev of [completed({ client_reference_id: null }), completed({ client_reference_id: "x' OR 1=1" }), completed({ payment_status: "unpaid" })]) {
      const { db, calls } = fakeDb();
      const r = await post(ev, { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC });
      expect(r.status).toBe(200);
      expect(calls).toHaveLength(0);
    }
  });
  it("subscription deleted (cancelled) sets the plan back to free by customer ID", async () => {
    const { db, calls } = fakeDb();
    const r = await post(sub("customer.subscription.deleted", "canceled"), { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC });
    expect(await r.json()).toMatchObject({ matched: true, plan: "free" });
    expect(calls[0].sql).toMatch(/UPDATE users SET plan = \?2 WHERE stripe_customer_id = \?1/);
    expect(calls[0].params).toEqual(["cus_123", "free"]);
  });
  it("subscription updated: active or past_due keeps premium, unpaid drops to free", async () => {
    for (const [status, plan] of [["active", "premium"], ["past_due", "premium"], ["unpaid", "free"], ["canceled", "free"]]) {
      const { db, calls } = fakeDb();
      await post(sub("customer.subscription.updated", status), { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC });
      expect(calls[0].params).toEqual(["cus_123", plan]);
    }
  });
  it("an unknown customer is logged, not an error", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { db } = fakeDb(0);
    const r = await post(sub("customer.subscription.deleted", "canceled"), { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC });
    expect(r.status).toBe(200);
    expect(await r.json()).toMatchObject({ matched: false });
    expect(warn.mock.calls).toContainEqual(["stripe-webhook: no user for customer", "customer.subscription.deleted", "evt_2"]);
    expect(JSON.stringify(warn.mock.calls)).not.toContain("cus_");
  });
  it("ignores other event types", async () => {
    const { db, calls } = fakeDb();
    const r = await post({ id: "evt_3", type: "invoice.paid", data: { object: {} } }, { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC });
    expect(await r.json()).toMatchObject({ ignored: "invoice.paid" });
    expect(calls).toHaveLength(0);
  });
});
