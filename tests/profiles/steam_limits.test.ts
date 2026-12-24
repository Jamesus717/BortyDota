import { describe, it, expect, vi, afterEach } from "vitest";
import { onRequestGet as friends } from "../../functions/api/friends";
import { getFriendIds, getPlayerSummary, STEAM_OPENID, verifySteamCallback } from "../../functions/_lib/steam";
import { makeSession } from "../../functions/_lib/session";

const SECRET = "x".repeat(32);
const ID = "7656119" + "8000000001";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Steam calls", () => {
  it("all give up after 8 seconds", async () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    const signals: unknown[] = [];
    const f = (async (_url: string, init?: RequestInit) => {
      signals.push(init?.signal);
      return new Response("{}");
    }) as typeof fetch;
    const back = "https://x.test/auth/steam/callback";
    const claimed = `https://steamcommunity.com/openid/id/${ID}`;
    const q = new URLSearchParams({
      "openid.mode": "id_res", "openid.op_endpoint": STEAM_OPENID, "openid.claimed_id": claimed,
      "openid.identity": claimed, "openid.return_to": back,
      "openid.response_nonce": new Date().toISOString().slice(0, 19) + "Zx",
      "openid.signed": "op_endpoint,claimed_id,identity,return_to,response_nonce",
    });
    await verifySteamCallback(q, back, f);
    await getPlayerSummary("k", ID, f);
    await getFriendIds("k", ID, f);
    expect(signals).toHaveLength(3);
    for (const s of signals) expect(s).toBeInstanceOf(AbortSignal);
    expect(timeout.mock.calls).toEqual([[8000], [8000], [8000]]);
  });
});

describe("/api/friends", () => {
  it("looks up every friend up to 2000, 100 per query", async () => {
    const all = Array.from({ length: 2000 }, (_, i) => String(76561198000000100n + BigInt(i)));
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ friendslist: { friends: all.map((steamid) => ({ steamid })) } })));
    const sizes: number[] = [];
    const db = { prepare: () => ({ bind: (...p: string[]) => ({ all: async () => {
      sizes.push(p.length);
      return { results: p.includes(all[1999]) ? [{ steam_id: all[1999] }] : [] };
    } }) }) };
    const request = new Request("https://x.test/api/friends", { headers: { cookie: `wpa_session=${await makeSession(SECRET, ID)}` } });
    const r = await (friends as unknown as (c: unknown) => Promise<Response>)({ request, env: { DB: db, SESSION_SECRET: SECRET, STEAM_WEB_API_KEY: "k" } });
    expect(await r.json()).toEqual({ friends: [{ steam_id: all[1999] }] });
    expect(sizes).toEqual(Array(20).fill(100));
  });
});
