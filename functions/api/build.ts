import { json, notConfigured, type Handler } from "../_lib/env";
import { fileName, guideText, parseHero, parsePos, parseVs, previewMoves, type HeroBuildFile } from "../_lib/guide";
import { COOKIE, getCookie, readSession } from "../_lib/session";

// GET /api/build?hero=<id>&pos=<all|1-5>[&vs=<id,id,id,id,id>] → an in-game Dota 2 guide file (.build) download.
// The standard build is free for everyone, signed in or not: the same items are public on the hero pages.
// The vs= lineup variant is premium: it checks users.plan on the server exactly as /api/games does,
// so a free or signed-out request gets 403 {error:"premium"} and no file.
// &preview=1 (with vs=) is free for everyone and answers only {count, item, dir}: how much the lineup guide differs.
// Data: /data/builds/<id>.json from the static site (site/guide_data.py), read through the ASSETS binding.
// Locally, /auth/dev-login?plan=premium|free (DEV_TEST_MODE=1, localhost) sets the tester's real plan.

export const onRequestGet: Handler = async ({ request, env }) => {
  const q = new URL(request.url).searchParams;
  const hero = parseHero(q.get("hero"));
  if (!hero.ok) return json({ error: hero.error }, 400);
  const pos = parsePos(q.get("pos"));
  if (!pos.ok) return json({ error: pos.error }, 400);
  const vs = parseVs(q.get("vs"), hero.value);
  if (vs && !vs.ok) return json({ error: vs.error }, 400);

  const preview = q.get("preview") === "1";
  if (preview && !vs) return json({ error: "bad vs" }, 400);

  if (vs && !preview) {
    const bad = notConfigured(env);
    if (bad) return bad;
    const steamId = await readSession(env.SESSION_SECRET, getCookie(request, COOKIE));
    const user = steamId
      ? await env.DB.prepare("SELECT plan FROM users WHERE steam_id = ?1").bind(steamId).first<{ plan: string }>()
      : null;
    const premium = user?.plan === "premium";
    if (!premium) return json({ error: "premium" }, 403);
  }

  if (!env.ASSETS) return json({ error: "server not configured" }, 500);
  const res = await env.ASSETS.fetch(new URL(`/data/builds/${hero.value}.json`, request.url).toString());
  if (!res.ok) return json({ error: "unknown hero" }, 400);
  let file: HeroBuildFile;
  try {
    file = (await res.json()) as HeroBuildFile;
  } catch {
    return json({ error: "unknown hero" }, 400);   // e.g. a dev server answering the 404 page as HTML
  }
  if (!file.positions?.[pos.value]) return json({ error: "no build for this role" }, 400);
  if (vs?.ok && vs.value.some((id) => !file.heroes[String(id)])) return json({ error: "bad vs" }, 400);
  if (preview && vs?.ok) return json(previewMoves(file, pos.value, vs.value));

  const now = Math.floor(Date.now() / 1000);
  const text = guideText(file, pos.value, now, vs?.ok ? vs.value : undefined);
  return new Response(text, {
    headers: {
      "content-type": "text/plain; charset=utf-8",
      "content-disposition": `attachment; filename="${fileName(file, now)}"`,
      "cache-control": "no-store",
      "x-robots-tag": "noindex",
    },
  });
};
