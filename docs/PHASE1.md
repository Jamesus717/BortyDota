# Phase 1: first core item ΔW

Goal: ΔW for the first core item on 10 heroes, from ranked Ancient 2+ games, with enough buys to trust.

## The rules (edit `config/phase1.json`)

| Rule | Setting |
|---|---|
| Games | Ranked All Pick, current patch |
| Rank | Average rank **Ancient 2+** (`rank_tier` 62, about 4,000 MMR) |
| First core item | First assembled, non-consumable item costing **1,900+ gold**, plus **Blink Dagger, Drum, Vanguard, Veil of Discord, Essence Distiller, Mekansm** |
| Focus heroes | Ember Spirit, Legion Commander, Io, Dark Willow, Necrophos, Puck, Zeus, Outworld Devourer, Dragon Knight, Sniper |

The rank floor is checked twice: when pulling, and again when building snapshots and extracting items. So older low-rank matches already in `data/matches` are left out too.

## 1. Pull matches

```
python src/collect_matches.py 5000
```

- The number is the **total** you want. Run the same command again and it carries on where it stopped.
- It only spends a call on ranked, Ancient 2+ games that finished at least 2 hours ago.
- Unparsed matches get a parse request, and the collector comes back to them about 8 minutes later instead of waiting.
- **Free tier:** OpenDota allows **3,000 calls a day**. The collector stops just before that and tells you to run it again tomorrow.
- **With an API key** in `.env` (costs $0.01 per 100 calls):
  ```
  python src/collect_matches.py 5000 --per-minute 600 --workers 16
  ```

Test run (2026-10-13, free tier): about 3.5 calls and 1 parse request per accepted match. That's about 11 matches a minute and about 800 a day on the free tier.

| | 5,000 matches |
|---|---|
| Calls | about 17,500 |
| Free tier | about 6 days (one run a day) |
| With key at 600/min | about 30–60 min, about $1.75 |

## 2. Build, train, score

```
python src/build_snapshots.py
python src/train_model.py
python src/extract_item_actions.py
python src/train_model.py --action-blind
python src/crossfit_wpa.py
python src/aggregate_wpa.py
python src/audit_wpa.py
```

Or in the dashboard: **Run snapshots → train → audit**, then **Run all WPA steps**.

`crossfit_wpa.py` replaces `score_wpa.py` for Phase 1. It scores **every** match out of sample (5 folds), instead of only the newest 15%. That gives about 6–9× more scored buys from the same data.

## 3. Check the results

In the dashboard **Items** tab, pick each focus hero (they're listed first).

**Go** if:
- the top items make sense to us as players,
- the main items have **100+ buys**,
- the Model tab's audit shows "Calibration never flips predictions" passing.

## What changed in the original prototype's code

- `extract_item_actions.py`: first **core** item rule, plus the rank floor.
- `build_snapshots.py`: rank floor.
- `train_model.py`: a 10-minute calibrator falls back to the global one if its slope is ≤ 0 or it has fewer than 30 matches.
- `aggregate_wpa.py`: scope label is now `first_core_item`.
- New files: `collect_matches.py`, `crossfit_wpa.py`, `match_filters.py`, `config/phase1.json`.
- `fetch_matches.py` and `score_wpa.py` are unchanged and still work.
