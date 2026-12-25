# Patch day

What to do when Valve ships a new Dota patch, so the site shows the new patch's numbers as soon as there's enough data. Everything here is free: OpenDota's free tier (no key) plus STRATZ's free token.

## Before the patch (once)

- `.env` has `STRATZ_TOKEN=...` (free: stratz.com, log in with Steam, API page). No OpenDota key needed.
- Rehearse with a dry run. It uses a sandbox and changes nothing in `data/`, `web/public/stats` or `site/dist`:

```bash
.venv/Scripts/python.exe pipeline/patch_day.py --dry-run
```

## On patch day

**1. Wait for OpenDota to know the patch.** OpenDota adds new patches to its patch list within hours. The runner refreshes the list itself and prints `NEW PATCH.` when the newest patch differs from what the site shows. To check by hand, run it with `--no-pull --skip-constants` off and read the first lines, or look at `data/constants/patch.json`.

**Before running, by hand, in this order:**

1. `config/patch_window.json`: set `name`, `opendota_patch_id`, `min_start_time` (and `_iso`), `released_iso`, `new_items`, `removed_items`, and clear `max_start_time`. A letter patch (7.42b) has the same OpenDota id as before, so nothing moves the window for you. Keep the file: the site takes its stats folder from `name` (7.42b -> `web/public/stats/742b/`) and stops with an error if that folder has no export.
2. `config/phase1.json` `core_items`: add new items under 1,900 gold to `include`.
3. `site/build_site.py`: update the "New in 7.42" page copy, and the "New 7.42 items" note in `src/export_v2.py`.

Then find leftovers of the old patch. Every hit should be a comment, a usage example, history, or page copy from step 3 that you have updated:

```bash
git grep -nE "[\"'/]7[0-9]{2}[a-z]?[\"'/]|(New|new) 7\.[0-9]{2}" -- site src pipeline web/src web/scripts .github
```

**2. Run the whole thing:**

```bash
.venv/Scripts/python.exe pipeline/patch_day.py --pull 2000
```

This runs, in order:

| Step | Script | What it does |
|---|---|---|
| constants | `fetch_matches.fetch_constants` | refreshes patch list, heroes, items (~5 free calls) |
| pull | `src/collect_matches.py --free-tier --stratz` | OpenDota finds games; STRATZ fetches details first; OpenDota handles the rest |
| snapshots | `src/build_snapshots.py` | one row per game minute, **newest patch only** |
| purchases | `src/extract_all_purchases.py` | every core-item buy, with its order (1st, 2nd, ...) |
| crossfit | `src/crossfit_wpa.py` | win % model (hero bag) trained 5 times, every buy scored by a model that never saw its game |
| first-core | (in `patch_day.py`) | 1st-item subset for the hero and item pages |
| aggregate | `src/aggregate_wpa.py` | per hero + item results with likely ranges |
| exports | `web/scripts/export_data.py`, `src/export_draft.py`, `src/export_v2.py` | `site.json`, `draft.json` and the per-patch folder |
| site | `site/build_site.py` | static pages in `site/dist` |

Nothing is deployed. Check the site locally (`.claude/launch.json` "site", port 8090), then deploy by hand (see `docs/DEPLOY.md`). Ask Borty first.

**3. Keep pulling, rebuild as data grows.** New games don't exist yet on patch day, so the first pull is small.

- Patch day: `--min-start-age-hours 3` (the default). **STRATZ has almost none of these yet** (0 of 26 in the dry run at ~3 h; 24 of 100 at 4–8 h), so OpenDota does the work, with parse requests. Free OpenDota is 3,000 calls a day, about **850 matches**, so day one is slow on the free tier.
- Faster day one (costs money, needs Borty's OK): the OpenDota key at about $0.01 per 100 calls. ~3 calls a match, so 5,000 matches ≈ 15,000 calls ≈ $1.50. Use `src/collect_matches.py` with `--per-minute 600 --workers 16 --budget 15000` instead of `--free-tier`.
- From day 2: `--min-start-age-hours 24`. STRATZ has about 65% of day-old games, which is the fastest free route (about 1,000 matches an hour).
- Rebuild without pulling: `--no-pull`.

## How much data before the site switches over

| New-patch matches | What to show |
|---|---|
| under 1,500 | keep the old patch's site up; add a "new patch, updating" note |
| 1,500 to 5,000 | switch over; most items say "early sign" or "fair sample", which is honest |
| 5,000+ | normal: about 40+ items per hero with 100+ buys |
| 20,000+ | per-hero and draft numbers get tight |

Free throughput is about 850 matches on day one (OpenDota only), then about 10,000 a day once games are a day old (STRATZ's 1,500 calls an hour sets the pace). So on the free tier expect the switch over on day 2 and a solid site by day 3 to 4. With the paid key, day one can reach the switch-over point for about $1.

## Things that change with a patch

- **New heroes:** handled. The hero bag learns a column for every hero it sees; heroes with few games show "early sign".
- **New or reworked items:** item names, icons and costs come from the refreshed constants. Check `config/phase1.json` (`core_items`): a new item under 1,900 gold won't count as core unless it's added to `include`.
- **Patch name on the site:** read from the data, except the "New in 7.42" copy in `site/build_site.py`.
- **STRATZ npc names** for tower kills are cached in `data/constants/stratz_npcs.json`. Delete it after a patch that changes the map so it's fetched again.
- **Old patch data** stays in `data/matches`. The snapshot step filters to the newest patch, so it never mixes in.

## If something fails

Each step writes to `data/logs/patch-day-YYYY-MM-DD.log` (or `patch-day.log` in the dry-run sandbox). Every step is a plain script, so you can re-run just the one that failed with the arguments shown in the log. The pull resumes where it stopped.

**Item hover text** is separate: after the export, run `python site/tools/make_item_tips.py <dotaconstants items.json>` and commit `site/static/item-tips.json`.

## Dry run results

The last run's numbers are in `data/_patchday_dryrun/patch_day_last_run.json`.

**2026-10-18:** 300 copied matches + 22 new ones pulled (all from OpenDota: STRATZ had 0 of 42 games ~3 h old; 97 free calls). Every step passed, 13.8 min in total:

| Step | Time |
|---|---|
| constants | 0.0 min |
| pull (22 matches) | 10.9 min (mostly waiting on OpenDota parses) |
| snapshots | 0.4 min |
| purchases | 0.1 min |
| crossfit (100 trees) | 2.2 min |
| aggregate, exports, site | 0.2 min |

At full size (5,000 matches, 300 trees) the cross-fit takes about 30 min and the snapshots about 10 min, so a rebuild without the pull is roughly 45 min. Real `data/`, `web/public/stats` and `site/dist` were untouched.
