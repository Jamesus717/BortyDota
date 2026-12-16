# Retrain at 111k games (7.42a), 8 Dec 2026

The win % model and every site export rebuilt on **111,181 games** (was 30,009): all 7.42a games the Pi
collected from 25 Nov to 7 Dec 08:03 UTC (STRATZ 96.9%, OpenDota 3.1%), 7.14M buys.
Same recipe as the live build: 5-fold cross-fit, hero bag, 300 trees. One change: the model trains on
every 2nd snapshot minute (`--fit-minute-step 2`) so the folds fit in 32 GB. Every row is still scored.
On a 1.5k-game test, step 2 and step 1 gave log loss 0.5682 vs 0.5681 and item dW5 corr 0.985.

The pass criteria were written down before the full results came in.

## Verdict

| Check | Rule | Result | |
|---|---|---|---|
| Held-out log loss | new ≤ production, bootstrap hi95 of (new − prod) ≤ 0 | 0.4846 vs 0.4900 match-balanced; diff −0.0054, 95% CI −0.0065 to −0.0043 | PASS |
| Held-out AUC | ≥ prod − 0.002 | 0.8154 vs 0.8110 | PASS |
| Held-out ECE | ≤ prod + 0.5 pt | 2.45% vs 2.46% | PASS |
| Crossfit ECE(20) | ≤ 3.0% and ≤ prod + 0.5 pt | 2.33% (prod 2.60%) | PASS |
| Overall calibration slope | in [0.9, 1.1] | **0.879** row-weighted (prod 0.867); 0.984 match-balanced | **FAIL as written, not a regression** |
| Early slope, min 0–10 | in [0.8, 1.2] | 0.845 crossfit, 0.840 held-out (prod 0.830 / 0.828) | PASS |
| Early per-minute ECE, min 0–10 | every minute ≤ 5% | max 3.23% (min 9), same max as prod | PASS |
| Item dW5 vs the 30k build | Pearson ≥ 0.85 on items with 500+ buys in both | 0.924 (90 items, Spearman 0.915, 0 beyond 3 SE) | PASS |
| No item with \|dW5\| > 10 pts | | max 3.6 pts | PASS |
| Items at 500+ buys | count, and is 500 enforced? | 115 of 119 item files (30k: 113). The 4 under 500 are all new 7.42 items. `grades.min_buys` is null (site floor 100), so 500 is **not enforced** | **NEEDS BORTY** |
| Data contract | `site/contract_check.py` | PASS (v1.2); largest hero file 149.6 KB; site builds 2,166 pages | PASS |

## 20% held-out games vs production

A seeded random 16,234 games (660,631 rows) that production never trained on (`pipeline/holdout_check.py`).
Production is rebuilt from its recipe on its own 30,009 games. The new model trains on the other 94,947.

| | production (30k) | new (95k) |
|---|---|---|
| log loss (rows) | 0.5229 | **0.5177** |
| log loss (match-balanced) | 0.4900 | **0.4846** |
| Brier | 0.1775 | **0.1755** (diff −0.0020, CI −0.0025 to −0.0016) |
| AUC | 0.8110 | **0.8154** |
| accuracy | 72.3% | **72.7%** |
| ECE(20) | 2.46% | 2.45% |
| calibration slope (all) | 0.878 | 0.878 |
| calibration slope (min 0–10) | 0.828 | 0.840 |

## Cross-fit (the numbers the site shows)

| | 30k live | 111k |
|---|---|---|
| log loss | 0.5290 | **0.5190** |
| accuracy | 71.9% | **72.6%** |
| AUC | 0.806 | **0.814** |
| ECE(20) | 2.60% | **2.33%** |
| match-balanced accuracy | 74.2% | **74.9%** |

ECE by minute 0–10 (111k): 2.35, 2.51, 1.79, 1.43, 1.45, 1.64, 2.06, 2.65, 2.88, 3.23, 2.56 %.

### About the slope fail
`pipeline/calibration_check.py` (new) gives the slope of y ~ logit(p) by game phase:

| minutes | 0–10 | 11–20 | 21–30 | 31–40 | 41+ |
|---|---|---|---|---|---|
| 111k | 0.845 | 0.856 | 0.878 | 0.909 | 0.936 |
| 30k | 0.830 | 0.837 | 0.865 | 0.894 | 0.951 |

Weighting every game once (the model's calibration step uses match-balanced weights) gives 0.984, inside the band.
Row-weighted, the model is a little too confident at every phase. That was just as true of the live 30k build
(0.867), so this retrain does not cause it, and the new model is closer to 1. The [0.9, 1.1] rule was set
without checking production against it. **Suggested call:** ship, and treat the slope as its own follow-up:
either a row-weighted recalibration step in `crossfit_wpa.py`, or rewrite the rule as match-balanced.

## Item sanity: 30k live vs 111k (`pipeline/compare_runs.py`)

90 items have 500+ buys in both runs. Pearson 0.924, median shift 0.12 pts, 3 sign flips, **0 items beyond 3 SE**.
Biggest movers (z), for a human look:

| item | 30k dW5 | 111k dW5 | buys 30k → 111k | z |
|---|---|---|---|---|
| dagon_5 | −0.23 | +1.02 | 1,047 → 2,871 | +2.1 |
| yasha_and_kaya | +1.18 | +0.75 | 8,642 → 26,607 | −2.0 |
| mekansm | +0.72 | +1.10 | 7,406 → 26,844 | +1.6 |
| rapier | +1.04 | +1.85 | 1,108 → 3,419 | +1.5 |
| meteor_hammer | +0.49 | +0.21 | 9,543 → 31,092 | −1.5 |
| dagon_3 | −0.46 | +0.24 | 1,275 → 3,456 | +1.3 |
| veil_of_discord | +0.61 | +1.18 | 1,724 → 6,412 | +1.2 |
| dagon_4 | −0.42 | +0.27 | 1,025 → 2,784 | +1.1 |
| essence_distiller | +0.84 | +0.62 | 10,176 → 46,498 | −1.1 |
| crimson_guard | +1.98 | +1.37 | 1,268 → 3,773 | −1.1 |

The Dagon levels flipping from negative to positive is the only story here, and it is within 2 SE (thin at 30k).

## New 7.42 items are still thin

STRATZ leaves the new items out of its purchase data, so only the 3,497 OpenDota-parsed games count them.
Buys in the item files (30k → 111k):

| item | 30k | 111k |
|---|---|---|
| bloodslinger | 1,468 | 3,462 |
| berserkers_sabatons | 267 | 661 |
| ristuls_devotion | 184 | 431 |
| starforge | 163 | 381 |
| caduceus | 140 | 324 |
| skypiercer | 129 | 301 |

All are above the 100-buy grading floor. Four are under 500. **Proposed fix:** spend the Pi's free OpenDota calls
on parsed games that have new items (`--opendota-first`), or use STRATZ playbackData if it ever includes them.

## Code changes in this PR (besides the data)

- `src/export_v2.py`
  - Drops match keys it never reads on load (metadata, objectives, per-minute gold/xp arrays). A parsed match
    took ~0.5 MB in memory, so 111k games needed ~56 GB; now ~15 GB. With a fixed hash seed the output on
    1.5k games is byte-identical to before.
  - Hero size budget (150 KB, contract v1.1): the most played heroes (Windranger, Abaddon, Pudge) were
    still at 159–183 KB after the last trim step, because every single-position row cleared the old
    360-buy floor. Two new steps:
    1. drop the "all" block's thin rows (under 100 buys);
    2. then keep raising both floors.

    Solid rows go last. Effect at 111k: only 3 heroes need the new steps. Pudge drops "all" rows under
    100 buys (63 rows left; the 30k build showed 55). Abaddon (100 → 64 rows) and Windranger (80 → 52) drop "all"
    rows under 240 buys and position rows under 480. Every other hero is unchanged by this.
- `site/mock/make_mock.py`: mocks run the same trim, since their counts scale with the real site.json.
- `pipeline/calibration_check.py`: slope by phase (above).
- Earlier commits on this branch: streamed snapshots, float32/chunked crossfit, `--fit-minute-step`,
  `pipeline/holdout_check.py`, `pipeline/compare_runs.py`.

## Data in this PR

`web/public/stats/742a/all/*`, `site.json`, `draft.json`, `matchups.json`, `proof.json` rebuilt from the 111k run.
`proof.json` keeps its old STRATZ cross-check section (not re-fetched).

## Known follow-ups

- Calibration slope (above).
- Enforce 500 buys or not: `config/core_items.json` `grades.min_buys` also changes hero×item grades.
- New items: more OpenDota-parsed games.
- `export_v2` orders tied neutral-item picks differently from run to run (existing; string hash order).
- The Pi→PC copy was a one-off over SSH: the PC has no Syncthing.
