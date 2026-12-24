import { describe, it, expect } from "vitest";
import { steamLoginUrl, verifySteamCallback, getFriendIds, getPlayerSummary, cleanKey, SteamApiError, STEAM_OPENID } from "../../functions/_lib/steam";
import { makeSession, readSession } from "../../functions/_lib/session";

const CB = "https://example.test/auth/steam/callback";
const ID = "7656119" + "8000000001";

function callbackParams(over: Record<string, string> = {}) {
  return new URLSearchParams({
    "openid.ns": "http://specs.openid.net/auth/2.0",
    "openid.mode": "id_res",
    "openid.op_endpoint": STEAM_OPENID,
    "openid.claimed_id": `https://steamcommunity.com/openid/id/${ID}`,
    "openid.identity": `https://steamcommunity.com/openid/id/${ID}`,
    "openid.return_to": CB,
    "openid.response_nonce": new Date().toISOString().slice(0, 19) + "Zabc",
    "openid.assoc_handle": "1234567890",
    "openid.signed": "signed,op_endpoint,claimed_id,identity,return_to,response_nonce,assoc_handle",
    "openid.sig": "sig",
    ...over,
  });
}
const steamSays = (valid: boolean) => (async () => new Response(`ns:http://specs.openid.net/auth/2.0\nis_valid:${valid}\n`)) as unknown as typeof fetch;

describe("steam openid", () => {
  it("builds a login url that returns to us", () => {
    const u = new URL(steamLoginUrl(CB, "https://example.test"));
    expect(u.origin + u.pathname).toBe(STEAM_OPENID);
    expect(u.searchParams.get("openid.return_to")).toBe(CB);
  });
  it("accepts a callback Steam confirms", async () => {
    expect(await verifySteamCallback(callbackParams(), CB, steamSays(true))).toBe(ID);
  });
  it("rejects when Steam says invalid", async () => {
    expect(await verifySteamCallback(callbackParams(), CB, steamSays(false))).toBeNull();
  });
  it("rejects a return_to for another site", async () => {
    expect(await verifySteamCallback(callbackParams({ "openid.return_to": "https://evil.test/cb" }), CB, steamSays(true))).toBeNull();
  });
  it("rejects a non-Steam claimed id", async () => {
    const p = callbackParams({ "openid.claimed_id": "https://evil.test/openid/id/1", "openid.identity": "https://evil.test/openid/id/1" });
    expect(await verifySteamCallback(p, CB, steamSays(true))).toBeNull();
  });
});

describe("session cookie", () => {
  it("round-trips", async () => {
    const t = await makeSession("secret", ID);
    expect(await readSession("secret", t)).toBe(ID);
  });
  it("rejects a tampered or wrong-secret token", async () => {
    const t = await makeSession("secret", ID);
    expect(await readSession("other", t)).toBeNull();
    expect(await readSession("secret", t.replace(ID, "7656119" + "8000000002"))).toBeNull();
  });
  it("expires", async () => {
    const t = await makeSession("secret", ID, 0);
    expect(await readSession("secret", t)).toBeNull();
  });
});

describe("friends", () => {
  it("returns null for a private list (401)", async () => {
    const f = (async () => new Response("", { status: 401 })) as unknown as typeof fetch;
    expect(await getFriendIds("k", ID, f)).toBeNull();
  });
  it("throws when Steam fails for another reason", async () => {
    const f = (async () => new Response("", { status: 500 })) as unknown as typeof fetch;
    await expect(getFriendIds("k", ID, f)).rejects.toThrow();
  });
});

describe("openid hardening", () => {
  it("refuses a reply that repeats any openid.* key, without asking Steam", async () => {
    let asked = 0;
    const spy = (async () => { asked++; return new Response("is_valid:true\n"); }) as unknown as typeof fetch;
    for (const key of callbackParams().keys()) {
      const p = callbackParams();
      p.append(key, p.get(key)!);
      expect(await verifySteamCallback(p, CB, spy), key).toBeNull();
    }
    expect(asked).toBe(0);
  });
  it("rejects a callback path that only shares a prefix", async () => {
    expect(await verifySteamCallback(callbackParams({ "openid.return_to": CB + "X" }), CB, steamSays(true))).toBeNull();
  });
  it("rejects an old nonce (replay)", async () => {
    expect(await verifySteamCallback(callbackParams({ "openid.response_nonce": "2020-01-01T00:00:00Zabc" }), CB, steamSays(true))).toBeNull();
  });
  it("rejects when return_to is not signed", async () => {
    expect(await verifySteamCallback(callbackParams({ "openid.signed": "signed,op_endpoint,claimed_id,identity" }), CB, steamSays(true))).toBeNull();
  });
});

describe("steam web api errors", () => {
  const status = (s: number) => (async () => new Response("", { status: s })) as unknown as typeof fetch;
  it("a 403 (key rejected) throws, so it isn't shown as a private list", async () => {
    await expect(getFriendIds("k", ID, status(403))).rejects.toMatchObject({ status: 403, endpoint: "GetFriendList" });
  });
  it("a failed profile call throws with its status", async () => {
    await expect(getPlayerSummary("k", ID, status(403))).rejects.toBeInstanceOf(SteamApiError);
  });
  it("strips stray whitespace and quotes from the key", async () => {
    let seen = "";
    const f = (async (url: string) => { seen = new URL(url).searchParams.get("key")!; return new Response("{}"); }) as unknown as typeof fetch;
    await getPlayerSummary(' "ABC123"\n', ID, f);
    expect(seen).toBe("ABC123");
    expect(cleanKey("  k\n")).toBe("k");
  });
});
