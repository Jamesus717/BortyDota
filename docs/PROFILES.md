# Profiles: Steam sign-in (Cloudflare Pages Functions + D1)

Steam sign-in lives on the same domain as the static site. Code came from the old WPAProfiles Worker (commit 080c997).

## Where things are
- `functions/`: Pages Functions. Cloudflare picks up `functions/` at the repo root next to the `site/dist` build, both with git builds and with `wrangler pages deploy site/dist` run from the repo root.
  - `auth/steam/login.ts` (GET): sends you to Steam.
  - `auth/steam/callback.ts` (GET): checks the reply with Steam, saves the user, sets the cookie, goes to `/me/` (or `/founders/` if sign-in started there: `login?return=/founders/`, a fixed allow-list kept in a 10-minute `wpa_return` cookie).
  - `auth/logout.ts` (POST only): clears the cookies.
  - `api/me.ts`, `api/friends.ts` (GET): JSON for `/me/` and the nav.
  - `_lib/`: shared code. It exports no `onRequest`, so it never becomes a route.
- `db/schema.sql`: the D1 tables.
- `site/static/me.js` + `build_me()` in `site/build_site.py`: the `/me/` page. `site/static/site.js` swaps the nav's "Sign in" for your avatar.
- `tests/profiles/`: vitest (`npm test`). CI job "Profiles (Pages Functions)".

## "Your games" report
- `functions/api/games.ts` (GET `/api/games`) + `functions/_lib/stratz.ts`: the signed-in player's last 20 parsed ranked All Pick games since `config/patch_window.json`, in one STRATZ request. Premium gets all of them; free gets one. The gate is on the server.
- `functions/api/history.ts` (GET `/api/history`) + `functions/_lib/history.ts`: the hero pool coach's kept games (premium only: free gets 403 `{error:"premium"}`). `/api/games` upserts a premium member's freshly fetched games into `game_history` (no extra STRATZ call), or their cached ones if they have none kept yet (a new Founder), at most 200 per player, this patch only, and drops a player's rows with their `report_cache` row (30 days without a visit). Run `db/migrations/0003_game_history.sql` on the remote D1 before deploying; without it `/api/history` answers 503 and the panel uses the latest 20 games.
- Cache: D1 table `report_cache`, one row per player. Fresh for 6 h, 30 min for a private profile, 60 s between tries when STRATZ fails (the old report is served meanwhile). Rows not refreshed for 30 days are deleted.
- Page: `report_block()` in `site/build_site.py` + `site/static/report.js`. It scores buys with `/data/draft.json` (same maths as the draft tool) and `/data/report.json` (`site/report_data.py`: buy floors 500 overall / 100 on the hero, "smaller sample" under 500 on the hero, item ids, recipes, timing curves).
- Daily cap: the token is shared with the collector, so the site makes at most `STRATZ_DAILY_CAP` calls per UTC day (default 300, counted in `report_calls`; free accounts stop at two thirds). Past it, players get their saved report or "try again later".
- Swaps: only between items in the same group in `config/item_roles.json`, 0.6-1.25x the price, usually bought on that hero within 5 minutes of the player's buy.
- **Before deploying:** add `STRATZ_TOKEN` as a Pages secret (Production and Preview), and run:
  ```
  npx wrangler d1 execute wpa-profiles --remote --file=db/migrations/0002_report_cache.sql
  ```
  Without either, `/api/games` answers 503 and the page says the report isn't available.
- Local: put `STRATZ_TOKEN` in `.dev.vars` too. The token is shared with the collector, so its daily quota is too.

## Build to Dota 2 (in-game guide download)
- `functions/api/build.ts` (GET `/api/build?hero=<id>&pos=<all|1-5>[&vs=<id,...>]`) + `functions/_lib/guide.ts`: a `.build` guide file (Valve KeyValues) as a download.
- The standard build is free, signed in or not, and needs no D1. `vs=` (1–5 enemies) is premium: `users.plan` is checked on the server, else 403 `{error:"premium"}`.
- Data: `/data/builds/<id>.json`, written by `site/guide_data.py` during `python site/build_site.py`, read through the Pages `ASSETS` binding.
- Local: `/auth/dev-login?plan=premium|free`, then the counter build page shows the download box under the results.

## Security choices
- OpenID `return_to` must exactly match our callback (origin and path), and the fields we use must be signed by Steam.
- Nonces older than 5 minutes are refused (replay guard).
- Session cookie: `steamId.expiry.HMAC-SHA256`, HttpOnly, Secure, SameSite=Lax, 30 days. `SESSION_SECRET` must be 32+ characters or every route returns 500.
- `wpa_hint=1` is a readable cookie with nothing in it. It only tells static pages that `/api/me` is worth calling.
- Friends lookups go to D1 in chunks of 100 (D1's bound-parameter limit), at most 2,000 friends (Steam's own maximum).
- The root `functions/_middleware.ts` (301s to the canonical address) runs before every Function and, through `site/dist/_routes.json`, before the static pages (not `/assets/*`, the favicons or the web manifest), so static pages do use up Functions requests.

## Local dev
```
npm ci
npm ci --prefix web && python site/build_site.py
npm run db:local          # schema into the local D1
npm run dev               # wrangler pages dev site/dist on http://localhost:8788
```
`db/schema.sql` already has the hero pool coach's `game_history` table. On an older local D1, add it with
`npx wrangler d1 execute wpa-profiles --local --file=db/migrations/0003_game_history.sql`.

`.dev.vars` (gitignored) holds `SESSION_SECRET` and `STEAM_WEB_API_KEY`. For local premium tests, add `DEV_TEST_MODE=1` there too (never in Cloudflare). Then, on `localhost` only:
- `http://localhost:8788/auth/dev-login?plan=premium` signs you in as a made-up "Local tester" with a premium plan.
- `http://localhost:8788/auth/dev-login?plan=free` does the same on the free plan.

It sets that tester's real `users.plan` in the local D1, so features are tested through the real plan check. `/api/games` then answers from `functions/_lib/dev_games.json` (24 made-up games, 20 returned) instead of STRATZ: no relay, no daily cap, no cache. `/api/history` (premium only) answers all 24 fixture games, so the hero pool coach shows it looks past the latest 20. Anywhere but `localhost`/`127.0.0.1`, or without the variable, `/auth/dev-login` is a 404 and `/api/games` works as normal (`functions/_lib/dev.ts`). `wrangler.toml` is only there so `wrangler d1 execute` can find the database. It has no `pages_build_output_dir`, so Pages ignores it and the dashboard keeps the bindings.

## Cloudflare setup (Borty, once)
1. Pages → dotawpa → Settings → Functions (Bindings) → D1 database: variable `DB` = `wpa-profiles`. Do this for Production and Preview.
2. Pages → dotawpa → Settings → Variables and Secrets: add `SESSION_SECRET` (encrypted, 32+ random characters) and `STEAM_WEB_API_KEY` (encrypted). Do this for Production and Preview.
3. Run the schema on the remote database:
   ```
   npx wrangler d1 execute wpa-profiles --remote --file=db/schema.sql
   ```
4. Redeploy, then open `/me/` and sign in.
