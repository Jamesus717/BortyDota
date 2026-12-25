# Rust port: snapshots + low-memory training (2026-12-22)

Goal: retrain on all 228,887 Pi games within 6 GB on borty-server (recon: `docs/rust-port-recon.md`).
Branch `rust/port`. Nothing here changes the Python pipeline's default behaviour; the new paths are opt-in.

## What was built

| Piece | Where | What it does |
|---|---|---|
| Streaming snapshot builder | `rust/snapshots` (`snapshots` bin) | Port of `build_match_rows`. Reads match JSON from a dir, or **straight from `.tar.zst` chunks** (`--chunk`, `--chunks-dir`). 2 threads, bounded in-flight games. Output **byte-identical** to `pipeline/build_snapshots_stream.py`. |
| Matrix writer | `rust/snapshots` (`snap2mat` bin) | Streams `snapshots.csv` into `X.f32.zst` (row-major float32, NaN = empty, one zstd frame per 4096 rows, frame offsets in `X.idx`), `meta.i64` (match_id, start_time, snapshot_time, radiant_win, patch, duration) and `matrix.json`. Drops `ability_*` columns. About 10 MB RAM. |
| Low-memory trainer | `src/matrix_store.py`, `--matrix DIR` in `src/crossfit_wpa.py` and `pipeline/holdout_check.py` | Never builds a dense table. Reads rows from `X.f32.zst` in batches (needs the `zstd` command), mirrors them on the fly (same rules as `mirrored_training_frame`), runs the same sklearn preprocessor, and feeds LightGBM a `lgb.Sequence`, so LightGBM keeps only its binned copy (~240 B/row measured). Same split plan, folds, thinning, weights, LightGBM settings, calibration; same artifact format, so `score_wpa.py` is unchanged. |
| Parity tests (T9) | `tests/test_rust_parity.py`, `rust/snapshots/tests/golden.rs`, `tests/golden/` | Synthetic fixture (4 fake matches, no real data; `tests/golden/make_synthetic.py`). cargo test: Rust == golden CSV. pytest: Python == golden, Rust == Python (csv + manifest bytes). CI job `rust` in `.github/workflows/ci.yml`. |
| Compare script | `scripts/compare_crossfit.py` | Pooled metrics + per-row prediction diff between two crossfit runs. |

## Numbers (3k slice = 3,000 games, 121,183 rows; 10k = chunk-000, 10,000 games, 405,542 rows)

Python baselines are the earlier `run_stages.sh` runs (`/usr/bin/time -v`). Rust rows measured today on borty-server, 2 threads, 3 GB cgroup cap.

| Stage | Python 3k wall / peak RSS | Rust 3k | Rust 10k chunk (from .tar.zst) |
|---|---|---|---|
| build_snapshots | 3:21 / 32 MB | **0:06 / 96 MB** (33x) | **0:23 / 102 MB** |
| snapshots.csv to matrix (new step) | n/a | 0:05 / 5 MB | 0:15 / 5 MB |
| crossfit_wpa, 3 folds, 50 trees, jobs 2 | 10:38 / 2.93 GB | 7:53 / 1.96 GB (`--matrix`) | not run |
| crossfit 3 folds, 10 trees, jobs 2, `--matrix`, default scoring | 7:49 / 1.96 GB | | |
| same + `--fast-scoring` (new) | | **2:46 / 2.29 GB** | |
| train_model (non-blind) | 5:02 / 2.85 GB | not ported | |
| train_model --action-blind | 3:28 / 2.93 GB | not ported (crossfit covers it) | |
| export_v2 | 2:09 / 1.07 GB | not ported | |

The Python build_snapshots at 10k was not run; it scales linearly to ~11 min. Full data is 23 chunks: builder ~9 min, snap2mat ~6 min, `snapshots.csv` ~16 GB, `X.f32` ~19 GB (9.3M rows x 507 x 4 B), disk is fine (115 GB free).

### Parity (3k slice, same seeds, folds 3, trees 50)

| | Python | `--matrix` | diff |
|---|---|---|---|
| log loss | 0.54790 | 0.54790 | +0.00000 |
| Brier | 0.18662 | 0.18662 | +0.00000 |
| AUC | 0.79082 | 0.79082 | 0.00000 |
| accuracy / ECE(20) | 0.70547 / 0.02997 | same | 0.00000 |
| per-row p_radiant (121,183 rows) | | | max abs diff **0.00239**, mean 0.0000004, p99 0 |
| scored_actions delta_w (29,247 buys) | | | max abs diff 0.0024, mean 9e-7 |

The sample for bin edges is every row at 3k (fewer than LightGBM's 200k sample cap), so bins are the same; the one outlier row is a float32 vs float64 tie in a split. Limit was 0.002 on metrics: met with room.
`snapshots.csv` / manifest: Rust == Python byte for byte on the 3k slice and on the synthetic fixture.

## Memory: where it went, and the extrapolation to 228k

The old 2.9 GB at only 121k rows is not the table (121k x 500 x 4 B = 0.24 GB). It is copies: pandas float64 CSV load, the mirror concat (x2), the sklearn output (float64, x2 again), LightGBM's own copy, all alive together. At 9.3M rows that is ~230 GB (matches the 32 GB at 111k with `--fit-minute-step 2` in `docs/retrain-111k.md`).

New path, measured (fresh process, resident after LightGBM `Dataset.construct()`, fit rows including mirror):

| rows in Dataset | resident growth |
|---|---|
| 200,000 | 856 MB |
| 800,000 | 991 MB |

Marginal cost = (991 - 856) MB / 600,000 rows = **~236 B/row**; fixed part ~0.8 GB (LightGBM's 200k-row sampling buffers, not freed back to the OS). Peak during construction was a flat 2.35 GB in both runs (sampling transient, independent of rows). Binary dataset size from `save_binary` is 164 B/row, consistent.

Extrapolation, 228,887 games = ~9.28M rows (40.5 rows/game), 5 folds:

- fit rows per fold = 9.28M x 0.8 x 0.85 = 6.31M; mirrored = 12.6M.
- `--fit-minute-step 1`: 12.6M x 236 B = 3.0 GB + 0.8 fixed + meta table (9.28M x 6 x 8 B = 0.45 GB, plus row masks ~0.3 GB) + labels/weights (12.6M x 16 B = 0.2 GB) + Python/sklearn 0.4 GB = **~5.2 GB**. Tight.
- `--fit-minute-step 2` (what the 111k retrain used): 6.3M x 236 B = 1.5 GB, same other terms = **~3.7 GB**. Recommended on the server.
- Peak transients (sampling 2.35 GB, held-out scoring chunks of 50k rows ~1 GB) are below both.

This is arithmetic from the two measured points plus the 3k run, **not** a measured 228k run (full-data runs are not allowed before 26 Dec).

### Fast crossfit action scoring (`--fast-scoring`, branch rust/scoring)

Profile of the old path on 3k (cProfile, 3,000 `score_match_actions` calls, 915 s profiled): **586 s in `calibrated_probabilities`** (per-match sklearn ColumnTransformer + hero transform + imputer + 2 LightGBM calls, x2 for the mirror, on ~30 rows each), **266 s in `build_match_rows`** (pure Python), 17 s reading JSON. So most of the time was per-call overhead, not the model.
Fix (a): build state rows per match as before, but run the preprocessor + model once per ~5,000 accumulated rows across matches (`score_matches_batched` in `src/score_wpa.py`). All steps are row-wise, so results are identical. Old path stays the default; `score_match_actions` is unchanged in behaviour.

| 3k slice, 3 folds, 10 trees, jobs 2 | wall | peak RSS |
|---|---|---|
| before (default) | 7:49 | 1.96 GB |
| after (`--fast-scoring`, batch 5k) | 2:46 | 2.29 GB |

Parity vs the default path, same seeds: `scored_actions.csv` (29,247 buys) and `minute_wp.csv` (121,183 rows) are **byte-identical** (`cmp`), so max abs diff of delta_w and p_radiant is 0.
Extrapolation (estimate: training + fold prediction is ~80 s of the 3k runs, from the profile, so scoring alone is ~390 s before and ~86 s after, 4.5x): x76 games = 8.2 h before, **~1.8 h after**. What remains is `build_match_rows` (pure Python, ~266 s profiled per 3k, i.e. most of the 1.8 h). Next step if needed: process pool over matches, or port it to Rust. Memory at 228k is unchanged by this (batch is fixed-size).

### State rows from Rust (`--state-rows`, branch rust/state-rows)

The rest of the scoring cost was `build_match_rows` in pure Python. `snapshots --requests` now builds the same rows at the asked seconds:

1. `src/state_rows.py --output requests.txt` writes `match_id t1 t2 ...` from actions.csv (same time rule as the Python path).
2. `snapshots --requests requests.txt` (`--matches-dir` or `--chunks-dir`) writes `rows.csv` (ability_* columns left out) and `index.csv` (match, byte offset, length, times).
3. `crossfit_wpa.py --fast-scoring --state-rows DIR` checks every match and time before training starts, then reads ~5k rows per model call. A missing or different match stops the run.

No float32: cells are Python `repr` and are parsed round-trip. Opt-in; without the flag nothing changes. Parity tests: `tests/test_rust_parity.py` (custom times including 0, last second, past the last grid minute, duplicates, out of range; dir and `.tar.zst`).

Measured, 3k slice, 3 folds, 10 trees, jobs 2, `--matrix --fast-scoring`, 3 GB / 200% CPU cap, one run each (`dota-data/out/state_rows_3k/`):

| step | wall | peak RSS |
|---|---|---|
| crossfit, rows built in Python | 2:50 | 2.13 GB |
| new: write requests | 0:05 | 0.19 GB |
| new: build rows in Rust (93,253 rows, 150 MB) | 0:05 | 0.10 GB |
| crossfit `--state-rows` | **1:05** | 1.91 GB |

`scored_actions.csv` (29,247 buys) and `minute_wp.csv` (121,183 rows) are byte-identical (`cmp`).

Extrapolated to 228k games (x76, **not measured**): crossfit saves ~2.2 h; the two new steps add ~15 min; `rows.csv` ~11 GB of disk. Building from all chunks has not been timed.

### Export from tables (`--tables`, branch rust/export-tables)

`export_v2` kept every match dict and pushed every purchase through Python tuples before `trackable` dropped most of them. Now:

1. `flatten` (`rust/snapshots/src/bin/flatten.rs`) streams match JSON (`--matches-dir` or `--chunks-dir`) into one binary file per column plus `meta.json`: per match, per player-game, and per tracked purchase (item keys as integer codes). Same filters, position rule and match order as `load_matches`, except that it fails (and leaves no `meta.json`) when a `minute_wp.csv` match has no readable file: a missing chunk must not shrink the stats.
2. `export_v2.py --tables DIR` (`src/flat_tables.py`) builds the same `pg`/`buys` values from them. Id columns are small ints. `key` stays a string: a categorical would reorder `value_counts` ties. It stops if the tables were built from another patch window, tracked-item list or `minute_wp.csv`.

Opt-in; without the flag no match dict handling changes. The CI parity test (`tests/test_rust_parity.py`) covers dir and `.tar.zst` input: same frame values, exported JSON identical.

Measured, 3k slice and its first 1,000 matches, 3 GB / 200% CPU cap, one run each (`dota-data/out/export_tables_3k/`, `run.sh`):

| | 1k wall / peak RSS | 3k wall / peak RSS |
|---|---|---|
| `export_v2` (default) | 0:35 / 326 MB | 1:29 / 1,041 MB |
| `flatten` (new step, from a dir) | 0:01 / 33 MB | 0:03 / 93 MB |
| `export_v2 --tables` | 0:31 / **136 MB** | 1:16 / **204 MB** |

`diff -r` of the two output trees (244 files at 1k, 249 at 3k): identical except `generated` in `meta.json` (that run fixed `PYTHONHASHSEED=0`; no longer needed, see below).

The straight line through 1k and 3k gave **~8 GB** at 228,887 games. Superseded by the next section.

### Lower export memory, repeatable output (branch export/batch)

- `collapsed_components` works in batches of whole player-games (`COLLAPSE_BATCH` = 200k buys). A part and its bigger item share a player-game, so the result is the same. At 30k games this step's peak fell from 960 to 591 MB.
- `_derive` drops the collapsed parts with one copy of the buys frame instead of two. In a line-by-line test this lowered that step at 30k games; on a whole export the peak did not move (949 MB before the change, 951 after).
- `neutrals_block`: neutrals with equal counts are now ordered by item key. Before, their order changed with `PYTHONHASHSEED`. One-off change in hero files: tied picks may swap places, and on a tie at 5th place a different neutral may make the list. Counts, shares and win rates are unchanged.

Output against the PR #10 code on the 1k and 3k slices: identical except `generated` and that tie order; the same on the 30k size test below (11 batches against unbatched). Tables mode and default mode, each with a random hash seed, give identical trees.

Size test: the 3k tables repeated with new match ids (synthetic; `dota-data/out/export_batch/`: `scale.py`, `probe.py`, `one.sh`), `--tables`, 3 GB / 200% CPU cap, one run each. Peak is the highest `VmHWM` of any step; wall includes the probe.

| games (buys, collapse batches) | before: wall / peak | after: wall / peak |
|---|---|---|
| 3,000 (216k, 2) | 1:16 / 204 MB | 1:17 / 201 MB |
| 15,000 (1.08M, 6) | not run | 3:45 / 562 MB |
| 30,000 (2.16M, 11) | 5:42 / 960 MB | 5:41 / 951 MB |

**Extrapolation to 228,887 games (straight lines, not measured; MB = 1024 KB):**

| line through | before | after |
|---|---|---|
| 3k and 30k | ~6,500 MB | ~6,500 MB |
| 15k and 30k | not run | **~6,100 MB** |

So the export is still at or just over the 6 GB goal, with no margin, and **the whole-run peak barely moved** (960 to 951 MB at 30k). The earlier ~8 GB came from a 1k-to-3k line that was too steep. Peak step now: `_derive`. At 30k the process reaches 905 MB there and creeps to 951 MB while the files are built and written. `matchup_lists` fits in freed memory at 30k; a straight line cannot show if it still does at 228k. Wall time on the same lines: ~30-40 min.

### Item actions from the chunks (`actions`, branch rust/actions)

`extract_item_actions.py` was the last RUNBOOK stage that needed the match JSON unpacked. `actions` (`rust/snapshots/src/bin/actions.rs`) is a port of it: same filters, split plan, record order (by file name), number formatting and diagnostics counts, from `--matches-dir` or `--chunks-dir`. The Python script stays the reference and its defaults are unchanged; RUNBOOK stage 3 now runs the binary.

- **Missing or broken chunk:** `--chunks-dir` needs the `list.txt` that `scripts/pull_pi.sh` writes beside the chunks. A listed game found in no chunk, or a chunk that cannot be read, ends the run with an error and no output files.
- **`source_path`** from chunks is the name inside the chunk (`<id>.json`), as in the snapshot manifest. Python gives the same with `--matches-dir .` from the unpacked folder. Crossfit does not read it with `--state-rows`.
- **Differences:** `generated_at` is the run's own clock. A file that is not readable JSON is counted in `match_rejections` as in Python, but under the Rust parser's message.
- **Crossfit needed no change:** `--state-rows` requires `--fast-scoring`, and that path passes match ids on without reading match files.

Parity: `tests/test_rust_parity.py` (synthetic, dir and `.tar.zst`; rejected matches, all exclusion reasons, an item upgraded into another). `cmp` against Python on the 3k slice (dir) and the 3k rehearsal games (chunks): `actions.csv` identical, `diagnostics.json` identical apart from the `generated_at` line.

Measured, one run each, 3 GB / 200% CPU cap (`dota-data/out/actions_3k/`):

| | Python wall / peak RSS | Rust wall / peak RSS |
|---|---|---|
| 3k slice, from a dir (29,466 records) | 13.4 s / 55 MB | **2.7 s** / 102 MB |
| 3k rehearsal games | 7.7 s / 50 MB (unpacked folder) | **1.9 s / 36 MB** (from chunks) |

Extrapolated to 228,887 games (x76, **not measured**): ~3 min from the chunks. The rows are held until the end to sort them (~2.2 KB per match), so under 1 GB.

RUNBOOK stages 1-5 ran on the rehearsal chunks with no match folder at all (10 trees, 5 folds; `runbook.sh`, `runbook.log`), so stage 0 is removed.

### Missing or broken chunks (branch rust/finish-checks)

`snapshots` (also with `--requests`) and `flatten` now apply the check `actions` already had, from the same code (`games.rs`): `--chunks-dir` needs `list.txt`, every listed game must be in a chunk and every chunk readable, or the run ends with an error and leaves no output files. `--limit` stops early on purpose, so it skips the listed-game check; `--chunk FILE` has no list to check. On good input all outputs of the four binaries are unchanged (`cmp`, 28 files each from the 3k slice dir and the 3k rehearsal chunks, against `main`; `dota-data/out/finish_checks/cmp.sh`).

### Holdout check with `--matrix`

3k slice, production = 1,500 games drawn with a fixed seed, 300 held out (12,272 rows), 30 trees, jobs 2, `--fit-minute-step 2`, 3 GB / 200% CPU cap, one run each (`dota-data/out/finish_checks/`). It ran without code changes.

| | wall | peak RSS |
|---|---|---|
| `--snapshots` | 0:23 | 2.12 GB |
| `--matrix` | 0:22 | 1.32 GB |

| match-balanced, `--snapshots` / `--matrix` | log loss | Brier | AUC | accuracy | ECE(20) |
|---|---|---|---|---|---|
| production recipe | 0.55130 / 0.55130 | 0.18820 / 0.18820 | 0.78533 / 0.78532 | 0.70046 / same | 0.02678 / 0.02678 |
| new | 0.55323 / 0.55323 | 0.18923 / 0.18923 | 0.78643 / 0.78643 | 0.70190 / same | 0.04097 / 0.04097 |

Row-weighted metrics and calibration slopes agree to 5 decimals too (largest metric difference: 0.0001, one early-minute ECE). New minus production log loss: 0.00193 / 0.00192, same 95% range.

Per-row p_radiant: new model max difference 0.0024; production recipe max **0.018**, with only 2 of 12,272 rows above 0.000001. Traced for one of them: its value in one feature sits exactly on a tree split. `--matrix` trains on float32 and both score in float64, so the two thresholds (2.6e-8 apart) send the row different ways in 8 of 30 trees. **Tolerance used:** metrics within 0.002 (the crossfit limit), and at most 0.1% of rows more than 0.005 apart. A max-per-row limit is not useful, because a tie can move one row by a few trees' worth.

**Known difference on small data:** LightGBM's `feature_pre_filter` drops features that can never satisfy `min_child_samples=30` from an array, but not from the streamed `Sequence`. The column sampling then differs and the models drift apart (80 synthetic games: raw probabilities up to 0.15 apart; identical with the filter off in both). On the 3k slice the two production-recipe models had the same trees apart from thresholds within 1.1e-7. Reasoning, not measured: at full size even fewer features are rare enough to matter. The CI test (`test_holdout_check_matrix_matches_normal_mode`) switches the filter off in both modes; crossfit `--matrix` shares this behaviour. Nothing was changed, so the default Python path trains as before.

## What is left (honest list)

1. **Done: crossfit action scoring (`--fast-scoring`, then `--state-rows`, see above).** Original note: `score_match_actions` rebuilds snapshot rows per purchase in Python, single core: on 3k games it is ~6 of the 7.9 minutes. Scaled x76 that is ~7-8 hours for 228k. Next port: run it per fold in a process pool, or in Rust.
2. **Done: `export_v2 --tables`, batched (see above).** Extrapolated peak is still at or just over 6 GB at 228k. Next, if wanted: `Data.__init__` keeps `flat` (the original `pg` and `buys`) alive through `_derive`, and that `buys` frame is 167 MB at 30k (about 1.3 GB at 228k). Releasing it (`del flat` in `Data.__init__`) was tried and reverted: `_derive` fell from 905 to 745 MB at 30k, but the whole-run peak only went from 951 to 935 MB (15k: 562 to 541) and the 228k estimate did not improve (~6,200 MB from 15k and 30k). The peak moved to a short spike in `build_meta`, which merges `minute_wp` with the match results; that merge and `_derive` would both need work.
3. `actions` and `aggregate_wpa.py` not measured at scale.
4. `train_model.py` (non-blind and `--action-blind`) is not ported. The retrain recipe in `docs/retrain-111k.md` does not need it (crossfit + holdout_check train their own fold models).
5. **Done on 3k: `holdout_check.py --matrix` (see above).** Not run at 228k: wall time and memory there are not known.
6. rust-anything `record`/`diff`/`gate` were not used: the output-file comparison (byte parity) replaced it, as the recon predicted for DataFrame-heavy code.
7. **Done:** no RUNBOOK stage needs the match JSON unpacked. Other tools that read a match folder (`score_wpa.py`, `audit_wpa.py`, `export_v2.py` without `--tables`) still do.

### Export memory, second round (branch rust/export-ram)

What grew with games and was cut: `item_rows` kept a copy of every item's rows (together a second copy of all buys); `_override_with_scored` merged the whole buys table; `__init__` kept the old `pg` and `buys` alive; `build_meta` merged the win-model table into another copy; `matchup_lists` joined all games at once. No spill files.

Measured with `--tables`, 3 GB / 200% CPU cap, one run each (`dota-data/out/export_ram/run.sh`). Outputs equal `main` except `generated` (`PYTHONHASHSEED=0`).

| games | `main`: wall / peak RSS | now: wall / peak RSS |
|---|---|---|
| 500 | 0:20 / 118 MB | 0:20 / 111 MB |
| 1,500 | 0:44 / 154 MB | 0:45 / 140 MB |
| 3,000 | 1:17 / 205 MB | 1:19 / 179 MB |

**Estimate for 228,887 games, not measured: 3.5 to 4.7 GB, so 4 GB is not proven.** The 1.5k-3k line gives ~6.0 GB now against ~7.8 GB for `main`, but small slices overstate it (15k-30k gave ~6.1 GB for `main`). The low end takes the 15k-30k slope (26.9 KB a game) less the removed copies (~11 KB a game, counted from table sizes); the high end scales the new line by 6.1 / 7.8. A size test at 15k and 30k, as above, would settle it.
