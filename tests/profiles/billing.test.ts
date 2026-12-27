import { describe, it, expect, vi, afterEach } from "vitest";
import { onRequestPost as checkout, onRequestGet as sessionStatus } from "../../functions/api/checkout";
import { onRequestGet as membership, onRequestPost as change } from "../../functions/api/subscription";
import { onRequestPost as webhook } from "../../functions/api/stripe-webhook";
import { FOUNDER_PRICE, OLD_FOUNDER_PRICES, STRIPE_TIMEOUT_MS, moveToPayingCustomer } from "../../functions/_lib/billing";
import { makeSession } from "../../functions/_lib/session";
import { signStripePayload } from "../../functions/_lib/stripe";

// Stripe is mocked: every fetch is recorded and answered by the test. No network, no real keys.
const SECRET = "s".repeat(32);
const KEY = "rk_test_not_a_real_key";
const ID = "7656119" + "8000000001";
const END = 1_798_931_216;

type Row = { plan: string; stripe_customer_id: string | null } | null;

function fakeDb(row: Row, founders = 2) {
  const writes: unknown[][] = [];
  const db = {
    prepare: (sql: string) => ({
      bind: (...params: unknown[]) => ({
        first: async () => (/COUNT\(\*\)/.test(sql) ? { n: founders } : row),
        run: async () => { writes.push(params); return { meta: { changes: 1 } }; },
      }),
    }),
  };
  return { db: db as unknown as D1Database, writes };
}

type Call = { method: string; url: URL; body: URLSearchParams; headers: Record<string, string> };

function fakeStripe(answer: (c: Call) => [number, unknown]) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const c = { method: init.method!, url: new URL(url), body: new URLSearchParams(String(init.body ?? "")), headers: init.headers as Record<string, string> };
    calls.push(c);
    const [status, body] = answer(c);
    return new Response(JSON.stringify(body), { status });
  });
  return calls;
}

const env = (row: Row, extra: Record<string, unknown> = {}, founders = 2) =>
  ({ DB: fakeDb(row, founders).db, SESSION_SECRET: SECRET, STEAM_WEB_API_KEY: "k", STRIPE_SECRET_KEY: KEY, ...extra });

async function req(path: string, { method = "GET", signedIn = true, body, origin }: { method?: string; signedIn?: boolean; body?: unknown; origin?: string } = {}) {
  const headers: Record<string, string> = {};
  if (signedIn) headers.cookie = `wpa_session=${await makeSession(SECRET, ID)}`;
  if (origin) headers.origin = origin;
  return new Request(`https://x.test${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
}

const run = (handler: unknown, request: Request, e: unknown) =>
  (handler as (ctx: unknown) => Promise<Response>)({ request, env: e });

const free: Row = { plan: "free", stripe_customer_id: null };
const founder: Row = { plan: "premium", stripe_customer_id: "cus_1" };

const sub = (extra: Record<string, unknown> = {}, price = FOUNDER_PRICE) => ({
  id: "sub_1", status: "active", cancel_at: null, cancel_at_period_end: false,
  items: { data: [{ price: { id: price }, current_period_end: END }] }, ...extra,
});

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe("POST /api/checkout", () => {
  const post = async (e: unknown, opts: Parameters<typeof req>[1] = {}) => run(checkout, await req("/api/checkout", { method: "POST", ...opts }), e);

  it("creates an embedded-form Managed Payments subscription session for the signed-in Steam ID", async () => {
    const calls = fakeStripe(c => [200, c.method === "GET" ? { data: [] } : { client_secret: "cs_secret_abc" }]);
    const r = await post(env(free), { origin: "https://x.test", body: { client_reference_id: "7656119" + "8999999999" } });
    expect(r.status).toBe(200);
    expect(await r.json()).toEqual({ client_secret: "cs_secret_abc" });
    expect(calls.map(c => c.method)).toEqual(["GET", "POST", "GET"]);
    calls.shift();
    expect(calls[0].url.pathname).toBe("/v1/checkout/sessions");
    expect(calls[0].headers.authorization).toBe(`Bearer ${KEY}`);
    expect(calls[0].headers["stripe-version"]).toMatch(/endive$/);
    const b = Object.fromEntries(calls[0].body);
    const expires = Number(b.expires_at) - Date.now() / 1000;
    expect(expires).toBeGreaterThan(30 * 60);
    expect(expires).toBeLessThan(32 * 60);
    delete b.expires_at;
    // Exactly these: Managed Payments refuses automatic_tax, tax_id_collection and friends.
    expect(b).toEqual({
      mode: "subscription", ui_mode: "form",
      "line_items[0][price]": FOUNDER_PRICE, "line_items[0][quantity]": "1",
      "managed_payments[enabled]": "true",
      client_reference_id: ID,
      "metadata[project]": "dotawpa", "metadata[tier]": "founder", "metadata[steam_id]": ID,
      "subscription_data[metadata][project]": "dotawpa", "subscription_data[metadata][steam_id]": ID,
      return_url: "https://x.test/me/?founder=1&session_id={CHECKOUT_SESSION_ID}",
      integration_identifier: "dotawpa_founders",
    });
  });
  it("reuses a stored customer, and drops it if Stripe no longer has it", async () => {
    const calls = fakeStripe(c => {
      if (c.method === "GET") return [200, { data: [] }];
      return c.body.has("customer") ? [400, { error: { type: "invalid_request_error", code: "resource_missing", param: "customer" } }] : [200, { client_secret: "ok" }];
    });
    const r = await post(env({ plan: "free", stripe_customer_id: "cus_1" }));
    expect(r.status).toBe(200);
    expect(calls.filter(c => c.url.pathname === "/v1/checkout/sessions" && c.method === "POST").map(c => c.body.get("customer"))).toEqual(["cus_1", null]);
  });
  it("test mode can swap the price", async () => {
    const calls = fakeStripe(c => [200, c.method === "GET" ? { data: [] } : { client_secret: "x" }]);
    await post(env(free, { STRIPE_FOUNDER_PRICE_ID: "price_test" }));
    expect(calls.find(c => c.method === "POST")!.body.get("line_items[0][price]")).toBe("price_test");
  });
  it("refuses without touching Stripe: no key 503, signed out 401, other origin 403, founder or full 409", async () => {
    const calls = fakeStripe(c => [200, c.method === "GET" ? { data: [] } : { client_secret: "x" }]);
    expect((await post(env(free, { STRIPE_SECRET_KEY: undefined }))).status).toBe(503);
    expect((await post(env(free), { signedIn: false })).status).toBe(401);
    expect((await post(env(null))).status).toBe(401);
    expect((await post(env(free), { origin: "https://evil.test" })).status).toBe(403);
    const already = await post(env(founder));
    expect([already.status, await already.json()]).toEqual([409, { error: "already" }]);
    const full = await post(env(free, {}, 50));
    expect([full.status, await full.json()]).toEqual([409, { error: "full" }]);
    expect(calls).toHaveLength(0);
    expect((await post(env(free, {}, 49))).status).toBe(200);
  });
  it("doesn't sell a second subscription while the webhook is still on its way", async () => {
    const calls = fakeStripe(() => [200, { data: [sub()] }]);
    const r = await post(env({ plan: "free", stripe_customer_id: "cus_1" }));
    expect(r.status).toBe(409);
    expect(calls).toHaveLength(1);
  });
  it("a Stripe error is a 502, and neither the key nor Stripe's message reaches the log or the page", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    fakeStripe(() => [401, { error: { type: "invalid_request_error", message: `Invalid API Key: ${KEY}` } }]);
    const r = await post(env(free));
    expect(r.status).toBe(502);
    expect(await r.text()).not.toContain(KEY);
    expect(JSON.stringify(log.mock.calls)).not.toContain(KEY);
    expect(JSON.stringify(log.mock.calls)).toContain("401");
  });
});

describe("GET /api/checkout", () => {
  it("tells you the status of your own session only", async () => {
    fakeStripe(() => [200, { status: "open", client_reference_id: ID }]);
    const mine = await run(sessionStatus, await req("/api/checkout?session_id=cs_test_1"), env(free));
    expect(await mine.json()).toEqual({ status: "open" });
    vi.unstubAllGlobals();
    const calls = fakeStripe(() => [200, { status: "complete", client_reference_id: "7656119" + "8999999999" }]);
    expect((await run(sessionStatus, await req("/api/checkout?session_id=cs_test_2"), env(free))).status).toBe(404);
    expect((await run(sessionStatus, await req("/api/checkout?session_id=../customers"), env(free))).status).toBe(400);
    expect(calls).toHaveLength(1);
  });
});

describe("/api/subscription", () => {
  const get = async (e: unknown) => run(membership, await req("/api/subscription"), e);
  const act = async (action: unknown, e: unknown, opts: Parameters<typeof req>[1] = {}) =>
    run(change, await req("/api/subscription", { method: "POST", body: { action }, ...opts }), e);
  /** One subscription that takes the updates the way Stripe would. */
  function stripeWith(start: ReturnType<typeof sub>) {
    let s: Record<string, unknown> = start;
    return fakeStripe(c => {
      if (c.method === "GET") return [200, { data: [s, sub({ id: "sub_other" }, "price_something_else")] }];
      if (c.body.get("cancel_at_period_end") === "true") s = { ...s, cancel_at_period_end: true, cancel_at: END };
      if (c.body.get("cancel_at_period_end") === "false" || c.body.get("cancel_at") === "") s = { ...s, cancel_at_period_end: false, cancel_at: null };
      return [200, s];
    });
  }

  it("shows the next payment date for a running membership, looked up by the stored customer", async () => {
    const calls = stripeWith(sub());
    const r = await get(env(founder));
    expect(await r.json()).toEqual({ member: true, cancelling: false, until: null, renews: END });
    expect(calls[0].url.searchParams.get("customer")).toBe("cus_1");
  });
  it("is not a member without a customer, with only other products, or with a customer Stripe lost", async () => {
    const calls = fakeStripe(() => [200, { data: [sub({}, "price_something_else"), sub({ status: "incomplete" })] }]);
    expect(await (await get(env({ plan: "premium", stripe_customer_id: null }))).json()).toEqual({ member: false });
    expect(calls).toHaveLength(0);
    expect(await (await get(env(founder))).json()).toEqual({ member: false });
    vi.unstubAllGlobals();
    fakeStripe(() => [400, { error: { code: "resource_missing" } }]);
    expect(await (await get(env(founder))).json()).toEqual({ member: false });
  });
  it.each([FOUNDER_PRICE, ...OLD_FOUNDER_PRICES])("%s is a founder membership: shown, and never sold twice", async price => {
    fakeStripe(() => [200, { data: [sub({}, price)] }]);
    expect(await (await get(env(founder))).json()).toMatchObject({ member: true, renews: END });
    const again = await run(checkout, await req("/api/checkout", { method: "POST" }), env({ plan: "free", stripe_customer_id: "cus_1" }));
    expect(again.status).toBe(409);
  });
  it("cancel ends at the period end, only for the founder price", async () => {
    const calls = stripeWith(sub());
    const r = await act("cancel", env(founder));
    expect(await r.json()).toEqual({ member: true, cancelling: true, until: END, renews: null });
    const posts = calls.filter(c => c.method === "POST");
    expect(posts.map(c => [c.url.pathname, Object.fromEntries(c.body)])).toEqual([["/v1/subscriptions/sub_1", { cancel_at_period_end: "true" }]]);
  });
  it("resume undoes our cancel", async () => {
    const calls = stripeWith(sub({ cancel_at_period_end: true, cancel_at: END }));
    const r = await act("resume", env(founder));
    expect(await r.json()).toMatchObject({ cancelling: false, renews: END });
    expect(Object.fromEntries(calls.at(-1)!.body)).toEqual({ cancel_at_period_end: "false" });
  });
  it("sees and undoes a cancel made in the Stripe portal (cancel_at only)", async () => {
    const calls = stripeWith(sub({ cancel_at: END }));
    expect(await (await get(env(founder))).json()).toEqual({ member: true, cancelling: true, until: END, renews: null });
    const r = await act("resume", env(founder));
    expect(await r.json()).toMatchObject({ cancelling: false });
    expect(Object.fromEntries(calls.at(-1)!.body)).toEqual({ cancel_at: "", proration_behavior: "none" });
  });
  it("says so if Stripe still has it cancelling after a resume", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    fakeStripe(c => (c.method === "GET" ? [200, { data: [sub({ cancel_at: END })] }] : [200, sub({ cancel_at: END })]));
    expect((await act("resume", env(founder))).status).toBe(502);
  });
  it("refuses signed out, other origins, unknown actions and non-members without changing anything", async () => {
    const calls = fakeStripe(() => [200, { data: [] }]);
    expect((await act("cancel", env(founder), { signedIn: false })).status).toBe(401);
    expect((await act("cancel", env(founder), { origin: "https://evil.test" })).status).toBe(403);
    expect((await act("delete", env(founder))).status).toBe(400);
    expect((await act("cancel", env(founder, { STRIPE_SECRET_KEY: undefined }))).status).toBe(503);
    expect(calls).toHaveLength(0);
    expect((await act("cancel", env(founder))).status).toBe(404);
    expect(calls.every(c => c.method === "GET")).toBe(true);
  });
});

describe("the webhook with the embedded form's events", () => {
  const WHSEC = "whsec_test_" + "a".repeat(24);
  async function send(type: string, object: unknown, extra: Record<string, unknown> = {}) {
    const { db, writes } = fakeDb(null);
    const body = JSON.stringify({ id: "evt", type, data: { object } });
    const r = await run(webhook, new Request("https://x.test/api/stripe-webhook", {
      method: "POST", body, headers: { "stripe-signature": await signStripePayload(body, WHSEC) },
    }), { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC, ...extra });
    return { status: r.status, out: await r.json(), writes };
  }

  it("a paid form session unlocks premium for the Steam ID", async () => {
    const { out, writes } = await send("checkout.session.completed",
      { ui_mode: "form", mode: "subscription", client_reference_id: ID, customer: "cus_9", payment_status: "paid", metadata: { steam_id: ID } });
    expect(out).toMatchObject({ matched: true, plan: "premium" });
    expect(writes).toEqual([[ID, "cus_9", "premium"]]);
  });
  it("cancelling keeps premium until the subscription is deleted", async () => {
    const pending = await send("customer.subscription.updated", sub({ customer: "cus_1", cancel_at_period_end: true, cancel_at: END }));
    expect(pending.writes).toEqual([["cus_1", "premium"]]);
    const ended = await send("customer.subscription.deleted", sub({ customer: "cus_1", status: "canceled" }));
    expect(ended.writes).toEqual([["cus_1", "free"]]);
  });
  it("with a Stripe key, what is running at Stripe decides, not the event", async () => {
    const key = { STRIPE_SECRET_KEY: KEY };
    const ended = sub({ customer: "cus_1", status: "canceled" });
    // One of two memberships ended: the other is still paid for.
    const calls = fakeStripe(() => [200, { data: [sub({ id: "sub_2" })] }]);
    expect((await send("customer.subscription.deleted", ended, key)).writes).toEqual([["cus_1", "premium"]]);
    expect(calls[0].url.pathname).toBe("/v1/subscriptions");
    expect(calls[0].url.searchParams.get("customer")).toBe("cus_1");
    // An old "updated: active" delivered after the cancel must not bring premium back.
    fakeStripe(() => [200, { data: [] }]);
    expect((await send("customer.subscription.updated", sub({ customer: "cus_1" }), key)).writes).toEqual([["cus_1", "free"]]);
    // Another product still running is not a membership.
    fakeStripe(() => [200, { data: [sub({}, "price_other")] }]);
    expect((await send("customer.subscription.deleted", ended, key)).writes).toEqual([["cus_1", "free"]]);
  });
  it("changes nothing and asks Stripe to retry when Stripe can't be asked", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const key = { STRIPE_SECRET_KEY: KEY };
    for (const status of [401, 500]) {
      fakeStripe(() => [status, {}]);
      for (const type of ["customer.subscription.updated", "customer.subscription.deleted"]) {
        expect(await send(type, sub({ customer: "cus_1" }), key)).toMatchObject({ status: 500, writes: [] });
      }
    }
  });
});

describe("paying only once", () => {
  const WHSEC = "whsec_test_" + "a".repeat(24);
  const buy = async (e: unknown) => run(checkout, await req("/api/checkout", { method: "POST" }), e);
  const session = (id: string, status: string, extra: Record<string, unknown> = {}) =>
    ({ id, status, client_reference_id: ID, customer: null, created: 1, metadata: { project: "dotawpa" }, ...extra });
  /** Stripe with these checkout sessions, and these running subscriptions per customer. */
  const stripe = (sessions: unknown[], subs: Record<string, unknown[]> = {}) => fakeStripe(c => {
    if (c.url.pathname === "/v1/subscriptions") return [200, { data: subs[c.url.searchParams.get("customer")!] ?? [] }];
    if (c.method === "GET") return [200, { data: sessions }];
    return [200, { client_secret: "cs_secret" }];
  });
  async function hook(row: Row, type = "checkout.session.completed", extra: Record<string, unknown> = {}) {
    const { db, writes } = fakeDb(row);
    const object = { client_reference_id: ID, customer: "cus_new", payment_status: "paid", ...extra };
    const body = JSON.stringify({ id: "evt", type, data: { object } });
    const r = await run(webhook, new Request("https://x.test/api/stripe-webhook", {
      method: "POST", body, headers: { "stripe-signature": await signStripePayload(body, WHSEC) },
    }), { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC, STRIPE_SECRET_KEY: KEY });
    return { status: r.status, writes };
  }

  it("closes the buyer's other open payment forms before making a new one, and nobody else's", async () => {
    const calls = stripe([session("cs_mine", "open"), session("cs_theirs", "open", { client_reference_id: "7656119" + "8999999999" })]);
    expect((await buy(env(free))).status).toBe(200);
    expect(calls.filter(c => c.method === "POST").map(c => c.url.pathname))
      .toEqual(["/v1/checkout/sessions/cs_mine/expire", "/v1/checkout/sessions"]);
  });
  /** Open forms at Stripe. The IDs in `stuck` refuse to close and then read as `then`. `blind` fails the first list. */
  function forms(list: ReturnType<typeof session>[], stuck: string[] = [], then = "expired", blind = false) {
    vi.spyOn(console, "error").mockImplementation(() => {});
    let lists = 0;
    const closed: string[] = [];
    const calls = fakeStripe(c => {
      const [, id, expire] = c.url.pathname.match(/sessions\/([^/]+)(\/expire)?$/) ?? [];
      if (expire) {
        if (stuck.includes(id)) return [400, {}];
        closed.push(id);
        return [200, {}];
      }
      if (id) return [200, session(id, then)];
      if (c.method === "POST") return [200, { client_secret: "cs_secret" }];
      return blind && ++lists === 1 ? [500, {}] : [200, { data: list }];
    });
    return { calls, closed };
  }
  const made = (calls: Call[]) => calls.some(c => c.method === "POST" && c.url.pathname === "/v1/checkout/sessions");

  it("one old form that won't close doesn't leave the next one open", async () => {
    const { closed } = forms([session("cs_new", "open", { created: 3 }), session("cs_a", "open", { created: 2 }), session("cs_b", "open")], ["cs_a"], "expired", true);
    expect((await buy(env(free))).status).toBe(200);
    expect(closed).toEqual(["cs_b"]);
  });
  it("an old form paid just as we close it: no new form, and the other one is closed", async () => {
    const { calls, closed } = forms([session("cs_paid", "open"), session("cs_other", "open")], ["cs_paid"], "complete");
    const r = await buy(env(free));
    expect([r.status, await r.json()]).toEqual([409, { error: "already" }]);
    expect([made(calls), closed]).toEqual([false, ["cs_other"]]);
  });
  it("an old form paid after the new one was made: the new one is closed and not handed out", async () => {
    const { closed } = forms([session("cs_new", "open", { created: 2 }), session("cs_paid", "open")], ["cs_paid"], "complete", true);
    const r = await buy(env(free));
    expect([r.status, await r.json()]).toEqual([409, { error: "already" }]);
    expect(closed).toEqual(["cs_new"]);
  });
  it("never closes a form this site didn't make", async () => {
    const { closed } = forms([session("cs_new", "open", { created: 3 }), session("cs_shop", "open", { metadata: { project: "other" } }),
      session("cs_bare", "open", { metadata: null })]);
    expect((await buy(env(free))).status).toBe(200);
    expect(closed).toEqual(["cs_new"]);   // by the check before the new form; the second look keeps it
  });
  it.each([
    ["created, not list order", [session("cs_a", "open"), session("cs_b", "open", { created: 2 })]],
    ["the ID on a tie", [session("cs_a", "open"), session("cs_b", "open")]],
    ["the ID on a tie, listed the other way", [session("cs_b", "open"), session("cs_a", "open")]],
  ])("the form kept is picked by %s", async (_name, list) => {
    const { closed } = forms(list, [], "expired", true);
    expect((await buy(env(free))).status).toBe(200);
    expect(closed).toEqual(["cs_a"]);
  });
  it("a first-time buyer who paid can't pay again before the webhook lands", async () => {
    const calls = stripe([session("cs_paid", "complete", { customer: "cus_new" })], { cus_new: [sub()] });
    expect((await buy(env(free))).status).toBe(409);
    expect(calls.every(c => c.method === "GET")).toBe(true);
  });
  it("can buy again once that paid subscription has ended", async () => {
    stripe([session("cs_paid", "complete", { customer: "cus_old" })]);
    expect((await buy(env(free))).status).toBe(200);
  });
  it.each([500, 403])("still sells if listing sessions fails with %s", async status => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    fakeStripe(c => (c.method === "GET" ? [status, {}] : [200, { client_secret: "cs_secret" }]));
    const r = await buy(env(free));
    expect([r.status, await r.json()]).toEqual([200, { client_secret: "cs_secret" }]);
  });
  it("still sells if listing sessions takes too long", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const real = AbortSignal.timeout.bind(AbortSignal);
    const limit = vi.spyOn(AbortSignal, "timeout").mockImplementation(() => real(5));
    vi.stubGlobal("fetch", (_url: string, init: RequestInit) => init.method === "GET"
      ? new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(init.signal!.reason)))
      : Promise.resolve(new Response(JSON.stringify({ client_secret: "cs_secret" }))));
    const r = await buy(env(free));
    expect([r.status, await r.json()]).toEqual([200, { client_secret: "cs_secret" }]);
    expect(limit).toHaveBeenCalledWith(3000);
  });
  it("still sells if closing another form fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    fakeStripe(c => {
      if (c.method === "GET") return [200, { data: [session("cs_mine", "open")] }];
      return c.url.pathname.endsWith("/expire") ? [500, {}] : [200, { client_secret: "cs_secret" }];
    });
    const r = await buy(env(free));
    expect([r.status, await r.json()]).toEqual([200, { client_secret: "cs_secret" }]);
  });
  it("paid while Stripe still says incomplete: the later subscription update gives Premium", async () => {
    stripe([], { cus_new: [sub({ status: "incomplete" })] });
    expect((await hook(free)).writes).toEqual([[ID, "cus_new", "free"]]);
    stripe([], { cus_new: [sub()] });
    const later = await hook({ plan: "free", stripe_customer_id: "cus_new" }, "customer.subscription.updated", { status: "active" });
    expect(later.writes).toEqual([["cus_new", "premium"]]);
  });
  it("a second subscription that gets through is logged with the event and no customer or Steam ID", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    const calls = stripe([], { cus_new: [sub()], cus_old: [sub({ id: "sub_old" })] });
    expect((await hook({ plan: "premium", stripe_customer_id: "cus_old" })).writes).toEqual([[ID, "cus_old", "premium"]]);
    const said = JSON.stringify(log.mock.calls);
    expect(said).toContain("two running subscriptions");
    expect(said).toContain("checkout.session.completed evt\"");
    expect(said).not.toContain("cus_");
    expect(said).not.toContain(ID);
    expect(calls.every(c => c.method === "GET")).toBe(true);
  });
  it("a late or resent checkout event after the subscription ended doesn't give premium back", async () => {
    stripe([]);
    expect((await hook(free)).writes).toEqual([[ID, "cus_new", "free"]]);
  });
  it("an old checkout event doesn't replace the customer who is paying now", async () => {
    stripe([], { cus_now: [sub()] });
    expect((await hook({ plan: "premium", stripe_customer_id: "cus_now" })).writes).toEqual([[ID, "cus_now", "premium"]]);
  });
  it("checkout event: changes nothing and asks for a retry when Stripe can't be asked", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    fakeStripe(() => [500, {}]);
    expect(await hook(free)).toEqual({ status: 500, writes: [] });
  });
  it("a delayed payment that succeeds later unlocks premium", async () => {
    stripe([], { cus_new: [sub()] });
    expect((await hook(free, "checkout.session.async_payment_succeeded")).writes).toEqual([[ID, "cus_new", "premium"]]);
  });
});

describe("same-moment clicks and a lost webhook", () => {
  const WHSEC = "whsec_test_" + "a".repeat(24);
  const buy = async (e: unknown) => run(checkout, await req("/api/checkout", { method: "POST" }), e);
  const back = async (e: unknown) => run(sessionStatus, await req("/api/checkout?session_id=cs_1"), e);

  /** A users table that keeps what is written. */
  function store(start: Row = free) {
    const row = { ...start! };
    const db = { prepare: (sql: string) => ({ bind: (...p: unknown[]) => ({
      first: async () => (/COUNT/.test(sql) ? { n: 2 } : { ...row }),
      run: async () => { row.stripe_customer_id = p[1] as string; row.plan = p[2] as string; return { meta: { changes: 1 } }; },
    }) }) };
    return { row, e: env(free, { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC }) };
  }

  /** Stripe's session create with idempotency keys: same key = same answer, same key with other parameters = 400. */
  function idempotent() {
    const made: { id: string; status: string; client_reference_id: string; customer: null; created: number; metadata: { project: string } }[] = [];
    const keys = new Map<string, { body: string; secret: string }>();
    fakeStripe(c => {
      if (c.url.pathname.endsWith("/expire")) { made.find(s => c.url.pathname.includes(`/${s.id}/`))!.status = "expired"; return [200, {}]; }
      if (c.method === "GET") return [200, { data: made.map(s => ({ ...s })).reverse() }];   // Stripe lists newest first
      const key = c.headers["idempotency-key"], body = String(c.body), old = key ? keys.get(key) : undefined;
      if (old) return old.body === body ? [200, { client_secret: old.secret }] : [400, { error: { type: "idempotency_error" } }];
      const id = `cs_${made.length + 1}`;
      made.push({ id, status: "open", client_reference_id: ID, customer: null, created: made.length, metadata: { project: "dotawpa" } });
      if (key) keys.set(key, { body, secret: id });
      return [200, { client_secret: id }];
    });
    return { made, keys };
  }

  /** Holds back the Stripe calls that `hold` picks until release(). The fake answers at once, so a held list is already stale. */
  function delay(hold: (method: string) => boolean) {
    const inner = globalThis.fetch;
    let release = () => {};
    const gate = new Promise<void>(res => { release = res; });
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      const held = hold(init.method!), answer = await inner(url, init);
      if (held) await gate;
      return answer;
    });
    return () => release();
  }

  it("two same-moment POSTs get one session", async () => {
    vi.spyOn(Date, "now").mockReturnValue(1_800_000_000_000);
    const { made } = idempotent();
    // Both look for earlier sessions before either makes one.
    let lists = 0;
    const release = delay(method => {
      if (method !== "GET") return false;
      if (++lists === 2) release();
      return lists <= 2;
    });
    const [a, b] = await Promise.all([buy(env(free)), buy(env(free))]);
    expect([await a.json(), await b.json()]).toEqual([{ client_secret: "cs_1" }, { client_secret: "cs_1" }]);
    expect(made).toHaveLength(1);
  });
  it("two POSTs either side of a minute edge leave only one form open", async () => {
    const now = vi.spyOn(Date, "now").mockReturnValue(1_800_000_000_000);
    const { made } = idempotent();
    let lists = 0;
    const release = delay(method => method === "GET" && ++lists === 1);
    const slow = buy(env(free));
    await vi.waitFor(() => expect(lists).toBe(1));
    await buy(env(free));
    now.mockReturnValue(1_800_000_060_000);
    release();
    await slow;
    expect(made.map(s => s.status)).toEqual(["expired", "open"]);
  });
  it("a retry after the form expired or was closed gets a new one, even in the same minute", async () => {
    vi.spyOn(Date, "now").mockReturnValue(1_800_000_000_000);
    const { made } = idempotent();
    await buy(env(free));
    made[0].status = "expired";
    expect(await (await buy(env(free))).json()).toEqual({ client_secret: "cs_2" });
    // cs_2 is still open: it is closed, and the next try doesn't get it back.
    expect(await (await buy(env(free))).json()).toEqual({ client_secret: "cs_3" });
    expect(made.map(s => s.status)).toEqual(["expired", "expired", "open"]);
  });
  it("the key changes when the parameters do", async () => {
    vi.spyOn(Date, "now").mockReturnValue(1_800_000_000_000);
    const { keys } = idempotent();
    await Promise.all([buy(env(free)), buy(env(free, { STRIPE_FOUNDER_PRICE_ID: "price_test" }))]);
    expect(keys.size).toBe(2);
  });
  it("waits for a twin that Stripe is still making", async () => {
    let posts = 0;
    fakeStripe(c => {
      if (c.method === "GET") return [200, { data: [] }];
      return ++posts === 1 ? [409, { error: { type: "idempotency_error" } }] : [200, { client_secret: "cs_1" }];
    });
    expect(await (await buy(env(free))).json()).toEqual({ client_secret: "cs_1" });
    expect(posts).toBe(2);
  });

  const paid = { status: "complete", payment_status: "paid", client_reference_id: ID, customer: "cus_new", subscription: "sub_1" };
  const stripe = (session: object, subs: unknown[] = [sub()]) =>
    fakeStripe(c => [200, c.url.pathname === "/v1/subscriptions" ? { data: subs } : session]);
  const hook = async (e: unknown, object: object) => {
    const body = JSON.stringify({ id: "evt", type: "checkout.session.completed", data: { object } });
    return run(webhook, new Request("https://x.test/api/stripe-webhook",
      { method: "POST", body, headers: { "stripe-signature": await signStripePayload(body, WHSEC) } }), e);
  };

  it("webhook lost: coming back from Stripe turns Premium on", async () => {
    const { row, e } = store();
    stripe(paid);
    expect(await (await back(e)).json()).toEqual({ status: "complete" });
    expect(row).toEqual({ plan: "premium", stripe_customer_id: "cus_new" });
  });
  it("webhook and GET together end the same as either alone", async () => {
    const { row, e } = store();
    stripe(paid);
    await Promise.all([hook(e, paid), back(e)]);
    await hook(e, paid);
    expect(row).toEqual({ plan: "premium", stripe_customer_id: "cus_new" });
  });
  it.each([
    ["someone else's session", { ...paid, client_reference_id: "7656119" + "8999999999" }, [sub()]],
    ["unpaid", { ...paid, payment_status: "unpaid" }, [sub()]],
    ["still open", { ...paid, status: "open" }, [sub()]],
    ["a cancelled member's old session", paid, []],
    ["an old session, with a newer subscription on the customer", paid, [sub({ id: "sub_2" })]],
    ["another price", paid, [sub({}, "price_other")]],
  ])("GET never grants: %s", async (_name, session, subs) => {
    const { row, e } = store();
    stripe(session, subs);
    await back(e);
    expect(row).toEqual(free);
  });
  it("a checkout for another price or a one-off payment changes nothing", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const { row, e } = store({ plan: "free", stripe_customer_id: "cus_past" });
    stripe(paid, [sub({}, "price_other")]);
    expect(await (await hook(e, paid)).json()).toMatchObject({ matched: false });
    await hook(e, { ...paid, mode: "payment" });
    expect(row).toEqual({ plan: "free", stripe_customer_id: "cus_past" });
  });
});

describe("a hung Stripe", () => {
  // Every limit is cut to 20 ms; `limits` keeps what the code asked for. A hung call only ends when its signal fires.
  function hung(hangs: (c: Call) => boolean, answer: (c: Call) => unknown = () => ({ data: [] })) {
    const limits: number[] = [], calls: Call[] = [];
    const real = AbortSignal.timeout.bind(AbortSignal);
    vi.spyOn(AbortSignal, "timeout").mockImplementation(ms => { limits.push(ms); return real(20); });
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      const c = { method: init.method!, url: new URL(url), body: new URLSearchParams(String(init.body ?? "")), headers: init.headers as Record<string, string> };
      calls.push(c);
      if (!hangs(c)) return new Response(JSON.stringify(answer(c)));
      return new Promise<Response>((_, reject) => init.signal?.addEventListener("abort", () => reject(init.signal!.reason)));
    });
    return { limits, calls };
  }
  const buy = async (row: Row) => run(checkout, await req("/api/checkout", { method: "POST" }), env(row));
  const created = (calls: Call[]) => calls.filter(c => c.method === "POST" && c.url.pathname === "/v1/checkout/sessions");
  const customer: Row = { plan: "free", stripe_customer_id: "cus_1" };

  it("checkout: a hung founder check is a 502 and opens no payment form", async () => {
    const { calls, limits } = hung(c => c.url.pathname === "/v1/subscriptions");
    const r = await buy(customer);
    expect([r.status, await r.json()]).toEqual([502, { error: "payment form unavailable" }]);
    expect(limits).toEqual([STRIPE_TIMEOUT_MS]);
    expect(created(calls)).toHaveLength(0);
  });
  it("checkout: a hung create is a 502", async () => {
    const { limits } = hung(c => c.method === "POST");
    expect((await buy(free)).status).toBe(502);
    expect(limits.at(-1)).toBe(STRIPE_TIMEOUT_MS);
  });
  it("checkout: the checks on earlier sessions share one time limit", async () => {
    let now = 1_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => now);
    const done = (customer: string) => ({ id: "cs_" + customer, status: "complete", client_reference_id: ID, customer });
    const { calls, limits } = hung(() => false, c => {
      if (c.url.pathname === "/v1/checkout/sessions") return { data: [done("cus_a"), done("cus_b")], client_secret: "x" };
      now += 6000;
      return { data: [] };
    });
    await buy(free);
    expect(limits.slice(1, 3)).toEqual([STRIPE_TIMEOUT_MS, STRIPE_TIMEOUT_MS - 6000]);
    expect(created(calls)).toHaveLength(1);
  });
  it.each(["cancel", "resume"])("%s: a hung change is a 502, and every call shares one time limit", async action => {
    let now = 1_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => now);
    const s = sub(action === "resume" ? { cancel_at_period_end: true, cancel_at: END } : {});
    const { limits } = hung(c => c.method === "POST", () => { now += 6000; return { data: [s] }; });
    const r = await run(change, await req("/api/subscription", { method: "POST", body: { action } }), env(founder));
    expect([r.status, await r.json()]).toEqual([502, { error: "unavailable" }]);
    expect(limits).toEqual([STRIPE_TIMEOUT_MS, STRIPE_TIMEOUT_MS - 6000]);
  });
  it("checkout: session status is a 502", async () => {
    hung(() => true);
    expect((await run(sessionStatus, await req("/api/checkout?session_id=cs_1"), env(free))).status).toBe(502);
  });
  it("subscription: lookup and cancel are a 502 and change nothing", async () => {
    const { calls } = hung(() => true);
    const { db, writes } = fakeDb(founder);
    const e = env(founder, { DB: db });
    expect((await run(membership, await req("/api/subscription"), e)).status).toBe(502);
    expect((await run(change, await req("/api/subscription", { method: "POST", body: { action: "cancel" } }), e)).status).toBe(502);
    expect(calls.map(c => c.method)).toEqual(["GET", "GET"]);
    expect(writes).toEqual([]);
  });
  it("webhook: a hung lookup is a 500 (Stripe retries) and leaves the plan alone", async () => {
    hung(() => true);
    for (const [type, object] of [
      ["customer.subscription.deleted", { customer: "cus_1" }],
      ["checkout.session.completed", { customer: "cus_1", client_reference_id: ID, payment_status: "paid" }],
    ] as const) {
      const { db, writes } = fakeDb(founder);
      const body = JSON.stringify({ type, data: { object } });
      const request = new Request("https://x.test/api/stripe-webhook",
        { method: "POST", body, headers: { "stripe-signature": await signStripePayload(body, "whsec_test") } });
      const r = await run(webhook, request, env(founder, { DB: db, STRIPE_WEBHOOK_SECRET: "whsec_test" }));
      expect(r.status).toBe(500);
      expect(writes).toEqual([]);
    }
  });
});

describe("one Steam ID, two Stripe customers", () => {
  const WHSEC = "whsec_test_" + "a".repeat(24);
  /** One users row that keeps what is written, and Stripe with these running subscriptions and paid sessions. */
  function world(start: Row = free) {
    const row = { ...start! };
    const subs: Record<string, ReturnType<typeof sub>[]> = {};
    const paid: string[] = [];
    const down = { now: false };
    const db = { prepare: (sql: string) => ({ bind: (...p: unknown[]) => ({
      first: async () => (/WHERE stripe_customer_id/.test(sql) ? (p[0] === row.stripe_customer_id ? { steam_id: ID } : null) : { ...row }),
      run: async () => {
        if (/^INSERT/.test(sql)) { row.stripe_customer_id = p[1] as string; row.plan = p[2] as string; }
        else if (/SET stripe_customer_id/.test(sql)) row.stripe_customer_id = p[1] as string;
        else if (p[0] === row.stripe_customer_id) row.plan = p[1] as string;
        else return { meta: { changes: 0 } };
        return { meta: { changes: 1 } };
      },
    }) }) };
    fakeStripe(c => {
      if (down.now) return [500, {}];
      if (c.url.pathname === "/v1/checkout/sessions") return [200, { data: paid.map(customer => ({ status: "complete", client_reference_id: ID, customer })) }];
      if (c.method === "POST") return [200, sub({ cancel_at_period_end: true, cancel_at: END })];
      return [200, { data: subs[c.url.searchParams.get("customer")!] ?? [] }];
    });
    const e = env(free, { DB: db, STRIPE_WEBHOOK_SECRET: WHSEC });
    const send = async (type: string, object: object) => {
      const body = JSON.stringify({ id: "evt", type, data: { object } });
      return (await run(webhook, new Request("https://x.test/api/stripe-webhook",
        { method: "POST", body, headers: { "stripe-signature": await signStripePayload(body, WHSEC) } }), e)).status;
    };
    const checkoutFor = (customer: string) =>
      send("checkout.session.completed", { client_reference_id: ID, customer, payment_status: "paid" });
    const buy = (customer: string) => { subs[customer] = [sub({ id: "sub_" + customer })]; paid.unshift(customer); return checkoutFor(customer); };
    const end = (customer: string) => { delete subs[customer]; return send("customer.subscription.deleted", sub({ customer, status: "canceled" })); };
    return { row, subs, down, e, send, checkoutFor, buy, end };
  }
  const on = (customer: string) => ({ plan: "premium", stripe_customer_id: customer });
  const quiet = () => vi.spyOn(console, "error").mockImplementation(() => {});

  it("a second payment that is then cancelled leaves the founder premium on the first", async () => {
    const log = quiet();
    const w = world();
    await w.buy("cus_a");
    await w.buy("cus_b");
    expect(JSON.stringify(log.mock.calls)).toContain("two running subscriptions");
    await w.end("cus_b");
    expect(w.row).toEqual(on("cus_a"));
  });
  it("someone else paying with the founder's Steam ID doesn't take over: the founder still cancels their own", async () => {
    quiet();
    const w = world();
    await w.buy("cus_a");
    await w.buy("cus_stranger");
    const r = await run(change, await req("/api/subscription", { method: "POST", body: { action: "cancel" } }), w.e);
    expect(r.status).toBe(200);
    expect(vi.mocked(console.error).mock.calls).toHaveLength(1);
    await w.end("cus_stranger");
    expect(w.row).toEqual(on("cus_a"));
  });
  it.each(["ended", "cancelling at period end"])("first %s while a second payment still runs: premium moves to the second", async how => {
    quiet();
    const w = world();
    await w.buy("cus_a");
    if (how !== "ended") w.subs.cus_a = [sub({ cancel_at_period_end: true, cancel_at: END })];
    await w.buy("cus_b");
    expect(w.row).toEqual(on("cus_a"));
    await w.end("cus_a");
    expect(w.row).toEqual(on("cus_b"));
    await w.end("cus_b");
    expect(w.row).toEqual({ plan: "free", stripe_customer_id: "cus_b" });
  });
  it("first purchase; cancel at period end keeps premium; truly ended, then bought again", async () => {
    const w = world();
    await w.buy("cus_a");
    expect(w.row).toEqual(on("cus_a"));
    w.subs.cus_a = [sub({ cancel_at_period_end: true, cancel_at: END })];
    await w.send("customer.subscription.updated", sub({ customer: "cus_a", cancel_at_period_end: true }));
    expect(w.row).toEqual(on("cus_a"));
    await w.end("cus_a");
    expect(w.row.plan).toBe("free");
    await w.buy("cus_b");
    expect(w.row).toEqual(on("cus_b"));
  });
  it("Stripe down during the check: 500 and nothing changes", async () => {
    quiet();
    const w = world();
    await w.buy("cus_a");
    w.down.now = true;
    expect(await w.checkoutFor("cus_b")).toBe(500);
    expect(await w.end("cus_a")).toBe(500);
    expect(w.row).toEqual(on("cus_a"));
  });
  it("the same events twice end the same", async () => {
    quiet();
    const w = world();
    await w.buy("cus_a");
    await w.buy("cus_b");
    await w.checkoutFor("cus_b");
    expect(w.row).toEqual(on("cus_a"));
    await w.end("cus_a");
    await w.end("cus_a");
    expect(w.row).toEqual(on("cus_b"));
  });
  it("deleted for the second customer arriving before its checkout", async () => {
    const w = world();
    await w.buy("cus_a");
    await w.end("cus_b");
    await w.checkoutFor("cus_b");
    expect(w.row).toEqual(on("cus_a"));
  });
});

describe("a second payment older than 100 sales", () => {
  it.each([
    ["is found on page 2, and the search stops there", 2, 3, "cus_b", 2, "premium moved"],
    ["isn't there and there is no further page: one call", 0, 1, null, 1, ""],
    ["isn't in 10 pages: stops and asks for a check by hand", 0, 99, null, 10, "check by hand"],
  ])("%s", async (_, hit, pages, found, asked, logged) => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    const calls = fakeStripe(c => {   // one session a page: cs_1, cs_2, ...
      if (c.url.pathname !== "/v1/checkout/sessions") return [200, { data: [sub()] }];
      const page = Number(c.url.searchParams.get("starting_after")?.slice(3) ?? 0) + 1;
      return [200, { data: [{ id: `cs_${page}`, status: "complete", client_reference_id: ID, customer: page === hit ? "cus_b" : "cus_a" }], has_more: page < pages }];
    });
    expect(await moveToPayingCustomer(env({ ...founder!, steam_id: ID } as Row) as never, "cus_a")).toBe(found);
    expect(calls.filter(c => c.url.pathname === "/v1/checkout/sessions")).toHaveLength(asked);
    expect(log.mock.calls.join()).toContain(logged);
    if (!logged) expect(log).not.toHaveBeenCalled();
  });

  it("an empty page that says there is more: stops", async () => {
    const calls = fakeStripe(() => [200, { data: [], has_more: true }]);
    expect(await moveToPayingCustomer(env({ ...founder!, steam_id: ID } as Row) as never, "cus_a")).toBe(null);
    expect(calls).toHaveLength(1);
  });
});
