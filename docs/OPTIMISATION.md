# Ways to speed up the pipeline

Notes from a test run on 2026-10-13 (60 matches, Borty's PC).
Nothing here has been changed in `src/`. These are suggestions to pick from.

Biggest wins first. But read section 0 first: it's about correctness, not speed.

---

## 0. Check this first: a calibrator can flip predictions

- The per-10-minute calibrators are each a small logistic regression.
- If one of them gets a **negative slope**, it turns a high raw win % into a low one for that whole 10-minute window.
- `score_wpa.py` uses these per-10-minute calibrators whenever they exist.
- On the 60-match test, the **0–10 min calibrator slope was −0.54** (action-blind model) and −0.42 (main model).
- Effect: first-item buys (mostly before minute 10) got inverted win chances. Teams the model gave 80%+ won only 5% of the time.
- With 9 calibration matches that's just noise. But nothing in the code prevents it, and it would go unnoticed.
- **Check your models:** the dashboard's Model tab now shows "Calibration never flips predictions".
- **Fix idea:** in `fit_time_bucket_calibrators`, fall back to the global calibrator when a bucket's slope is ≤ 0 or the bucket has too few matches.

---

## 1. Getting matches (the slow part)

### The first run of the public source gets nothing
- `/publicMatches` lists the newest games first.
- Games under 2 hours old are deferred, so all 20 pages were deferred.
- Test result: **24 API calls, 0 matches.**
- The deferred IDs are saved and retried later, so repeated runs do catch up.
- **Fix:** start the scan from a match ID about 2 hours old, so the first page is already mature.

### The parsed source wastes 4 out of 5 calls
- `--source parsed`, 260 matches checked:
  - 49 accepted (19%)
  - 146 wrong lobby (not ranked)
  - 65 missing player metadata
- Each rejection costs a full detail request.

### The key isn't used unless you raise the limit
- The default is 60 requests a minute even with a key.
- Pass `--request-limit` (and maybe more `--workers`) when the key allows it.

### Waiting for parses blocks a worker
- An unparsed match is polled every 60 s for up to 5 minutes.
- That worker does nothing else meanwhile.
- **Idea:** queue the parse request and move on. Pick it up on the next run with the existing 2-hour retry.

---

## 2. Snapshot table

### CSV gets big and slow
- 60 matches → 1,996 rows × **532 columns** → 3.5 MB.
- 5,000 matches → about 200k rows → **about 350 MB of CSV**, read again by every train and audit run.
- **Fix:** save as Parquet (`df.to_parquet`, needs `pyarrow`). Usually 5–10× smaller, much faster to load, and it keeps column types.

### Building runs on one CPU core
- `build_snapshots.py` handles one match at a time.
- Matches don't depend on each other, so this splits easily across cores with `concurrent.futures.ProcessPoolExecutor`.
- For each minute, it re-sorts every player's inventory snapshots and every ward event. Sorting once per match would cut that work.

### 256 vision columns
- An 8×8 grid × observer/sentry × 2 teams.
- Most cells are zero in most rows.
- Worth checking LightGBM feature importance. A coarser grid (4×4) or totals per map area may predict just as well with far fewer columns.

---

## 3. Model

### Items are one-hot encoded per slot
- 10 players × (6 inventory + 3 backpack + 1 neutral) = 100 categorical columns.
- The same item in slot 0 and slot 3 counts as two different features.
- **Idea:** count each item per team instead ("Radiant has 2 BKBs"). It's position-independent and has fewer columns.
- Only affects the normal model. The action-blind model drops items anyway.

### Bagging is switched off
- `subsample=0.9` does nothing in LightGBM unless `subsample_freq` is also set (for example `subsample_freq=1`).

### The tree count is fixed
- 300 trees, with no early stopping.
- Early stopping on a held-out slice of the **training** matches would pick the count automatically. Keep the calibration set separate.

### The per-10-minute calibrator needs lots of data
- On the 60-match test it was much worse than the global calibrator (log loss 0.666 vs 0.330).
- On ~1,000 matches it may be fine. Worth checking on the real data.

---

## 4. For the dashboard

- `metrics.json` has no calibration-curve points.
- If `train_model.py` saved them (predicted vs actual win rate in 10–20 bins per model), the dashboard could show a calibration chart for the main model.
- Right now it draws one from the scored item purchases instead.
