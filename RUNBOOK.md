# RUNBOOK: full 228k retrain (planned for 26 Dec 2026)

Server (8 GB) or Kirbyon. All paths below use `DATA`; set once. Run one stage at a time; each is resumable by re-running it.
Server: wrap each command in `~/overnight/bin/heavy systemd-run --user --scope -p MemoryMax=5G -p CPUQuota=300% <cmd>` and check `free -m` first (need >= 5 GB available; stop Immich-heavy jobs).

```bash
source ~/overnight/env.sh                      # cargo (server only)
export DATA=/srv/immich/borty-work/dota-data   # chunks in $DATA/full, constants in $DATA/slice3k/constants
export DATA_DIR=$DATA/run                      # src/*.py read DATA_DIR
PY=/srv/immich/borty-work/j3a-venv/bin/python
cd /srv/immich/borty-work/wt/BortyDota-rust-port && git checkout rust/port   # or main once merged (step 4 --state-rows needs main)
cargo build --release -j 2 --manifest-path rust/Cargo.toml
mkdir -p $DATA_DIR/{wpa,model,matches} && cp -r $DATA/slice3k/constants $DATA_DIR/constants   # use a fresh Pi constants copy if patch changed
```

## 0. Extract match JSON (35 GB, needed by stages 4-6; ~10 min)
```bash
for c in $DATA/full/chunk-*.tar.zst; do tar --zstd -xf $c -C $DATA_DIR/matches; done
```

## 1. Snapshots (Rust, straight from the chunks, ~9 min, ~100 MB RAM, 16 GB output)
```bash
rust/target/release/snapshots --chunks-dir $DATA/full --constants-dir $DATA_DIR/constants \
  --output $DATA_DIR/snapshots.csv --manifest $DATA_DIR/snapshot_manifest.jsonl --threads 2
```

## 2. Compact matrix (~6 min, 5 MB RAM, ~19 GB output)
```bash
rust/target/release/snap2mat --snapshots $DATA_DIR/snapshots.csv --out $DATA_DIR/matrix
```

## 3. Item actions (Python, streaming)
```bash
$PY src/extract_item_actions.py --matches-dir $DATA_DIR/matches --constants-dir $DATA_DIR/constants
```

## 4. Cross-fit (5 folds, 300 trees, hero bag, thinned fit: ~3.7 GB predicted; see docs/rust-port.md)
```bash
$PY src/state_rows.py --output $DATA_DIR/state_requests.txt   # the seconds each match needs, from actions.csv
rust/target/release/snapshots --requests $DATA_DIR/state_requests.txt --chunks-dir $DATA/full \
  --constants-dir $DATA_DIR/constants --output $DATA_DIR/state_rows --threads 2   # ~11 GB (extrapolated)
$PY src/crossfit_wpa.py --folds 5 --trees 300 --jobs 3 --fit-minute-step 2 --matrix $DATA_DIR/matrix --fast-scoring \
  --state-rows $DATA_DIR/state_rows \
  --matches-dir $DATA_DIR/matches --constants-dir $DATA_DIR/constants \
  --minute-output $DATA_DIR/wpa/minute_wp.csv 2>&1 | tee $DATA_DIR/crossfit.log
```
`--fast-scoring` runs the model once per ~5k state rows instead of once per match (output byte-identical on the 3k slice, docs/rust-port.md). With `--state-rows` the rows come from Rust instead of single-core Python (also byte-identical on 3k). Scoring time at 228k is not measured.

## 5. Aggregate + export
```bash
$PY src/aggregate_wpa.py
rust/target/release/flatten --chunks-dir $DATA/full --constants-dir $DATA_DIR/constants \
  --wp $DATA_DIR/wpa/minute_wp.csv --out $DATA_DIR/tables          # run from the repo root (reads config/)
$PY src/export_v2.py --out $DATA_DIR/export --data $DATA_DIR --tables $DATA_DIR/tables   # ~6-6.5 GB RAM at 228k (extrapolated): run on Kirbyon, see below
```

The export needs ~6-6.5 GB at 228k (extrapolated, docs/rust-port.md): **run it on Kirbyon**. If Kirbyon is off, the server can try it with the standard `MemoryMax=5G` wrap, which pushes the excess into swap (check `free -m` for at least 3 GB free swap). That is untested at full size and could be far slower than the ~30-40 min estimate.

## 6. Checks after the run (all must pass; thresholds from docs/retrain-111k.md)
1. **Calibration incl. early-game slope** (needs minute_wp.csv + snapshots.csv, chunked, small RAM):
   `$PY pipeline/calibration_check.py $DATA_DIR --out $DATA_DIR/calibration.json`. Rules: overall match-balanced slope in [0.9, 1.1]; minute 0-10 slope in [0.8, 1.2]; per-minute ECE minutes 0-10 each <= 5%; crossfit ECE(20) <= 3.0%.
2. **20% holdout vs current model**:
   `$PY pipeline/holdout_check.py --matrix $DATA_DIR/matrix --production-minutes <live minute_wp.csv> --fit-minute-step 2 --trees 300 --jobs 3 --out $DATA_DIR/holdout.json --holdout-ids $DATA_DIR/holdout_ids.txt`
   Pass: new log loss <= production (bootstrap hi95 of new minus prod <= 0), AUC >= prod - 0.002, ECE <= prod + 0.5 pt. (The `--matrix` flag of holdout_check is untested at scale; fall back to `--snapshots` on Kirbyon if it fails.)
3. **Item sanity** vs the live build: `$PY pipeline/compare_runs.py <live run dir> $DATA_DIR --min-buys 500 --out $DATA_DIR/compare.json`. Pass: Pearson of item dW5 >= 0.85 on items with 500+ buys in both, no item with |dW5| > 10 pts, no item beyond 3 SE.
4. **500+ buys**: count item files with >= 500 buys in the export (`config/core_items.json` `grades.min_buys`; 111k build had 115 of 119 and the floor is not enforced: Borty's call). Run `python site/contract_check.py` (data contract) and confirm the largest hero file <= 150 KB.
5. Parity guard: `pytest tests/test_rust_parity.py` and `cargo test --release --manifest-path rust/Cargo.toml` stay green.

Do not merge or publish from this runbook; the checks go in the PR for Borty.
