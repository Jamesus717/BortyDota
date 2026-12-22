# Deploying the public site (Cloudflare Pages, free)

Nothing here has been run yet. Each step needs Borty's go-ahead.

## What gets deployed

`site/dist/`: plain HTML, CSS and fonts made by `python site/build_site.py`. There's no server or database. Cloudflare Pages' free plan covers it, with no card needed.

The `npx wrangler` commands below use the version locked in `package-lock.json`. Run `npm ci` in the project folder first, and run them from there.

## One-time setup (Borty)

1. Make a free Cloudflare account at https://dash.cloudflare.com/sign-up.
2. Log the CLI in. A browser window opens, and you approve it there:
   ```
   npx wrangler login
   ```
3. Create the project. The name becomes `<name>.pages.dev`:
   ```
   npx wrangler pages project create dotawpa --production-branch main
   ```
4. Put the real address in `site/site_config.json` → `base_url` (now `https://secretstats.co.uk`; the old `dotawpa.pages.dev` is in `old_hosts` and 301s there), then rebuild:
   ```
   .venv\Scripts\python site\build_site.py
   ```

## Deploy

```
npx wrangler pages deploy site/dist --project-name dotawpa
```

It prints the live URL. Re-running it publishes a new version, and old versions stay available to roll back to in the Cloudflare dashboard.

## After the first deploy

- **Search:** add the site to Google Search Console and submit `/sitemap.xml`.
- **Daily updates:** once the schedule is on, add `npx wrangler pages deploy site/dist --project-name dotawpa` as the last step of `pipeline/run_daily.py` (a `--deploy` flag), so new data goes live automatically.
- **Custom domain (costs money, ask first):** buy the domain, then Cloudflare dashboard → the Pages project → Custom domains. Update `base_url` and rebuild.
- **Ads (ask first):** apply to an ad network once there's traffic (AdSense wants real content and visitors). Then set `ads_enabled: true` and put the network's tag in the `ad()` function in `site/build_site.py`. The slots are already in every page.

## Before going public

- Valve's art: hero and item images load from Valve's CDN, like Dotabuff and STRATZ. Read Valve's terms before charging for Premium.
- Name: BortyDota (2026-12-16; SecretStats from 2026-12-08), set as `name` in `site/site_config.json` (`site/brand.py`, `functions/_lib/brand.ts`). The domain moves by changing `base_url` there; the planned move to bortydota.com and its 301, Stripe and SEO steps are in `the private ops notes`.
