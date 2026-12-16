import { describe, it, expect } from "vitest";
import { movedTo, MOVED_HOSTS } from "../../functions/_lib/canonical";
import { onRequest } from "../../functions/_middleware";
import config from "../../site/site_config.json";

const BASE = config.base_url.replace(/\/$/, "");
const host = new URL(BASE).host;
const at = (u: string, method = "GET") => movedTo(new URL(u), method);

describe("canonical host redirect", () => {
  it("moves the old pages.dev host and www to base_url, keeping path and query", () => {
    expect(MOVED_HOSTS.has("dotawpa.pages.dev")).toBe(true);
    expect(at("https://dotawpa.pages.dev/heroes/axe/?pos=1")).toBe(`${BASE}/heroes/axe/?pos=1`);
    expect(at(`https://www.${host}/`)).toBe(`${BASE}/`);
    expect(at("https://dotawpa.pages.dev/", "HEAD")).toBe(`${BASE}/`);
  });
  it("leaves the real host, branch previews and localhost alone", () => {
    for (const u of [`${BASE}/items/`, "https://bortybranch.dotawpa.pages.dev/", "https://3f2a1b.dotawpa.pages.dev/me/",
                     "http://localhost:8788/", "http://127.0.0.1:8794/heroes/"]) expect(at(u)).toBeNull();
  });
  it("never moves the API, sign-in routes or a POST", () => {
    expect(at("https://dotawpa.pages.dev/api/stripe-webhook", "POST")).toBeNull();
    expect(at("https://dotawpa.pages.dev/api/me")).toBeNull();
    expect(at("https://dotawpa.pages.dev/auth/steam/callback?openid.mode=id_res")).toBeNull();
    expect(at(`https://www.${host}/me/`, "POST")).toBeNull();
  });
  it("middleware answers 301 or passes through", async () => {
    const next = async () => new Response("page", { status: 200 });
    const run = (u: string) => (onRequest as unknown as (c: unknown) => Promise<Response>)({ request: new Request(u), next });
    const moved = await run("https://dotawpa.pages.dev/tiers/");
    expect(moved.status).toBe(301);
    expect(moved.headers.get("location")).toBe(`${BASE}/tiers/`);
    expect((await run(`${BASE}/tiers/`)).status).toBe(200);
  });
});
