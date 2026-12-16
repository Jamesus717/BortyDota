# BortyDota

**Dota 2 items ranked by the win chance they add, not by win rate.**
Live site: **https://secretstats.co.uk/**

![Hero page](docs/preview/2026-11-07/hero-juggernaut-1280.png)

## What is it?

Most item stats say "people who buy X win 55%". That mostly tells you who was already winning. BortyDota asks a better question: *how much did the game change when the item was bought?* Pick a hero, see which items actually helped, at which minute, and where they hurt.

## Win Probability Added (WPA), simply

A model looks at the game every minute (gold, XP, levels, items, towers...) and says how likely each team is to win. **WPA is how much that number moves because of an action.**

Example: at 18:00 your team has a 52% chance to win. You buy Black King Bar. Five minutes later the model says 57%. That buy is worth **+5% WPA**. Averaged over thousands of games, a hero's items can be ranked by the win chance they really add, with a 95% range and a minimum sample size, so a handful of lucky games cannot top the list.

![Item page](docs/preview/2026-11-07/item-black-king-bar-1280.png)

## How the model works

All of this is in `src/` and `pipeline/`:

1. **Collect** completed, parsed ranked matches from OpenDota and STRATZ (`src/collect_matches.py`, `src/fetch_matches.py`, `src/stratz_source.py`; `pipeline/pull_until.py` runs it continuously within free API limits).
2. **Snapshots** (`src/build_snapshots.py`): one row per 60 seconds of game time with player gold, XP, level, inventory and backpack, ability state, wards, and tower/barracks/ancient state, using only events at or before that moment. Kills, deaths, last hits, damage and other leaky or terminal values are left out.
3. **Win-probability model** (`src/train_model.py`): a logistic-regression baseline and a LightGBM classifier, trained on a chronological split with frozen calibration and test cutoffs (`evaluation_split.json`), then calibrated with logistic calibrators per 10-minute bucket. Training uses mirrored (side-swapped) rows so the model is symmetric between the two teams.
4. **Action-blind model**: a version trained without the item columns, so it cannot "see" the purchase it is scoring.
5. **Scoring** (`src/extract_item_actions.py`, `src/score_wpa.py`): for each purchase, WPA is the out-of-sample win chance after the buy minus the win chance at the buy (the site leads with the 5-minute figure). `src/crossfit_wpa.py` and `src/audit_*.py` check that scoring is out-of-sample and leak-free.
6. **Aggregate and export** (`src/aggregate_wpa.py`, `src/export_v2.py`, `src/export_build.py`, `src/export_draft.py`, `src/export_matchups.py`): per hero and item, with match-clustered 95% ranges. Verdicts need 100+ buys.
7. **Site** (`site/build_site.py`): a static HTML site built from the exported stats, plus Cloudflare Pages Functions (`functions/`, schema in `db/`) for Steam sign-in and profiles.

The full step-by-step pipeline reference is in [docs/PIPELINE.md](docs/PIPELINE.md).

## Run it locally

Needs Python 3.10+ and Node 22.

```bash
# Python side
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
pytest

# Site JS and Pages Functions
npm ci
npm test
npm run typecheck
npm run functions:build
node --test tests/*.test.mjs
npm ci --prefix web        # fonts used by the site build tests
```

Derived data (match caches, snapshots, models) is not in this repo. The pipeline reads and writes it under `DATA_DIR`, which defaults to `../BortyDota-private/data` (set `DATA_DIR` to any folder). To build the site you need the exported stats in `web/public/stats/` (see its README), then:

```bash
python site/build_site.py
python -m http.server 8090 --directory site/dist
```

Copy `.env.example` to `.env` for an optional OpenDota key. Never commit keys. Some tests need the stats and are skipped when they are missing.

Deploy notes: [docs/DEPLOY.md](docs/DEPLOY.md), [docs/PATCH-DAY.md](docs/PATCH-DAY.md), [docs/PROFILES.md](docs/PROFILES.md).

## Data sources and credits

- [OpenDota](https://www.opendota.com): parsed matches and game constants.
- [STRATZ](https://stratz.com): parsed matches. Powered by STRATZ.

Both are used under their own terms. Raw match data is not redistributed here.

## Prior work

The approach (win probability from game state, and the change in it as a value measure) follows Jalovaara, Perttu (2024), *Win probability estimation for strategic decision-making in esports*, master's thesis, Aalto University: https://sal.aalto.fi/publications/pdf-files/theses/mas/tjal24a_public.pdf. The thesis is not part of this repo. See `CITATION.cff`.

## Licence

- Code: [AGPL-3.0](LICENSE).
- Published aggregate stats: CC BY 4.0 (attribution "BortyDota (secretstats.co.uk)") once they are published in this repo. They are not included yet, pending confirmation of OpenDota and STRATZ redistribution terms. See [DATA_LICENSE.md](DATA_LICENSE.md).
- Dota 2 is a trademark of Valve Corporation. BortyDota is not affiliated with or endorsed by Valve.

See also [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

*A solo project by Borty.*
