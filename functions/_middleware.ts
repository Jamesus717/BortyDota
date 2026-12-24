import { movedTo } from "./_lib/canonical";
import { hasLineup, lineupText, rewriteHead } from "./_lib/draftPreview";
import type { Env, Handler } from "./_lib/env";

// Runs before every Function and, through site/dist/_routes.json, before the static pages (not /assets/*).
export const onRequest: Handler = async ({ request, env, next }) => {
  const url = new URL(request.url);
  const to = movedTo(url, request.method);
  if (!to) return request.method === "GET" && hasLineup(url) ? withLineup(url, env, await next()) : next();
  return new Response(null, { status: 301, headers: { location: to, "cache-control": "public, max-age=3600" } });
};

/** The draft page with the lineup named in its preview tags. Anything going wrong serves the page as it was. */
async function withLineup(url: URL, env: Env, page: Response): Promise<Response> {
  try {
    if (page.status !== 200 || !page.headers.get("content-type")?.includes("text/html")) return page;
    const list = await env.ASSETS.fetch(new URL("/data/draft-heroes.json", url));
    if (!list.ok) return page;
    const text = lineupText(url.searchParams, await list.json());
    if (!text) return page;
    const html = rewriteHead(await page.clone().text(), text);
    const headers = new Headers(page.headers);
    for (const h of ["content-length", "etag", "last-modified"]) headers.delete(h);   // they describe the unchanged file
    return new Response(html, { status: 200, headers });
  } catch {
    return page;
  }
}
