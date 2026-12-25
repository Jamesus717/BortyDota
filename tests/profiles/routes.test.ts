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
    expect(to.searchParams.get("openid.return_to")).toBe("https://bortybranch.dotawpa.pages.dev/auth/steam/callback");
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

describe("where sign-in lands", () => {
  const evil = ["//evil.com", "https://evil.com", "https:", "\\\\evil", "/\\evil.com", "%2F%2Fevil.com", "/founders/../me/", "/founders/?x=1", "/draft/", ""];
  const ok = () => vi.stubGlobal("fetch", vi.fn(async (u: string) => new Response(String(u).includes("openid") ? "is_valid:true\n" : "{}")));
  const signIn = (cookie: string) => {
    const back = "https://x.test/auth/steam/callback";
    const q = new URLSearchParams({
      "openid.mode": "id_res", "openid.op_endpoint": "https://steamcommunity.com/openid/login", "openid.return_to": back,
      "openid.claimed_id": `https://steamcommunity.com/openid/id/${ID}`, "openid.identity": `https://steamcommunity.com/openid/id/${ID}`,
      "openid.signed": "op_endpoint,claimed_id,identity,return_to,response_nonce", "openid.response_nonce": `${new Date().toISOString().slice(0, 19)}Zabc`,
    });
    return call(callback, new Request(`${back}?${q}`, { headers: { cookie } }), envWith());
  };
  const loginWith = (query: string) => call(login, new Request(`https://x.test/auth/steam/login${query}`), envWith());

  it("/founders/ is remembered and used after sign-in", async () => {
    const l = await loginWith("?return=/founders/");
    expect(l.headers.get("set-cookie")).toContain("wpa_return=/founders/; Path=/auth/steam; HttpOnly");
    expect(new URL(l.headers.get("location")!).searchParams.get("openid.return_to")).toBe("https://x.test/auth/steam/callback");
    ok();
    const r = await signIn("wpa_return=/founders/");
    expect(r.headers.get("location")).toBe("/founders/");
    expect(r.headers.get("set-cookie")).toContain("wpa_return=; Path=/auth/steam; HttpOnly; Secure; SameSite=Lax; Max-Age=0");
  });
  it("a plain sign-in clears an abandoned return and lands on /me/", async () => {
    expect((await loginWith("")).headers.get("set-cookie")).toContain("wpa_return=; ");
    ok();
    expect((await signIn("")).headers.get("location")).toBe("/me/");
  });
  it("anything else falls back to /me/, as a query or a forged cookie", async () => {
    ok();
    for (const v of evil) {
      for (const query of [`?return=${v}`, `?return=${encodeURIComponent(v)}`])
        expect((await loginWith(query)).headers.get("set-cookie"), v).toContain("wpa_return=; ");
      expect((await signIn(`wpa_return=${v}`)).headers.get("location"), v).toBe("/me/");
    }
  });
});
