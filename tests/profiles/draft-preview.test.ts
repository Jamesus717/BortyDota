import { describe, it, expect } from "vitest";
import { lineupText, rewriteHead } from "../../functions/_lib/draftPreview";
import { onRequest } from "../../functions/_middleware";

const HEROES = { juggernaut: "Juggernaut", axe: "Axe", lion: "Lion", lina: "Lina", sven: "Sven", zeus: "Zeus",
                 tiny: "Tiny", "natures-prophet": "Nature's Prophet" };
const text = (q: string) => lineupText(new URLSearchParams(q), HEROES);
const PAGE = `<title>Generic</title><meta name="description" content="d"><link rel="canonical" href="https://x/draft/">
<meta property="og:title" content="Generic"><meta property="og:description" content="d"><meta property="og:url" content="https://x/draft/">
<meta name="twitter:title" content="Generic"><meta name="twitter:description" content="d">`;

describe("lineup text", () => {
  it("names the hero and 0 to 6 enemies, at most five", () => {
    const vs = ["axe", "lion", "lina", "sven", "zeus", "tiny"];
    const want = ["", " against Axe", " against Axe and Lion", " against Axe, Lion and Lina", " against Axe, Lion, Lina and Sven",
                  " against Axe, Lion, Lina, Sven and Zeus", " against Axe, Lion, Lina, Sven and Zeus"];
    want.forEach((w, n) => expect(text(`hero=juggernaut&vs=${vs.slice(0, n)}`)).toBe(`Juggernaut items${w}`));
  });
  it("skips unknown, repeated, own and script entries", () => {
    expect(text("hero=juggernaut&vs=nobody,axe,axe,juggernaut,<script>,__proto__,constructor,lion")).toBe("Juggernaut items against Axe and Lion");
  });
  it("is null without a known hero, matching case as draft.js does", () => {
    for (const q of ["", "vs=axe", "hero=nobody&vs=axe", "hero=<script>alert(1)</script>", "hero=toString", "hero=Juggernaut&vs=axe"]) expect(text(q)).toBeNull();
    expect(text("hero=juggernaut&vs=AXE,Lion")).toBe("Juggernaut items");
  });
});

describe("head rewrite", () => {
  it("changes titles and descriptions only, escaped", () => {
    const out = rewriteHead(PAGE, `Nature's <b> "$&" items`);
    expect(out).not.toContain("Generic");
    expect(out).not.toContain("<b>");
    expect(out).toContain("<title>Nature&#39;s &#60;b&#62; &#34;$&#38;&#34; items | ");
    expect(out.match(/&#60;b&#62;/g)).toHaveLength(5);
    expect(out).toContain('<link rel="canonical" href="https://x/draft/">');
    expect(out).toContain('<meta name="description" content="d">');
    expect(out).toContain('<meta property="og:url" content="https://x/draft/">');
  });
});

describe("middleware", () => {
  const run = async (path: string, assets: () => Promise<Response> = async () => Response.json(HEROES)) => {
    const page = new Response(PAGE, { headers: { "content-type": "text/html; charset=utf-8", etag: '"a"' } });
    const context = { request: new Request(`http://localhost${path}`), env: { ASSETS: { fetch: assets } }, next: async () => page };
    return { page, res: await (onRequest as unknown as (c: unknown) => Promise<Response>)(context) };
  };
  it("rewrites a lineup link and drops the file's etag", async () => {
    const { res } = await run("/draft/?hero=juggernaut&vs=axe,lion");
    expect(await res.text()).toContain('og:title" content="Juggernaut items against Axe and Lion | ');
    expect(res.headers.get("etag")).toBeNull();
  });
  it("serves the page untouched for other pages, junk, huge input and errors", async () => {
    const fail = async (): Promise<Response> => { throw new Error("down"); };
    for (const [path, assets] of [["/draft/"], ["/items/?hero=axe"], ["/draft/?hero=nobody"], [`/draft/?hero=axe&vs=${"x".repeat(600)}`],
                                  ["/draft/?hero=axe", fail], ["/draft/?hero=axe", async () => new Response("", { status: 404 })],
                                  ["/draft/?hero=axe", async () => new Response("not json")]] as const) {
      const { page, res } = await run(path, assets);
      expect(res).toBe(page);
      expect(await res.text()).toBe(PAGE);
    }
  });
});
