import { movedTo } from "./_lib/canonical";
import type { Handler } from "./_lib/env";

// Runs before every Function and, through site/dist/_routes.json, before the static pages (not /assets/*).
export const onRequest: Handler = async ({ request, next }) => {
  const to = movedTo(new URL(request.url), request.method);
  if (!to) return next();
  return new Response(null, { status: 301, headers: { location: to, "cache-control": "public, max-age=3600" } });
};
