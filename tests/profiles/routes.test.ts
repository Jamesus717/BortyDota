import { describe, it, expect, vi, afterEach } from "vitest";
import { onRequestGet as me } from "../../functions/api/me";
import { onRequestGet as friends } from "../../functions/api/friends";
import { onRequest as logout } from "../../functions/auth/logout";
import { onRequestGet as login } from "../../functions/auth/steam/login";
import { onRequestGet as callback } from "../../functions/auth/steam/callback";
import { signedUp } from "../../functions/_lib/users";
import { makeSession } from "../../functions/_lib/session";

const SECRET = "x".repeat(32);
const ID = "7656119" + "8000000001";

/** A fake D1 that records each query's bound params and returns `rows`. */
function fakeDb(rows: Record<string, unknown>[] = []) {
  const calls: unknown[][] = [];
  const db = {
    prepare: () => ({
      bind: (...params: unknown[]) => {
        calls.push(params);
        return { all: async () => ({ results: rows }), first: async () => rows[0] ?? null, run: async () => ({}) };
      },
    }),
  };
  return { db: db as unknown as D1Database, calls };
}

// The handlers only read request and env.
const call = (h: unknown, request: Request, env: Record<string, unknown>) =>
  (h as (ctx: unknown) => Promise<Response>)({ request, env });
const envWith = (db = fakeDb().db, secret = SECRET) => ({ DB: db, SESSION_SECRET: secret, STEAM_WEB_API_KEY: "k" });

describe("routes", () => {
  it("refuse to run with a short secret", async () => {
    const r = await call(me, new Request("https://x.test/api/me"), envWith(undefined, "short"));
    expect(r.status).toBe(500);
  });
  it("refuse to run without the D1 binding", async () => {
    const r = await call(login, new Request("https://x.test/auth/steam/login"), { SESSION_SECRET: SECRET, STEAM_WEB_API_KEY: "k" });
    expect(r.status).toBe(500);
  });
  it("login sends you to Steam, returning to this host", async () => {
    const r = await call(login, new Request("https://bortybranch.dotawpa.pages.dev/auth/steam/login"), envWith());
    const to = new URL(r.headers.get("location")!);
    expect(to.host).toBe("steamcommunity.com");
    const back = new URL(to.searchParams.get("openid.return_to")!);
    expect(back.origin + back.pathname).toBe("https://bortybranch.dotawpa.pages.dev/auth/steam/callback");
    expect(r.headers.get("set-cookie")).toContain(`wpa_state=${back.searchParams.get("state")}; Path=/auth/steam; HttpOnly`);
  });
  it("a bad callback goes back to /me/ with an error and no cookie", async () => {
    const r = await call(callback, new Request("https://x.test/auth/steam/callback?openid.mode=cancel"), envWith());
    expect(r.status).toBe(302);
    expect(r.headers.get("location")).toBe("/me/?error=steam");
    expect(r.headers.get("set-cookie")).toBeNull();
  });
  it("/api/me says signed out without a cookie", async () => {
    const r = await call(me, new Request("https://x.test/api/me"), envWith());
    expect(await r.json()).toEqual({ signedIn: false });
  });
  it("/api/me returns the user for a good cookie", async () => {
    const user = { steam_id: ID, display_name: "Borty", avatar_url: "https://a/b.jpg", plan: "free" };
    const cookie = `wpa_session=${await makeSession(SECRET, ID)}`;
    const r = await call(me, new Request("https://x.test/api/me", { headers: { cookie } }), envWith(fakeDb([user]).db));
    expect(await r.json()).toEqual({ signedIn: true, user, member: false, ended: false });
  });
  it("/api/me says only whether there is a paid membership, never the customer ID", async () => {
    const user = { steam_id: ID, display_name: "Borty", avatar_url: "https://a/b.jpg" };
    const cookie = `wpa_session=${await makeSession(SECRET, ID)}`;
    for (const [plan, stripe_customer_id, member] of [["premium", "cus_1", true], ["premium", null, false], ["free", "cus_1", false]] as const) {
      const db = fakeDb([{ ...user, plan, stripe_customer_id }]).db;
      const r = await call(me, new Request("https://x.test/api/me", { headers: { cookie } }), envWith(db));
      expect(await r.json()).toEqual({ signedIn: true, user: { ...user, plan }, member, ended: plan === "free" && !!stripe_customer_id });
    }
  });
  it("/api/friends needs a session", async () => {
    const r = await call(friends, new Request("https://x.test/api/friends"), envWith());
    expect(r.status).toBe(401);
  });
  it("logout only takes POST and clears both cookies", async () => {
    expect((await call(logout, new Request("https://x.test/auth/logout"), envWith())).status).toBe(405);
    const r = await call(logout, new Request("https://x.test/auth/logout", { method: "POST" }), envWith());
    expect(r.status).toBe(302);
    const set: string[] = (r.headers as unknown as { getSetCookie(): string[] }).getSetCookie();
    expect(set.some((c) => c.startsWith("wpa_session=;") && c.includes("Max-Age=0"))).toBe(true);
    expect(set.some((c) => c.startsWith("wpa_hint=;") && c.includes("Max-Age=0"))).toBe(true);
  });
});

describe("Steam sign-in is tied to the browser that started it", () => {
  afterEach(() => vi.unstubAllGlobals());
  /** Log in, then come back from Steam with this Cookie header. */
  async function roundTrip(cookieFor: (state: string) => string, loginCookie = "") {
    const start = await call(login, new Request("https://x.test/auth/steam/login", { headers: { cookie: loginCookie } }), envWith());
    const returnTo = new URL(start.headers.get("location")!).searchParams.get("openid.return_to")!;
    const state = new URL(returnTo).searchParams.get("state")!;
    const asked: URLSearchParams[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (init?.method !== "POST") return Response.json({ response: { players: [] } });
      asked.push(new URLSearchParams(String(init.body)));
      return new Response("is_valid:true\n");
    });
    const id = `https://steamcommunity.com/openid/id/${ID}`;
    const back = new URL(returnTo);
    for (const [k, v] of Object.entries({
      mode: "id_res", op_endpoint: "https://steamcommunity.com/openid/login", claimed_id: id, identity: id, return_to: returnTo,
      response_nonce: new Date().toISOString().slice(0, 19) + "Zabc", signed: "op_endpoint,claimed_id,identity,return_to,response_nonce", sig: "s",
    })) back.searchParams.set(`openid.${k}`, v);
    const r = await call(callback, new Request(back, { headers: { cookie: cookieFor(state) } }), envWith());
    return { to: r.headers.get("location"), set: r.headers.get("set-cookie") ?? "", state, asked };
  }
  it("signs in with the matching cookie, clears it, and doesn't send our state to Steam", async () => {
    const { to, set, asked } = await roundTrip((s) => `a=1; wpa_state=${s}`);
    expect(to).toBe("/me/");
    expect(set).toContain("wpa_session=");
    expect(set).toContain("wpa_state=; ");
    expect(asked).toHaveLength(1);
    expect(asked[0].has("state")).toBe(false);
  });
  it("refuses a callback link from someone else's sign-in, without asking Steam", async () => {
    for (const cookie of ["", "wpa_state=", `wpa_state=${crypto.randomUUID()}`]) {
      const { to, set, asked } = await roundTrip(() => cookie);
      expect(to).toBe("/me/?error=steam");
      expect(set).not.toContain("wpa_session=");
      expect(asked).toHaveLength(0);
    }
  });
  it("a second sign-in tab keeps the first one's state", async () => {
    const mine = crypto.randomUUID();
    expect((await roundTrip((s) => `wpa_state=${s}`, `wpa_state=${mine}`)).state).toBe(mine);
  });
});

describe("steam api failures", () => {
  afterEach(() => vi.unstubAllGlobals());
  const cookie = async () => `wpa_session=${await makeSession(SECRET, ID)}`;
  it("/api/me reports steam_error when the name/avatar refresh fails", async () => {
    vi.stubGlobal("fetch", async () => new Response("", { status: 403 }));
    const user = { steam_id: ID, display_name: null, avatar_url: null, plan: "free" };
    const r = await call(me, new Request("https://x.test/api/me", { headers: { cookie: await cookie() } }), envWith(fakeDb([user]).db));
    expect(await r.json()).toEqual({ signedIn: true, member: false, ended: false, user, steam_error: 403 });
  });
  it("/api/me fills in a missing name/avatar once Steam answers", async () => {
    vi.stubGlobal("fetch", async () => Response.json({ response: { players: [{ steamid: ID, personaname: "Borty", avatarfull: "https://a/x.jpg" }] } }));
    const { db, calls } = fakeDb([{ steam_id: ID, display_name: null, avatar_url: null, plan: "free" }]);
    const r = await call(me, new Request("https://x.test/api/me", { headers: { cookie: await cookie() } }), envWith(db));
    const body = (await r.json()) as { user: { display_name: string } };
    expect(body.user.display_name).toBe("Borty");
    expect(calls.at(-1)).toEqual([ID, "Borty", "https://a/x.jpg"]);   // saved
  });
  it("/api/friends: a 403 is a 502 error with the status, not 'private'", async () => {
    vi.stubGlobal("fetch", async () => new Response("", { status: 403 }));
    const r = await call(friends, new Request("https://x.test/api/friends", { headers: { cookie: await cookie() } }), envWith());
    expect(r.status).toBe(502);
    expect(await r.json()).toEqual({ error: "steam", status: 403 });
  });
  it("/api/friends: a 401 is a private list", async () => {
    vi.stubGlobal("fetch", async () => new Response("", { status: 401 }));
    const r = await call(friends, new Request("https://x.test/api/friends", { headers: { cookie: await cookie() } }), envWith());
    expect(await r.json()).toEqual({ friends: [], private: true });
  });
});

describe("friends lookup", () => {
  it("binds at most 100 params per D1 query", async () => {
    const { db, calls } = fakeDb();
    const ids = Array.from({ length: 250 }, (_, i) => String(0x110000100000000n + 39734272n + BigInt(i)));
    await signedUp(db, ids);
    expect(calls.map((c) => c.length)).toEqual([100, 100, 50]);
  });
});
