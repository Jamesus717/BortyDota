# Rust port recon: BortyDota data pipeline (2026-12-22, overnight n21)

Goal: retrain on ALL Pi games in <= 6 GB RAM on borty-server (8 GB shared with Immich). The Python export of 111k games needed ~15 GB (docs/retrain-111k.md) and the crossfit needed 32 GB.

## 1. rust-anything

- Version **6.3.0** (`cargo install --locked`, 5 min build). Docs: `docs/how-it-works.md`, `docs/inputs.md`, `skills/rust-anything/SKILL.md` in the crate source.
- `doctor`: cargo, node, python 3.15, cc, java OK; Android bits OK; MCP server answers (38 tools); bwrap sandbox OK (for `record --sandbox`). rustfmt + clippy were missing: installed with `rustup component add rustfmt clippy` (gate needs them). Not installed on purpose: go, ruby, kotlinc, codex, wasm (unused). The only red left is "Claude Code mcp / skill" = `setup`, deliberately NOT run (edits agent configs).
- Workflow: `analyze` (plan) -> `bridge <repo> <unit>` (PyO3 crate with `port.rs` stubs) -> `record` (runs the Python original on generated + `--inputs` + `--from-tests -- pytest` cases, saves `cases.jsonl`) -> `build` -> `diff` -> `fuzz` -> `bench` -> `gate` (fmt, clippy -D warnings, tests, held-out, no unwrap where original errors, size <= 3x original+50, stale recording) -> `enable` (rebinds the Python functions to the Rust module, `disable` reverts byte for byte). `go --agent claude -- python3 app.py` automates profile->bridge->record->port->gate->enable for the top function.
- What verify (`diff`/`gate`) needs: a recording of the ORIGINAL on JSON-able arguments. Float tolerance via `record --float-tolerance 1e-9`; `--pin-clock` for time/random; `--from-tests -- pytest` re-uses our 62 test files; `--inputs calls.jsonl` for real match JSON. Python 3.15 present (ok).
- **Limit that matters here:** functions taking pandas/numpy (`np.ndarray`) cannot be recorded on the unit path ("numpy array parameters: High"). `train_model.py`, `crossfit_wpa.py`, `export_v2.py` (DataFrame-heavy) are mostly this. Use `app record`/`app replay` for those, or port a whole stage with plain-list/file in -> file out and compare the OUTPUT FILES (csv/json) byte- or tolerance-wise. Match-JSON -> rows functions (`build_match_rows`) take/return plain dicts, so they DO fit the unit path.
- `analyze` output (static, saved below in section 6) ranks tiny leaf files first (core_items, scored_fill ...). Ignore that order: it scores readiness, not memory. Parse error in 1 file (unreported which; check with `analyze --json` before bridging).
- `profile`/`worth-it`/`go` need a real workload = local match data (none yet, see 3).

## 2. Pipeline reading

Stages (docs/PIPELINE.md, pipeline/run_daily.py): collect -> `build_snapshots` -> `train_model` -> `extract_item_actions` -> action-blind train -> `crossfit_wpa` (5-fold) -> `score_wpa` -> `aggregate_wpa` -> `export_v2` (+build/draft/matchups) -> site.

Input format: **one JSON file per match** (`data/matches/<id>.json`, avg 161 KB on disk; keys include `players[]` with time series, `metadata`, `objectives`, `od_data`, `stratz`) plus `match_manifest.jsonl`. Intermediates are **CSV** (`snapshots.csv`, `wpa/minute_wp.csv`, `wpa/scored_actions.csv`), models are joblib. No sqlite, no parquet.

Where memory goes:

| Step | File:function | Blow-up | Evidence |
|---|---|---|---|
| export | `src/export_v2.py:load_matches` (L195) + `Data._flatten` | Every parsed match kept as a Python dict in a list (`out.append(m)`) for the whole run. ~0.14 MB/game after dropping keys, ~0.5 MB before. Then DataFrames `pg`, `buys` built from lists of dict/tuples. | docs/retrain-111k.md: 111k games = ~15 GB |
| snapshots | `src/build_snapshots.py:build_match_rows` (L524) | Each row is a dict of ~500 columns; original `build` kept all (1.9 GB per 1k games). `pipeline/build_snapshots_stream.py` already streams per game and is byte-identical, so the CPU cost (python dict-per-column, `latest_at_or_before` lookups per player per minute) is the remaining issue, single core. | file docstring |
| train | `src/crossfit_wpa.py:load_snapshots` (L84) / `train_fold` (L143) | Whole snapshots table in one DataFrame (float32 already): ~4.5M rows x ~500 cols = ~9 GB; then `fit` + mirrored copy (`pd.concat` doubles), then dense float32 `x_fit` (`transform_float32`) another copy per fold. Needed 32 GB and `--fit-minute-step 2`. | docs/retrain-111k.md |
| export CSV read | `export_v2.py:Data.__init__` `pd.read_csv(minute_wp.csv)` + `scored_actions.csv` | whole-file reads, moderate (minute_wp ~ rows x few cols). | |

Estimates for 111k games: ~41 snapshot rows/game (16,234 games = 660,631 rows) -> ~4.5M rows; for the **258k accepted** games on the Pi that is ~10.6M rows. At ~500 float32 columns that is ~21 GB dense. A LightGBM binned dataset (uint8) is ~500 B/row = ~5 GB for 10.6M rows: this is the only form that can fit <= 6 GB, so the trainer must never hold a dense float table.

## 3. Pi data (read-only recon)

- `/srv/dotawpa` = 40 GB used of 916 GB (`/dev/sda1`). Pi RAM 904 MB total (so never process there).
- `data/matches/`: **228,910 JSON files, 35 GB** (avg 161 KB). `data/stratz/raw/`: 5.0 GB (`<id>.json.gz`, raw STRATZ). `match_manifest.jsonl`: 271,673 lines (73 MB), **258,831 accepted**, 270,551 on patch 61 (the whole manifest), source stratz 232,621. `constants/` 2.1 MB. `logs/` 4.4 MB. Updated live (last write 2026-12-22 01:20).
- No sqlite DB (sqlite3 not even installed there). Format: JSON per match + JSONL manifest.
- This server: **no BortyDota data anywhere** (searched /srv/immich/borty-work, ~/projects-src, ~): only deploy files in worktrees. The retrain-111k PR says the PC had a one-off copy.

## 4. Python baseline

NOT measured: no local data. Proposed pull (read-only on the Pi, one tar stream, nothing written there; the pattern is already in pipeline/README.md):
```
mkdir -p /srv/immich/borty-work/dota-data/{matches,constants}
ssh bortypi 'cd /srv/dotawpa/data && ls matches | head -3000 | sed "s|^|matches/|" | tar cf - -T - constants' | tar xf - -C /srv/immich/borty-work/dota-data
```
Size 3,000 games ~ 480 MB. Then:
```
DATA_DIR=/srv/immich/borty-work/dota-data /usr/bin/time -v python pipeline/build_snapshots_stream.py ...   # snapshots: RSS + wall
/usr/bin/time -v python src/crossfit_wpa.py ...                                                           # crossfit on 3k
```
Extrapolate per-game: build (streaming) should be flat; export_v2 ~0.14 MB/game x 258k = ~36 GB (so even the 15 GB figure for 111k scales to ~35 GB for all games); crossfit ~0.3 MB/game of float32 table before copies.
Full data copy (35 GB) is NOT needed: stream from the Pi per file, or pull only the ~258k accepted ones in slices, and keep only the compact intermediate (below) on this server.

## 5. Port plan (RAM targets)

Principle: stream match JSON one game at a time, never hold more than one game or one fold chunk; write compact binary/CSV intermediates; keep LightGBM (C++) for fitting but feed it a binned on-disk Dataset.

| # | Step | Port | RAM target | Verify with rust-anything |
|---|---|---|---|---|
| 1 | **Snapshots** `src/build_snapshots.py:build_match_rows` + `pipeline/build_snapshots_stream.py` | Rust crate: parse one match with serde_json (or simd-json), emit rows straight to CSV/Arrow IPC/float32 binary chunks, parallel over files with rayon (4 cores, bounded by 4 in-flight games). Keep column order from `fieldnames()`. | < 0.5 GB flat (4 games x ~1-2 MB working set + writer buffers) | Unit path: `bridge` `build_match_rows`, `record --inputs` with real match files + `--from-tests`; `diff` cell by cell, `--float-tolerance 1e-9`. Whole-output check: byte-compare CSV vs `build_snapshots_stream.py` on 3k games. |
| 2 | **Export flatten** `src/export_v2.py:load_matches` + `Data._flatten` (pg/buys frames) | Rust streaming pass that reads each match, applies UNUSED_* drop + window filter, emits two compact tables (`pg`, `buys`, ~100 B per buy) as Arrow/CSV. Python `export_v2` then loads only those (7.1M buys x ~80 B = ~0.6 GB at 111k; ~1.3 GB at 258k). The pandas aggregation/ranking stays Python at first. | < 0.5 GB stream; Python aggregate stage ~2-3 GB at 258k | `app record/replay` of `export_v2.py main` on 3k games: compare `stats/*.json` output files (existing test: `tests/test_export_v2.py`). Hash-order risk: sort before output. |
| 3 | **Training data + crossfit** `src/crossfit_wpa.py:load_snapshots/train_fold/transform_float32` + `src/train_model.py` preprocessing (hero bag, `mirrored_training_frame`, `thin_fit_rows`) | Rust does feature encoding (bag-of-heroes, item one-hot, mirroring, fold assignment, every-Nth-minute thinning) and writes a **LightGBM binary dataset / libsvm-free chunk files** on disk; Python (or the `lightgbm` C API via a Rust crate) trains with `two_round=true`/`Dataset(path)` so the binned matrix (uint8, ~5 GB at 10.6M rows x 500) is the only big object; use `fit-minute-step 2`, `max_bin 63` and feature drop of the 256 vision columns (docs/OPTIMISATION.md sec 2) to reach ~2-3 GB. Predictions streamed per fold to CSV. | <= 6 GB hard (binned data 2-3 GB + 300-tree model + 250k-row predict chunks) | These take ndarray/DataFrame: no unit recording. Compare OUTPUT: fold predictions CSV vs Python on 3k games (log loss within 1e-4, corr > 0.999); features compared before the model. |

Order: 1 -> 2 -> 3. Step 1 first because it is the cleanest `rust-anything` fit (plain dict in, list of dicts out), the biggest CPU cost, and its output feeds everything. Step 3 last because it carries the real RAM problem and has no unit verification.

## 6. Three hot paths to port first

1. `src/build_snapshots.py:build_match_rows` (+ `player_columns`, `build_vision_state`, `inventory_features`): per-game dict-of-500-columns, single core, ran at ~1.9 GB/1k games before streaming.
2. `src/export_v2.py:load_matches` / `Data._flatten`: keeps every match dict alive (15 GB at 111k, ~35 GB at all games).
3. `src/crossfit_wpa.py:load_snapshots` + `train_fold` (`transform_float32`, `mirrored_training_frame`): dense float tables and copies, 32 GB at 111k.

## 7. Risks

- Byte/float identity: Python csv/`repr` float formatting vs Rust; JSON key order; `None` vs empty cell; rounding in `np.round(p, 5)`. Plan: compare with tolerance, not bytes, except snapshot CSV where we aim for byte-identical.
- Hash iteration order (18 sites in export_v2): outputs tied-neutral order differ run to run already (known follow-up); sort in the port.
- LightGBM determinism: a Rust-fed dataset can bin differently from the pandas path (sampled `bin_construct_sample_cnt`), so predictions will differ slightly; accept via metrics (log loss, AUC, item dW5 corr >= 0.985 as in the 111k retrain), not equality.
- Accuracy of the claim "6 GB": only the binned-dataset route reaches it; sklearn preprocessors and joblib models cannot be loaded from Rust. Score step must still run in Python/LightGBM or use `lightgbm` C API.
- Time: JSON parse of 35 GB from a Pi over network/SSH; do not stream it live every run. Keep a local compact snapshots/feature store and only process new games (manifest has `fetched_at`).
- rust-anything cannot record numpy/DataFrame functions; stage 3 verify is output-based.
- Disk: this server /srv/immich has limited space; check `df` before pulling data. Raw matches should be streamed and discarded.
- Memory for building Rust here: heavy jobs one at a time via `~/overnight/bin/heavy`.

## Appendix: `rust-anything analyze` output (python, src/ + pipeline/, gui.py excluded)

## Rust migration plan: BortyDota-rust-port (Python)

1 package, 36 source files (10149 lines), 62 test files, 0 UI files, grouped into 26 units.

> Planned: what `--package` and `--include` chose. Left out: files `--include` does not match: 25 files (`dashboard/`, `launch.py`, `site/`, `site/herobuild/`, `site/mock/`); files `--exclude` matches: 1 file (`src/gui.py`). `--package`, `--include` and `--exclude` choose what is planned.

| Ready | Caution | Blocked | Keep in source language |
| ---: | ---: | ---: | ---: |
| 19 | 7 | 0 | 0 |

> 1 file had parse errors: units that hold one have partial results, and are marked caution unless they were already blocked or kept.

### Start here

Check runtime dependencies and side effects before porting. Priority combines readiness, loops, tests and size. Test counts show direct runtime imports.

| # | Unit | Status | Next step | Lines | Priority | Readiness | Tests | Bridge | Main risks |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 1 | `src/core_items.py` | ready | record | 66 | 76 | 100 | 1 | PyO3 | Dynamic typing (1); Number semantics (3); Exceptions (1) |
| 2 | `src/scored_fill.py` | ready | record | 42 | 75 | 100 | 1 | PyO3 | Dynamic typing (1); Number semantics (4) |
| 3 | `src/match_filters.py` | ready | record | 92 | 73 | 91 | 2 | PyO3 | Dynamic typing (6); Exceptions (3); Number semantics (1) |
| 4 | `src/export_matchups.py` | ready | review | 90 | 93 | 100 | 1 | PyO3 | Division and modulo (1); State outside the arguments (globals, environment) (1); Exceptions (1) |
| 5 | `src/aggregate_wpa.py` | ready | review | 312 | 79 | 88 | 1 | PyO3 | Hash iteration order (2); Division and modulo (1); State outside the arguments (globals, environment) (1) |
| 6 | `src/stratz_probe.py` | ready | review | 85 | 75 | 86 | 0 | PyO3 | String offsets and slicing (2); State outside the arguments (globals, environment) (2); Exceptions (2) |
| 7 | `src/stratz_source.py` | caution | review | 416 | 65 | 45 | 4 | PyO3 | String offsets and slicing (4); Hash iteration order (4); Dynamic typing (8) |
| 8 | `src/train_model.py` | caution | review | 719 | 31 | 19 | 0 | PyO3 | numpy array parameters (18); String offsets and slicing (7); Hash iteration order (4) |
| 9 | `src/fetch_matches.py` | caution | review | 1148 | 24 | 14 | 0 | PyO3 | Hash iteration order (7); String offsets and slicing (1); Dynamic typing (54) |
| 10 | `src/hero_encoding.py` | ready | review | 67 | 96 | 98 | 1 | PyO3 | String offsets and slicing (1); Class inheritance (1); Exceptions (1) |

#### `src/core_items.py`

66 lines in 1 file, full import wave 0, priority 76, readiness 100, bridge **PyO3**.

- Leaf: imports no other unit.
- 1 test file imports it directly.
- Dynamic typing x1: `src/core_items.py:86`
- Number semantics x3: `src/core_items.py:34`, `src/core_items.py:46`, `src/core_items.py:53`
- Exceptions x1: `src/core_items.py:47`

#### `src/scored_fill.py`

42 lines in 1 file, full import wave 0, priority 75, readiness 100, bridge **PyO3**.

- Leaf: imports no other unit.
- 1 test file imports it directly.
- Dynamic typing x1: `src/scored_fill.py:33`
- Number semantics x4: `src/scored_fill.py:30`, `src/scored_fill.py:46`, `src/scored_fill.py:48`

#### `src/match_filters.py`

92 lines in 1 file, full import wave 0, priority 73, readiness 91, bridge **PyO3**.

- Leaf: imports no other unit.
- 2 test files import it directly.
- Dynamic typing x6: `src/match_filters.py:33`, `src/match_filters.py:34`, `src/match_filters.py:35`
- Exceptions x3: `src/match_filters.py:49`, `src/match_filters.py:51`, `src/match_filters.py:94`
- Number semantics x1: `src/match_filters.py:27`

#### `src/export_matchups.py`

90 lines in 1 file, full import wave 0, priority 93, readiness 100, bridge **PyO3**.

- Leaf: imports no other unit.
- 1 test file imports it directly.
- Division and modulo x1: `src/export_matchups.py:103`
- State outside the arguments (globals, environment) x1: `src/export_matchups.py:32`
- Exceptions x1: `src/export_matchups.py:108`
- Number semantics x1: `src/export_matchups.py:68`
- Clock and random numbers x1: `src/export_matchups.py:71`

#### `src/aggregate_wpa.py`

312 lines in 1 file, full import wave 0, priority 79, readiness 88, bridge **PyO3**.

- Leaf: imports no other unit.
- 1 test file imports it directly.
- Hash iteration order x2: `src/aggregate_wpa.py:205`, `src/aggregate_wpa.py:220`
- Division and modulo x1: `src/aggregate_wpa.py:24`
- State outside the arguments (globals, environment) x1: `src/aggregate_wpa.py:17`
- Exceptions x3: `src/aggregate_wpa.py:222`, `src/aggregate_wpa.py:224`, `src/aggregate_wpa.py:341`
- Number semantics x2: `src/aggregate_wpa.py:46`, `src/aggregate_wpa.py:55`
- Clock and random numbers x1: `src/aggregate_wpa.py:271`

### Why these picks, and what is left to decide

- `src/core_items.py`: Pick 1 of 10: priority 76, readiness 100, 66 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Within 1 priority points of `src/scored_fill.py`: the scores do not tell them apart. Ask which the user needs first.
  - 1 of 6 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
- `src/scored_fill.py`: Pick 2 of 10: priority 75, readiness 100, 42 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Within 2 priority points of `src/match_filters.py`: the scores do not tell them apart. Ask which the user needs first.
- `src/match_filters.py`: Pick 3 of 10: priority 73, readiness 91, 92 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - 1 of 8 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
- `src/export_matchups.py`: Pick 4 of 10: priority 93, readiness 100, 90 lines, status ready. Runtime wave 0. Review the flagged boundaries before recording.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Check for time or randomness on this path. Pin those inputs before recording.
  - 1 of 4 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
  - Look at `src/export_matchups.py:32`, `src/export_matchups.py:71`.
- `src/aggregate_wpa.py`: Pick 5 of 10: priority 79, readiness 88, 312 lines, status ready. Runtime wave 0. Review the flagged boundaries before recording.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Check for time or randomness on this path. Pin those inputs before recording.
  - 7 of 10 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
  - Look at `src/aggregate_wpa.py:17`, `src/aggregate_wpa.py:271`, `src/aggregate_wpa.py:205`, `src/aggregate_wpa.py:220`.
- `src/stratz_probe.py`: Pick 6 of 10: priority 75, readiness 86, 85 lines, status ready. Runtime wave 0. Review the flagged boundaries before recording.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Capture and compare stdout. Check constructor output separately from class replay.
  - No Rust crate is known for `dotenv`: find one, or port it first.
  - 1 of 3 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
  - Look at `src/stratz_probe.py:27`, `src/stratz_probe.py:35`, `src/stratz_probe.py:41`, `src/stratz_probe.py:44`.
- `src/stratz_source.py`: Pick 7 of 10: priority 65, readiness 45, 416 lines, status caution. Runtime wave 0. Review the flagged boundaries before recording.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Check for time or randomness on this path. Pin those inputs before recording.
  - No Rust crate is known for `dotenv`: find one, or port it first.
  - 4 of 12 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
  - Look at `src/stratz_source.py:50`, `src/stratz_source.py:138`, `src/stratz_source.py:376`, `src/stratz_source.py:377`, `src/stratz_source.py:385`.
- `src/train_model.py`: Pick 8 of 10: priority 31, readiness 19, 719 lines, status caution. Runtime wave 0. Review the flagged boundaries before recording.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Check for time or randomness on this path. Pin those inputs before recording.
  - Capture and compare stdout. Check constructor output separately from class replay.
  - No Rust crate is known for `joblib`, `lightgbm`: find one, or port them first.
  - 2 of 19 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
  - Look at `src/train_model.py:29`, `src/train_model.py:109`, `src/train_model.py:297`, `src/train_model.py:269`, `src/train_model.py:275`.
- `src/fetch_matches.py`: Pick 9 of 10: priority 24, readiness 14, 1148 lines, status caution. Runtime wave 0. Review the flagged boundaries before recording.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Check for time or randomness on this path. Pin those inputs before recording.
  - Capture and compare stdout. Check constructor output separately from class replay.
  - No Rust crate is known for `dotenv`: find one, or port it first.
  - 10 of 25 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
  - Look at `src/fetch_matches.py:31`, `src/fetch_matches.py:219`, `src/fetch_matches.py:650`, `src/fetch_matches.py:48`, `src/fetch_matches.py:49`.
- `src/hero_encoding.py`: Pick 10 of 10: priority 96, readiness 98, 67 lines, status ready. Runtime wave 1. Check `src/train_model.py` first. Review the flagged boundaries before recording.
  - Runtime dependency `src/train_model.py`. Verify the external package boundary before choosing a Rust replacement.
  - Runtime dependency `src/train_model.py`. Check for shared state on this path. Compare repeated calls and a fresh run.
  - Runtime dependency `src/train_model.py`. Check for time or randomness on this path. Pin those inputs before recording.
  - Runtime dependency `src/train_model.py`. Capture and compare stdout. Check constructor output separately from class replay.
  - 1 of 3 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
  - Look at `src/train_model.py:29`, `src/train_model.py:109`, `src/train_model.py:297`, `src/hero_encoding.py:72`.
- `pipeline/`: Defer this unit until the checks below are resolved. Runtime wave 5. Check `src/build_snapshots.py`, `src/collect_matches.py`, `src/crossfit_wpa.py`, `src/export_v2.py` and 5 more first.
  - `check` is defined twice. Rename one export. If they are in separate files, you can bridge a file alone.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Check for time or randomness on this path. Pin those inputs before recording.
  - Runtime dependency `src/build_snapshots.py`. Compare arguments after each call as well as the return value.
  - Capture and compare stdout. Check constructor output separately from class replay.
  - Imports it could not follow (aliases or virtual modules), so its dependencies may be incomplete: `herobuild.data` in `pipeline/export_new_hero.py`.
  - No Rust crate is known for `joblib`: find one, or port it first.
  - 25 of 71 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
  - Look at `pipeline/calibration_check.py:35`, `pipeline/pull_health.py:26`, `pipeline/gzip_stratz_raw.py:25`, `pipeline/export_new_hero.py:94`, `src/build_snapshots.py:388`.

### Order by package

The full import wave includes type-only dependencies. Use the runtime plan under Start here for port order.

#### 1. root (`.`, portable, 62 test files)

| Full import wave | Unit | Status | Lines | Readiness | Bridge | Main risks |
| ---: | --- | --- | ---: | ---: | --- | --- |
| 0 | `src/core_items.py` | ready | 66 | 100 | PyO3 | Dynamic typing (1); Number semantics (3) |
| 0 | `src/export_matchups.py` | ready | 90 | 100 | PyO3 | Division and modulo (1); State outside the arguments (globals, environment) (1) |
| 0 | `src/scored_fill.py` | ready | 42 | 100 | PyO3 | Dynamic typing (1); Number semantics (4) |
| 0 | `src/match_filters.py` | ready | 92 | 91 | PyO3 | Dynamic typing (6); Exceptions (3) |
| 0 | `src/aggregate_wpa.py` | ready | 312 | 88 | PyO3 | Hash iteration order (2); Division and modulo (1) |
| 0 | `src/stratz_probe.py` | ready | 85 | 86 | PyO3 | String offsets and slicing (2); State outside the arguments (globals, environment) (2) |
| 0 | `src/stratz_source.py` | caution | 416 | 45 | PyO3 | String offsets and slicing (4); Hash iteration order (4) |
| 0 | `src/train_model.py` | caution | 719 | 19 | PyO3 | numpy array parameters (18); String offsets and slicing (7) |
| 0 | `src/fetch_matches.py` | caution | 1148 | 14 | PyO3 | Hash iteration order (7); String offsets and slicing (1) |
| 1 | `src/hero_encoding.py` | ready | 67 | 98 | PyO3 | String offsets and slicing (1); Class inheritance (1) |
| 1 | `src/export_draft.py` | ready | 121 | 97 | PyO3 | Hash iteration order (1); Division and modulo (1) |
| 1 | `src/wpa_breakdown.py` | ready | 117 | 96 | PyO3 | Dynamic typing (1); Integer width and overflow (1) |
| 1 | `src/pull_report.py` | ready | 99 | 85 | PyO3 | String offsets and slicing (2); Hash iteration order (1) |
| 1 | `src/audit_model.py` | ready | 214 | 74 | PyO3 | Hash iteration order (3); String offsets and slicing (1) |
| 1 | `src/proof_pack.py` | ready | 146 | 66 | PyO3 | String offsets and slicing (2); Hash iteration order (2) |
| 1 | `src/build_snapshots.py` | caution | 647 | 46 | PyO3 | Hash iteration order (4); String offsets and slicing (1) |
| 1 | `src/collect_matches.py` | caution | 1074 | 12 | PyO3 | String offsets and slicing (15); Hash iteration order (9) |
| 2 | `src/export_build.py` | ready | 171 | 88 | PyO3 | String offsets and slicing (2); Hash iteration order (1) |
| 2 | `src/extract_item_actions.py` | ready | 533 | 65 | PyO3 | Hash iteration order (3); Dynamic typing (25) |
| 2 | `src/export_v2.py` | caution | 1022 | 14 | PyO3 | Hash iteration order (18); String offsets and slicing (13) |
| 3 | `src/extract_all_purchases.py` | ready | 157 | 87 | PyO3 | Hash iteration order (1); Dynamic typing (5) |
| 3 | `src/score_wpa.py` | ready | 362 | 62 | PyO3 | Hash iteration order (5); String offsets and slicing (2) |
| 4 | `src/audit_wpa.py` | ready | 406 | 65 | PyO3 | Hash iteration order (2); String offsets and slicing (1) |
| 4 | `src/compare_sources.py` | ready | 205 | 60 | PyO3 | String offsets and slicing (8); Hash iteration order (2) |
| 4 | `src/crossfit_wpa.py` | ready | 273 | 58 | PyO3 | String offsets and slicing (6); Hash iteration order (2) |
| 5 | `pipeline/` | caution | 1565 | 0 | PyO3 | String offsets and slicing (13); Hash iteration order (9) |

### PyPI dependencies

| Package | Units | Rust | Fit | Note |
| --- | ---: | --- | --- | --- |
| `joblib` | 6 | ? | unknown |  |
| `dotenv` | 4 | ? | unknown |  |
| `lightgbm` | 3 | ? | unknown |  |
| `pandas` | 17 | polars | partial | Different API; port by behavior, not by call. |
| `numpy` | 15 | ndarray | partial | Broadcasting and dtype rules differ; check numerics. |
| `sklearn` | 4 | linfa | partial | estimators have to be retrained or the model loaded |
| `requests` | 6 | reqwest | good |  |

### Risk guide

- **String offsets and slicing** (High): Rust slices strings at UTF-8 byte offsets that fall on character boundaries. Convert offsets from the source's indexing units as needed and test with non-ASCII text.
- **Regex features the `regex` crate lacks** (High): Lookaround, backreferences and the `y` flag are not in the `regex` crate. Use `fancy-regex` for those patterns, or rewrite them, and test them on non-ASCII text: `\w`, `\b` and case-insensitive matching differ between engines even where a pattern compiles. JS `/i` without `u` never matches a non-ASCII letter to an ASCII one, Rust `(?i)` does (`ſ` matches `s`, the Kelvin sign `K` matches `k`): write `(?i-u)` or compare with `eq_ignore_ascii_case`.
- **Dynamic typing** (Medium): Values whose shape is checked at runtime need an explicit Rust enum or `serde_json::Value`.
- **Exceptions** (Low): Represent source exceptions with `Result`. Preserve the original exception type and message when errors cross the bridge.
- **Generators** (Medium): Lazy generators become iterators, or return a collected Vec across the bridge.
- **Class inheritance** (Medium): Class hierarchies become traits plus composition; `instanceof` checks become enums.
- **Number semantics** (Low): Python ints have no width: `&`, `|`, `^` and `>>` work on any size and read a negative number as two's complement with endless sign bits (`(1 << 70) | 1` is exact). A Rust integer has a fixed width: pick `i64`, `i128` or a bignum crate deliberately, and test negative values and values past 64 bits.
- **Integer width and overflow** (Medium): Python ints never overflow; C, Go and Java ints wrap or are undefined on overflow. Pick i64, i128 or a bignum crate deliberately, and use wrapping_* where the source wraps.
- **Division and modulo** (Medium): Python integer `//` and `%` floor toward negative infinity and the remainder takes the sign of the divisor. Rust `/` and `%` truncate. `div_euclid` and `rem_euclid` equal the floor forms only for a positive divisor (`7.div_euclid(-2)` is -3, Python's `7 // -2` is -4): write `q = a / b; if a % b != 0 && (a < 0) != (b < 0) { q - 1 }` and `r = a % b; if r != 0 && (r < 0) != (b < 0) { r + b }`, and record negative divisors. Floats floor too, but the formulas are for ints: `1.0 // 0.1` is 9.0 where `(1.0 / 0.1).floor()` is 10. A zero divisor raises ZeroDivisionError for ints and floats, where Rust panics for ints and gives an infinity or NaN for floats. Ints never overflow in Python, but `i64::MIN / -1` and `i64::MIN % -1` panic in Rust: use `checked_div` for the first and `wrapping_rem` for the second, whose answer is 0.
- **Hash iteration order** (High): Set and map iteration order comes from the source language's hash function. A port cannot reproduce it: sort before output, or make the order part of the contract.
- **numpy array parameters** (High): `record` passes JSON values, never numpy arrays, so a function that takes `np.ndarray` gets no valid cases on the unit path. Record the app instead (`app record`, `app replay`), or port the function together with a caller that takes and returns plain lists.
- **Clock and random numbers** (Low): Results that depend on the time or on random numbers differ on every run, so a plain recording cannot pin them down. Record with `record --pin-clock` (TS/JS with the napi bridge, Python): `Date.now()`, `new Date()` and `Math.random` (`time.time`, `datetime.now` and `random`) then return fixed values during record, diff and gate, and the port reads the same ones from `src/port/pinned.rs` (`now_ms()`, `random()`, a documented mulberry32). Or pass the time and the seed in as parameters.
- **State outside the arguments (globals, environment)** (Medium): A function that reads or changes a module, package or global variable, or reads the environment, does not depend on its arguments alone: a port owns a second copy of the variable (other code of the source module no longer sees its changes) and a recording holds this machine's value. `bridge` keeps such an export in the source language; port it together with the state, or pass the state in as a parameter.
