# Pipeline: pull → build → site, in one command

```
.venv\Scripts\python pipeline\run_daily.py
```

It does three things:
1. **Pulls** about 1,000 new ranked Ancient 2+ matches from today's games, using the **free tier only** (3,000 OpenDota calls a day, no spend). It only takes games that started 4+ hours ago, so long games aren't missed.
2. **Rebuilds** everything: snapshots, the win % model and its audit, item extraction, the item-blind model, cross-fit ΔW, aggregation and the item audit.
3. **Regenerates the site** in `site/dist/`. It doesn't deploy it.

The rebuild is skipped if fewer than 200 new matches came in. It stops at 20,000 matches. Settings are in `pipeline/schedule.json`.

## Options

| Command | What it does |
|---|---|
| `run_daily.py --no-pull` | Rebuild and regenerate only |
| `run_daily.py --pull-only` | Collect only |
| `run_daily.py --force-build` | Rebuild even if few new matches came in |
| `run_daily.py --keyed --budget 3000` | Use the API key, capped at 3,000 calls (about $0.30) |

## Logs

- `data/logs/pipeline-YYYY-MM-DD.log`: everything each step printed.
- `data/logs/runs.jsonl`: one line per run (matches before and after, whether it rebuilt, whether the audits passed).

## Run it every day

```
powershell -ExecutionPolicy Bypass -File pipeline\install_schedule.ps1
```

This registers "DotaWPA daily" in Windows Task Scheduler (time in `schedule.json`, default 05:00). It runs while you're logged in and catches up if the PC was off.

To remove it:

```
powershell -Command "Unregister-ScheduledTask -TaskName 'DotaWPA daily' -Confirm:$false"
```

At about 1,000 matches a day, 5,000 to 20,000 takes about 15 days, free. A full rebuild at 20k takes a few hours, which is why it runs at 05:00.

## Things to watch

- **New patch:** older-patch matches drop out of the build automatically, so match counts reset and climb again.
- **Disk:** about 0.5 MB per match, so 20k matches is roughly 10 GB in `data/matches/`, plus a snapshot table of about 1.4 GB.

## New hero: early item numbers (`export_new_hero.py`)

For a hero too new to be in the 7.42a build (Bex & Bogg, id 150). Writes `web/public/stats/new_hero_items.json`, marked `"early": true` with the game count.

1. Copy the hero's games from the Pi into a gitignored folder (read-only on the Pi: one tar stream, nothing written there). The list comes from the manifest (`focus_hero: 150`) or a scan of recent files:
   ```bash
   ssh $PI_USER@$PI_HOST 'cd /srv/dotawpa/data/matches && tar cf - -T -' < ids150.txt | tar xf - -C data/new_hero_150/matches
   ```
   (`ids150.txt` = one `<match_id>.json` per line.)
2. Run it. The first run copies constants, takes the new hero's ability names from OpenDota and trains the model once (about 30 min on the 30k snapshots; games with the hero are left out, so every hero game is out of sample). Later runs only score new games (a few minutes):
   ```
   .venv\Scripts\python pipeline\export_new_hero.py --hero 150 --data data/new_hero_150 ^
       --constants-from data_742a/constants --refresh-abilities ^
       --train-snapshots data_742a/snapshots.csv
   ```
3. Numbers: dW = win chance added in the 5 min after the buy (same as export_v2), 95% match-clustered range, verdicts at 100+ buys (the site's rule), items under 30 buys left out.

Don't write into `data_742a/`: it's a Syncthing mirror of the Pi.

### Scheduled refresh (`--pull-from`, `--commit`)

The "DotaWPA new hero count" task (every 3 hours, `a scheduled task running publish_new_hero.py`) also refreshes the item numbers:

```
python pipeline\export_new_hero.py --hero 150 --data $DATA_DIR\new_hero_150 ^
    --pull-from $PI_USER@$PI_HOST:/srv/dotawpa/data --commit
```

- `--pull-from` reads the Pi's `match_manifest.jsonl` for accepted games tagged `focus_hero: 150`, then copies only the ones missing locally in one tar stream. It writes nothing on the Pi, and only plain `<match_id>.json` files are unpacked.
- `--commit` must run in a checkout on BortyBranch (it pulls first). It commits `new_hero_items.json` and pushes only when the numbers changed (a new `updated` time alone doesn't count).
