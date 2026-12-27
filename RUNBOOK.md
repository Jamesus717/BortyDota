# RUNBOOK: full 228k retrain (stages 1-3 and state rows done 26 Dec 2026)

Stages 1-4 run on the server (8 GB, the data is there); the stage 5 export can fall back to Kirbyon. All paths are server paths; set once, stay in the repo root. Run one stage at a time; each is resumable by re-running it.
Every stage reads the matches straight from the chunks (no unpacking). Stages 1, 3, 4 and 5 stop with an error and leave no output if `list.txt` is missing from the chunk folder, a listed game is in no chunk, or a chunk cannot be read. Disk for `$DATA_DIR`: about 50 GB if every file is kept (extrapolated); the server has ~35 GB, so use the script below.
Server: wrap each command in `~/overnight/bin/heavy systemd-run --user --scope -p MemoryMax=5G -p CPUQuota=300% <cmd>` and check `free -m` first (need >= 5 GB available; stop Immich-heavy jobs).

```bash
source ~/overnight/env.sh                      # cargo (server only)
export DATA=/srv/immich/borty-work/dota-data   # chunks in $DATA/full, constants in $DATA/slice3k/constants
export DATA_DIR=$DATA/run                      # src/*.py read DATA_DIR
PY=/srv/immich/borty-work/j3a-venv/bin/python
cd ~/projects-src/BortyDota && git checkout main && git pull --ff-only
cargo build --release -j 2 --manifest-path rust/Cargo.toml
mkdir -p $DATA_DIR/{wpa,model,constants} && cp $DATA/slice3k/constants/* $DATA_DIR/constants/   # use a fresh Pi constants copy if patch changed
```

## One command (borty-server)
`scripts/full_run.sh` runs the stages below, wraps itself in `heavy` and the memory cap, and resumes after a stop or kill. Log: `$DATA/run*/run.log`, step times and peak RSS: `timing.txt`.
```bash
scripts/full_run.sh --slice 3000         # rehearsal: every stage on 3k games, ~5 min
scripts/full_run.sh --full               # all games: stages 1-3 and state rows, then stops
scripts/full_run.sh --full --hq-retrain  # HQ only, after judging the win model: cross-fit, export, output check
```
`--full` first checks disk, available RAM (3 GB; 5 GB with `--hq-retrain`, plus 3 GB free swap), inputs and game count. It needs disk for the peak of what that mode writes plus 3 GiB margin, counted as free plus what the run folder already holds: 11.4 GiB for `--full` (8.4 on disk: the first four rows of the table) and 18.7 GiB with `--hq-retrain` (15.7, at the end of the cross-fit: those four, plus the scored rows twice, as sorted part files (PR #278) and as the merged file, plus minute probabilities). These are estimates for all core buys (8.4M). The snapshot rows go straight from the builder into the matrix through a pipe, so `snapshots.csv` is never written (rerun stage 1 before check 6.1), and `state_rows` is compressed and deleted after the cross-fit. Snapshots and matrix are one step: stopped there, a re-run builds both again; stopped anywhere else, it restarts at the step that did not finish. A run directory is tied to the code it started with: after a change in `rust/`, `src/`, `config/` or the script, move it away and start again.

| Full-run step | Time | Peak RAM | Disk written |
|---|---|---|---|
| snapshots + matrix | 13.7 min (measured) | 117 MB (measured) | 3.5 GiB (measured; compressed, the rows are piped, not written) |
| item actions | 5.0 min (measured) | 868 MB (measured) | 1.5 GiB (estimate, all buys) |
| state requests | 4.2 min (measured) | 1.5 GB (measured) | 0.1 GiB (estimate, all buys) |
| state rows | 7.5 min (measured) | 215 MB (measured) | 3.3 GiB (estimate, all buys; compressed, deleted after cross-fit) |
| cross-fit (HQ) | 3-6 h (guess) | ~3.7 GB fit; scoring unknown | 3.7 GiB, plus 3.5 GiB of part files while it merges (estimate) |
| aggregate (HQ) | 15-20 min (guess) | 1-4 GB (guess) | 0.6 GiB |
| flatten + pack (HQ) | 5 min | under 1 GB (guess) | 0.7 + 4.4 GiB (estimate) |
| export (HQ) | about 100 min (slice x 76), more if swapping; an older estimate said 30-40 min | estimate 4.1 GB | under 1 GiB |

Times, RAM and the matrix size were measured with first core buys only; the disk sizes marked estimate are scaled to all buys. Measured in the full run of 26 Dec (commit 91644a2, `timing.txt`, `du`): 228,887 games listed, all in the snapshot manifest; 228,791 used (96 have no accepted item action, cause not checked). Games date from 25 Nov to 21 Dec 2026. The matrix has 9,247,441 rows x 507 features, and there are 7,035,718 state rows. Preparation took about half an hour; the run folder was then about 5.6 GiB.

Still estimates: every HQ row. Times and disk there are the 3k slice of 24 Dec (cross-fit 160 s, aggregate 13 s, flatten 3 s, export 77 s) times 76, about 4-7 h in total. Cross-fit RAM comes from `docs/rust-port.md`. Export RAM is from synthetic 3k, 15k, 30k and 45k game runs on 26 Dec (178, 443, 689 and 903 MB peak): the line through them gives about 4.1 GB at 228,887 games, five times past the largest run. If the export fails on the server, take `kirbyon-export-inputs.tar` from the run folder to Kirbyon (stage 5).

**Next step:** judge the better win model (HQ only, section 6 and `pipeline/holdout_check.py`), then run `scripts/full_run.sh --full --hq-retrain`. It refuses to start without 5 GB available RAM, 3 GB free swap and 18.7 GiB of disk (free space plus what the run folder already holds). Do not change `rust/`, `src/`, `config/` or the script before it, or the finished stages cannot be reused.

## Rehearsal, 22 Dec: 3,000 real games from real chunks, 300 trees, capped at 3 GB / 200% CPU
| Stage | Wall | Peak RAM |
|---|---|---|
| cargo build (fresh) | 46 s | 286 MB |
| 1 snapshots | 4.9 s | 30 MB |
| 2 matrix | 5.4 s | 5 MB |
| 3 item actions (`actions`, measured later that day) | 2.1 s | 36 MB |
| 4 requests / state rows / cross-fit | 4.8 / 4.2 / 138 s | 184 / 30 / 1357 MB |
| 5 aggregate / flatten / export | 12 / 1.8 / 78 s | 133 / 27 / 205 MB |
| checks 6.1 / 6.2 / 6.3 / 6.4 / 6.5 | 2.2 / 41 / 1.2 / 0.3 / 34 s | 177 / 1273 / 133 / 16 / 257 MB |

Figures marked "measured" below are from the full run of 26 Dec; every other 228k figure is an estimate. There is no memory estimate for stage 4 scoring or aggregate.

## 1. Snapshots (Rust, straight from the chunks; `snapshots.csv` about 15 GiB, estimate; measured with stage 2: 13.7 min, 117 MB RAM)
```bash
rust/target/release/snapshots --chunks-dir $DATA/full --constants-dir $DATA_DIR/constants \
  --output $DATA_DIR/snapshots.csv --manifest $DATA_DIR/snapshot_manifest.jsonl --threads 2
```
The manifest's `path` is the name inside the chunk (`<id>.json`), not a file path: that is expected.

## 2. Compact matrix (measured: 3.5 GiB output; time and RAM are in stage 1)
```bash
rust/target/release/snap2mat --snapshots $DATA_DIR/snapshots.csv --out $DATA_DIR/matrix
```

## 3. Item actions (Rust, straight from the chunks; measured: 5.0 min, 868 MB RAM, 2,213,421 accepted actions)
```bash
rust/target/release/actions --chunks-dir $DATA/full --constants-dir $DATA_DIR/constants \
  --output $DATA_DIR/wpa/actions.csv --diagnostics $DATA_DIR/wpa/diagnostics.json
```
`source_path` in `actions.csv` is the name inside the chunk (`<id>.json`). The reference is `src/extract_item_actions.py`, which needs the JSON unpacked into a folder.

## 4. Cross-fit (5 folds, 300 trees, hero bag, thinned fit: ~3.7 GB at 228k, extrapolated; see docs/rust-port.md)
```bash
$PY src/state_rows.py --output $DATA_DIR/state_requests.txt   # the seconds each match needs, from actions.csv
rust/target/release/snapshots --requests $DATA_DIR/state_requests.txt --chunks-dir $DATA/full \
  --constants-dir $DATA_DIR/constants --output $DATA_DIR/state_rows --threads 2   # run by full_run.sh: 1.8 GiB compressed, 215 MB RAM (measured, first buys; all buys 3.3 GiB, estimate)
$PY src/crossfit_wpa.py --folds 5 --trees 300 --jobs 3 --fit-minute-step 2 --matrix $DATA_DIR/matrix --fast-scoring \
  --state-rows $DATA_DIR/state_rows \
  --constants-dir $DATA_DIR/constants \
  --minute-output $DATA_DIR/wpa/minute_wp.csv 2>&1 | tee $DATA_DIR/crossfit.log
```
`--fast-scoring` runs the model once per ~5k state rows instead of once per match (output byte-identical on the 3k slice, docs/rust-port.md). With `--state-rows` the rows come from Rust instead of single-core Python (also byte-identical on 3k). Scoring time at 228k is not measured.

## 5. Aggregate + export
```bash
$PY src/aggregate_wpa.py
rust/target/release/flatten --chunks-dir $DATA/full --constants-dir $DATA_DIR/constants \
  --wp $DATA_DIR/wpa/minute_wp.csv --out $DATA_DIR/tables
tar -C $DATA_DIR -cf $DATA/kirbyon-export-inputs.tar constants tables wpa/minute_wp.csv wpa/scored_actions.csv model/crossfit_metrics.json   # ~2 GB at 228k (extrapolated)
```
The export needs an estimated 4.1 GB at 228k, under the 5 GB cap. `--hq-retrain` runs it on the server. **If it fails there, run it on Kirbyon.** Fetch the tar over Tailscale into the folder above the repo, then from the repo root on an up-to-date main (not rehearsed on Kirbyon; keep the data outside the public repo):
```bash
mkdir ../retrain
tar -xf ../kirbyon-export-inputs.tar -C ../retrain
python src/export_v2.py --out ../retrain/export --data ../retrain --tables ../retrain/tables
```
To run the export on the server by hand, use the standard `MemoryMax=5G` wrap, which pushes any excess into swap (check `free -m` for at least 3 GB free swap). That is untested at full size and could be far slower than the estimate in the "One command" table:
```bash
$PY src/export_v2.py --out $DATA_DIR/export --data $DATA_DIR --tables $DATA_DIR/tables
```

## 6. After the run: retrain, exports, checks, swap (in this order)
**Settle this before step A.** The run folder of 26 Dec was made at `91644a2`, where stage 3 (`actions`) extracted only each player's **first** core item. The published stats were scored on **every** core purchase (about 4 buys per player, with `core_order`), so `after_retrain.sh` stops on that folder: a retrain on it would be hours lost. Since #276 stage 3 extracts every core purchase, but that changed the code id, so a current checkout refuses the old folder. The run has to be prepared again in a fresh folder: HQ's call.

**A. Retrain (HQ only, HQ also judges the win model).** Set the old run folder aside (rename, do not delete), then prepare and retrain from one pinned checkout of `main` on the big disk (the system disk is nearly full):
```bash
RETRAIN=/srv/immich/borty-work/wt/BortyDota-retrain
mv /srv/immich/borty-work/dota-data/run /srv/immich/borty-work/dota-data/run-91644a2
git fetch origin && git worktree add --lock --detach $RETRAIN origin/main
$RETRAIN/scripts/full_run.sh --full                 # preparation: about half an hour with first buys only, longer with all
$RETRAIN/scripts/full_run.sh --full --hq-retrain    # the retrain, after HQ has judged the win model
```
`--lock` keeps the hourly disk clean-up from removing the checkout. Do not commit, pull or check out anything in it until the retrain is done: a changed code id stops the run. The start check wants 5 GB of available RAM and 3 GB of free swap, so stop other heavy jobs first. Cross-fit is one step: if it is killed, all five folds start again.

It needs 18.7 GiB of disk (free space plus what the run folder already uses). **Do not delete the run folder or its `matrix/` before the exports (step C) are done**: draft, matchups and proof are made from the matrix.

**B. Checks on the model (all must pass; thresholds from docs/retrain-111k.md).** They need `DATA_DIR=/srv/immich/borty-work/dota-data/run` and `PY` as above.
Checks 2 and 3 need the live build's run folder, which is on Kirbyon. Copy its `wpa/minute_wp.csv`, `wpa/scored_actions.csv` and `model/crossfit_metrics.json` into the same subfolders here first (rehearsed only with stand-ins):
```bash
export LIVE=$DATA/live && mkdir -p $LIVE/{wpa,model}
```
1. **Calibration incl. early-game slope** (needs minute_wp.csv + snapshots.csv, chunked, small RAM):
   `$PY pipeline/calibration_check.py $DATA_DIR --out $DATA_DIR/calibration.json`. Rules: overall match-balanced slope in [0.9, 1.1]; minute 0-10 slope in [0.8, 1.2]; per-minute ECE minutes 0-10 each <= 5%; crossfit ECE(20) <= 3.0%.
2. **20% holdout vs current model**:
   `$PY pipeline/holdout_check.py --matrix $DATA_DIR/matrix --production-minutes $LIVE/wpa/minute_wp.csv --fit-minute-step 2 --trees 300 --jobs 3 --out $DATA_DIR/holdout.json --holdout-ids $DATA_DIR/holdout_ids.txt`
   Pass: new log loss <= production (bootstrap hi95 of new minus prod <= 0), AUC >= prod - 0.002, ECE <= prod + 0.5 pt. (`--matrix` matched the `--snapshots` metrics on 3k: 0:22 and 1.32 GB against 0:23 and 2.12 GB at 30 trees, docs/rust-port.md. Not run at 228k; fall back to `--snapshots $DATA_DIR/snapshots.csv` on Kirbyon if it fails.) It stops with an error if the live build shares no match with this run.
3. **Item sanity** vs the live build: `$PY pipeline/compare_runs.py $LIVE $DATA_DIR --min-buys 500 --out $DATA_DIR/compare.json`. Pass: Pearson of item dW5 >= 0.85 on items with 500+ buys in both, no item with |dW5| > 10 pts, no item beyond 3 SE.
4. **500+ buys** (where the export is; the Kirbyon one is `../retrain/export`, with `python` for `$PY`): count item files with >= 500 buys (`$PY -c "import json,sys; x=json.load(open(sys.argv[1]))['items']; print(sum(i['buys']>=500 for i in x), 'of', len(x))" $DATA_DIR/export/index.json`; `config/core_items.json` `grades.min_buys`; 111k build had 115 of 119 and the floor is not enforced: Borty's call). Run `$PY site/contract_check.py $DATA_DIR/export` (data contract) and confirm the largest hero file <= 150 KB (the export prints it).
5. Parity guard: `$PY -m pytest tests/test_rust_parity.py` and `cargo test -j 2 --release --manifest-path rust/Cargo.toml` stay green.

**C. Every stats file the site needs, one command,** from a current checkout (not the `91644a2` one), after `npm ci --prefix web`:
```bash
scripts/after_retrain.sh --out /srv/immich/borty-work/dota-data/new-stats --published PUBLISHED_STATS_FOLDER
```
`PUBLISHED_STATS_FOLDER` holds the stats that are live now (`site.json`, `draft.json`, ...; default `web/public/stats` of the checkout). `--dry-run` lists the steps. It checks that the retrain outputs are there and newer than the run, needs 5 GB free disk and 3 GB available RAM (estimates), makes `site.json` with build data, `draft.json`, `matchups.json`, `proof.json` (its STRATZ block is carried over from the old one) and `742a/all`, stops if they disagree on games or dates, then builds the site in a copy and runs `seo_audit`, pytest and the node tests on it. It writes only inside `--out`. After a stop, the same command goes on from the failed step; use a new `--out` if the retrain was run again. If only `test_home_leaves_out_the_skipped_items` fails, that depends on the numbers (Borty's call); `touch OUT/done/pytest` goes past it.

**D. Swap.** The last line of step C is the one command that swaps the stats in (the old folder is renamed, not deleted). To get `data/changes.json` ("what changed"), pass `DOTAWPA_PREVIOUS=OUT/previous` to every build until the next data.

Do not merge or publish from this runbook; the checks go in the PR for Borty.
