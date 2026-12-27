"""Cross-fitted first-core-item WPA: every match scored out of sample.

score_wpa.py scores only the frozen test split (about 15% of matches), so most
purchases never get a dW. Cross-fitting uses all of them:

1. Split the matches into K folds (round-robin in time order).
2. For each fold, train the action-blind model on the other K-1 folds (the
   newest 15% of those calibrate it), exactly as train_model.py does.
3. Score that fold's purchases with that model, which never saw them.

Every scored purchase is still out of sample, and there are about 6x more.
Output goes to the same files score_wpa.py writes, so aggregate_wpa.py and
the dashboard work unchanged:

    data/wpa/scored_actions.csv
    data/wpa/scoring_diagnostics.json
    data/model/crossfit_metrics.json   (win % accuracy pooled over all folds)

    python src/crossfit_wpa.py              # 5 folds, 300 trees
    python src/crossfit_wpa.py --folds 5 --trees 300
    python src/crossfit_wpa.py --hero-encoding slot   # per-slot heroes (original prototype)

The draft goes in as a hero bag by default (see hero_encoding.py).

Purchases are never all in memory: actions.csv is read in chunks and split into
small files of whole matches per fold, each scored file is written sorted, and
the sorted parts are merged into scored_actions.csv. The working files sit next
to --output and are removed afterwards; those of a killed run are removed by the
next run for the same --output (not on Windows).
"""

from __future__ import annotations

import os
import argparse
import array
import csv
import heapq
import json
import pickle
import re
import shutil
import tempfile
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from operator import itemgetter
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier

if os.name != "nt":
    import fcntl

from matrix_store import MatrixStore, fit_binned, predict_raw
from hero_encoding import build_bag_preprocessor
from extract_item_actions import load_target_constants, read_json
from score_wpa import (
    DEFAULT_ACTIONS,
    DEFAULT_DIAGNOSTICS,
    DEFAULT_OUTPUT,
    SCORED_FIELDS,
    calibrated_probabilities,
    load_actions,
    score_match_actions,
    score_matches_batched,
    write_scored_actions,
)
from state_rows import StateRows
from train_model import (
    TIME_BUCKET_SECONDS,
    action_identity_columns,
    build_preprocessor,
    fit_sigmoid_calibrator,
    fit_time_bucket_calibrators,
    metric_breakdown_by_minute,
    MIRROR_VERSION,
    mirrored_training_frame,
    remove_ability_features,
    sample_weights,
    score_predictions,
)

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_SNAPSHOTS = DATA_DIR / "snapshots.csv"
DEFAULT_MATCHES_DIR = DATA_DIR / "matches"
DEFAULT_CONSTANTS_DIR = DATA_DIR / "constants"
DEFAULT_METRICS = DATA_DIR / "model" / "crossfit_metrics.json"
TARGET = "radiant_win"


def progress(pct: float, message: str) -> None:
    print(f"TRAIN_PROGRESS {int(pct)} {message}", flush=True)


# Kept at full precision: ids and timestamps (> 2**24, not exact in float32)
# and the columns code treats as integers (target, time buckets).
KEEP_DTYPE = {"match_id", "match_start_time", "snapshot_time", TARGET, "patch",
              "match_duration"}
CHUNK_ROWS = 200_000


def load_snapshots(path: Path) -> pd.DataFrame:
    """Read snapshots.csv in chunks, drop the ability columns, and store every
    other numeric column as float32.

    At 30k games the table is ~1.35M rows x ~500 columns. As int64/float64 the
    fold training made several 5+ GB copies and ran out of memory. float32
    halves every copy; all feature values here are integers below 2**24 (exact
    in float32) or small decimals, and LightGBM bins features to 255 buckets
    anyway, so the model is effectively unchanged."""
    parts = []
    for chunk in pd.read_csv(path, chunksize=CHUNK_ROWS, low_memory=False):
        chunk, _ = remove_ability_features(chunk)
        cast = {c: "float32" for c in chunk.select_dtypes("number").columns
                if c not in KEEP_DTYPE}
        parts.append(chunk.astype(cast))
    frame = pd.concat(parts, ignore_index=True)
    del parts
    return frame


def assign_folds(frame: pd.DataFrame, folds: int) -> dict[int, int]:
    """Round-robin over matches in time order, so every fold spans the patch."""
    order = (frame[["match_id", "match_start_time"]].drop_duplicates("match_id")
             .sort_values(["match_start_time", "match_id"]))
    return {int(m): i % folds for i, m in enumerate(order["match_id"])}


def thin_fit_rows(frame: pd.DataFrame, step: int) -> pd.DataFrame:
    """Keep every `step`-th snapshot minute of each game (step 1 = all rows).

    The phase is shifted by match id, so across games every minute is still
    covered. sample_weights() weights each game equally, so game balance holds."""
    if step <= 1:
        return frame
    minute = (frame["snapshot_time"].to_numpy() // 60).astype("int64")
    keep = (minute + frame["match_id"].to_numpy(dtype="int64")) % step == 0
    return frame.loc[keep]


# Above this many fit rows (fit + mirror) the preprocessor is fitted on a
# random sample of LARGE_SAMPLE_ROWS rows and the features are built in float32
# chunks, so a 100k-game fold fits in 32 GB. Below it nothing changes (the 30k
# build had ~1.7M fit rows).
LARGE_FIT_ROWS = 2_000_000
LARGE_SAMPLE_ROWS = 1_000_000
TRANSFORM_CHUNK = 250_000


def transform_float32(preprocessor, frame: pd.DataFrame) -> np.ndarray:
    """preprocessor.transform in row chunks into one float32 array."""
    first = np.asarray(preprocessor.transform(frame.iloc[:TRANSFORM_CHUNK]), dtype=np.float32)
    out = np.empty((len(frame), first.shape[1]), dtype=np.float32)
    out[:len(first)] = first
    for start in range(TRANSFORM_CHUNK, len(frame), TRANSFORM_CHUNK):
        part = frame.iloc[start:start + TRANSFORM_CHUNK]
        out[start:start + len(part)] = preprocessor.transform(part)
    return out


def train_fold(train_frame: pd.DataFrame, trees: int, jobs: int,
               hero_encoding: str = "bag", fit_minute_step: int = 1,
               rows: np.ndarray | None = None) -> dict[str, Any]:
    """Train + calibrate one action-blind model, as train_model.py does for
    --action-blind, and return an artifact score_wpa can use.

    fit_minute_step > 1 trains on every Nth snapshot minute per game (memory at
    100k+ games); the calibration games always keep every row.
    rows: optional boolean mask over train_frame, so a caller can pass the whole
    table without first copying the training part (saves a full copy)."""
    if rows is None:
        rows = np.ones(len(train_frame), dtype=bool)
    order = (train_frame.loc[rows, ["match_id", "match_start_time"]].drop_duplicates("match_id")
             .sort_values(["match_start_time", "match_id"]))
    calibration_ids = set(order["match_id"].iloc[int(len(order) * 0.85):])
    del order
    in_cal = train_frame["match_id"].isin(calibration_ids).to_numpy()
    fit = thin_fit_rows(train_frame.loc[rows & ~in_cal], fit_minute_step)
    calibration = train_frame.loc[rows & in_cal]
    fit = pd.concat([fit, mirrored_training_frame(fit)], ignore_index=True)

    builder = build_bag_preprocessor if hero_encoding == "bag" else build_preprocessor
    preprocessor, feature_columns, numeric, categorical = builder(
        calibration, TARGET, action_blind=True)
    if len(fit) > LARGE_FIT_ROWS:
        sample = fit[feature_columns].sample(n=LARGE_SAMPLE_ROWS, random_state=42)
        preprocessor.fit(sample)
        del sample
        x_fit = transform_float32(preprocessor, fit[feature_columns])
        x_cal = transform_float32(preprocessor, calibration[feature_columns])
    else:
        x_fit = preprocessor.fit_transform(fit[feature_columns])
        x_cal = preprocessor.transform(calibration[feature_columns])
    y_fit = fit[TARGET].to_numpy(dtype=int)
    y_cal = calibration[TARGET].to_numpy(dtype=int)
    fit_weight = sample_weights(fit)
    del fit

    model = LGBMClassifier(objective="binary", n_estimators=trees, learning_rate=0.05,
                           num_leaves=31, min_child_samples=30, subsample=0.9,
                           colsample_bytree=0.9, reg_lambda=1.0, random_state=42,
                           n_jobs=jobs, verbosity=-1)
    model.fit(x_fit, y_fit, sample_weight=fit_weight)
    del x_fit
    raw_cal = model.predict_proba(x_cal)[:, 1]
    cal_weight = sample_weights(calibration)
    global_calibrator = fit_sigmoid_calibrator(raw_cal, y_cal, cal_weight)
    buckets = fit_time_bucket_calibrators(calibration, raw_cal, y_cal, cal_weight,
                                          global_calibrator)
    return {
        "preprocessor": preprocessor, "model": model, "calibrator": global_calibrator,
        "time_bucket_calibrators": buckets, "time_bucket_seconds": TIME_BUCKET_SECONDS,
        "feature_columns": feature_columns, "numeric_columns": numeric,
        "categorical_columns": categorical, "ability_removed": True, "action_blind": True,
        "action_features_removed": action_identity_columns(list(calibration.columns)),
        "symmetry_enforced": True, "mirror_version": MIRROR_VERSION,
    }


def train_fold_matrix(store: MatrixStore, rows: np.ndarray, trees: int, jobs: int,
                      hero_encoding: str = "bag", fit_minute_step: int = 1) -> dict[str, Any]:
    """train_fold on the on-disk matrix (--matrix): same split, mirror, thinning,
    weights, preprocessor and LightGBM settings, but nothing dense is held and
    the Dataset is binned straight from a stream (see matrix_store.py)."""
    meta = store.meta.iloc[rows]
    order = meta[["match_id", "match_start_time"]].drop_duplicates("match_id").sort_values(
        ["match_start_time", "match_id"])
    in_cal = meta["match_id"].isin(set(order["match_id"].iloc[int(len(order) * 0.85):])).to_numpy()
    fit_meta = thin_fit_rows(meta.loc[~in_cal], fit_minute_step)
    fit_rows, cal_rows = fit_meta.index.to_numpy(), meta.index[in_cal].to_numpy()
    calibration = store.meta.iloc[cal_rows]
    del meta, order, fit_meta

    builder = build_bag_preprocessor if hero_encoding == "bag" else build_preprocessor
    all_columns = store.meta_columns + [c for c in store.feature_columns
                                        if c not in store.meta_columns]
    preprocessor, feature_columns, numeric, categorical = builder(
        pd.DataFrame(columns=all_columns), TARGET, action_blind=True)
    model = fit_binned(store, fit_rows, preprocessor, feature_columns,
                       sample_weights(store.meta.iloc[fit_rows]), trees, jobs)
    raw_cal = predict_raw(store, cal_rows, preprocessor, feature_columns, model)
    y_cal = calibration[TARGET].to_numpy(dtype=int)
    cal_weight = sample_weights(calibration)
    global_calibrator = fit_sigmoid_calibrator(raw_cal, y_cal, cal_weight)
    buckets = fit_time_bucket_calibrators(calibration, raw_cal, y_cal, cal_weight,
                                          global_calibrator)
    return {
        "preprocessor": preprocessor, "model": model, "calibrator": global_calibrator,
        "time_bucket_calibrators": buckets, "time_bucket_seconds": TIME_BUCKET_SECONDS,
        "feature_columns": feature_columns, "numeric_columns": numeric,
        "categorical_columns": categorical, "ability_removed": True, "action_blind": True,
        "action_features_removed": action_identity_columns(all_columns),
        "symmetry_enforced": True, "mirror_version": MIRROR_VERSION,
    }


# Purchases read from actions.csv at a time, and scored into one part file.
CHUNK_ACTIONS = 100_000
SHARD_ACTIONS = 25_000


def split_actions(path: Path, fold_of: dict[int, int], folds: int,
                  folder: Path) -> tuple[list[list[Path]], int, int]:
    """Write the accepted purchases into files of whole matches (about
    SHARD_ACTIONS rows each) per fold, matches in order of first appearance and
    rows in file order. Returns (files per fold, purchases, matches).

    The first pass finds each column's type over the whole file, so a chunk
    without blanks is not read (and later written) differently from the rest."""
    load_actions(path, nrows=0)  # required columns
    options = {"usecols": lambda c: c in SCORED_FIELDS, "chunksize": CHUNK_ACTIONS}
    kinds: dict[str, set[str]] = defaultdict(set)
    counts: dict[int, int] = defaultdict(int)  # accepted purchases per match
    for chunk in pd.read_csv(path, dtype={"action_id": str, "source_path": str}, **options):
        for column, dtype in chunk.dtypes.items():
            kinds[column].add(dtype.kind)
        accepted = chunk.loc[chunk["candidate_status"] == "accepted", "match_id"]
        for match_id in accepted.astype(int):
            counts[match_id] += 1
    dtypes = {column: "float64" if found == {"i", "f"} else str
              for column, found in kinds.items() if found not in ({"i"}, {"f"}, {"b"})}

    shards: list[list[Path]] = [[] for _ in range(folds)]
    filled = [0] * folds
    shard_of: dict[int, Path] = {}
    missing = 0
    for match_id, count in counts.items():
        k = fold_of.get(match_id)
        if k is None:
            missing += count
            continue
        if not shards[k] or filled[k] >= SHARD_ACTIONS:
            shards[k].append(folder / f"actions-{k}-{len(shards[k])}.pkl")
            filled[k] = 0
        filled[k] += count
        shard_of[match_id] = shards[k][-1]
    if missing:
        print(f"{missing} purchases have no snapshot rows (match filtered out); skipped")

    for chunk in pd.read_csv(path, dtype=dtypes, **options):
        chunk = chunk[chunk["candidate_status"] == "accepted"]
        for shard, rows in chunk.groupby(chunk["match_id"].astype(int).map(shard_of), sort=False):
            with shard.open("ab") as handle:
                pickle.dump(rows, handle)
    return shards, sum(counts.values()) - missing, len(shard_of)


def read_shard(path: Path) -> pd.DataFrame:
    parts = []
    with path.open("rb") as handle:
        while handle.peek(1):
            parts.append(pickle.load(handle))  # our own file, written above
    return pd.concat(parts)


def merge_parts(output: Path, parts: list[Path]) -> np.ndarray:
    """Merge the part files (each sorted by action_id as text; equal ids keep the
    order of the parts) into `output`. Returns delta_w in that order."""
    deltas = array.array("d")
    delta = SCORED_FIELDS.index("delta_w")
    handles = [part.open(encoding="utf-8", newline="") for part in parts]
    try:
        readers = [csv.reader(handle) for handle in handles]
        for reader in readers:
            next(reader)  # header
        with output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(SCORED_FIELDS)
            for row in heapq.merge(*readers, key=itemgetter(SCORED_FIELDS.index("action_id"))):
                writer.writerow(row)
                deltas.append(float(row[delta]))
    finally:
        for handle in handles:
            handle.close()
    return np.frombuffer(deltas, dtype=np.float64)


def lock_folder(path: Path) -> int:
    """Lock a real folder (not a symlink) while the returned descriptor is open.
    The kernel drops the lock when the process dies, however it dies. Raises
    OSError if another run holds it."""
    handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(handle)
        raise
    return handle


def remove_dead_parts(parent: Path, prefix: str) -> None:
    """Remove the working folders that killed runs left behind."""
    removed = []
    for path in sorted(parent.iterdir()):
        if not re.fullmatch(re.escape(prefix) + "[a-z0-9_]{8}", path.name):
            continue
        try:
            handle = lock_folder(path)
        except OSError:  # its run is alive, or it is not a real folder
            continue
        try:
            shutil.rmtree(path)
            removed.append(path.name)
        finally:
            os.close(handle)
    if removed:
        print(f"Removed leftovers of killed runs in {parent}: {', '.join(removed)}", flush=True)


@contextmanager
def parts_folder(output: Path) -> Iterator[Path]:
    """A working folder next to `output`, removed afterwards."""
    prefix = f".crossfit-parts-{output.name}-"
    if os.name == "nt":  # no folder locks, so nothing left behind is touched
        with tempfile.TemporaryDirectory(prefix=prefix, dir=output.parent) as folder:
            yield Path(folder)
        return
    remove_dead_parts(output.parent, prefix)
    # Locked before it gets the name other runs look for.
    new = Path(tempfile.mkdtemp(prefix=".crossfit-new-", dir=output.parent))
    handle = lock_folder(new)
    folder = new.with_name(prefix + new.name[-8:])
    try:
        new.rename(folder)
        yield folder
    finally:
        shutil.rmtree(folder if folder.exists() else new)
        os.close(handle)


def crossfit(args: argparse.Namespace) -> int:
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with parts_folder(output) as folder:
        return _crossfit(args, folder)


def _crossfit(args: argparse.Namespace, folder: Path) -> int:
    progress(2, "Loading snapshots")
    store = MatrixStore(args.matrix) if args.matrix else None
    frame = store.meta if store else load_snapshots(Path(args.snapshots))
    frame[TARGET] = frame[TARGET].astype(int)
    fold_of = assign_folds(frame, args.folds)
    if len(fold_of) < args.folds * 10:
        raise ValueError(f"Need at least {args.folds * 10} matches for {args.folds} folds; "
                         f"found {len(fold_of)}")
    # Fold per row as a separate array: no extra column, so the whole table can
    # go to train_fold with a row mask instead of a per-fold copy.
    row_fold = frame["match_id"].map(fold_of).to_numpy()

    shards, input_actions, matches_scored = split_actions(
        Path(args.actions), fold_of, args.folds, folder)
    patch, lobby, mode = load_target_constants(Path(args.constants_dir))
    state_rows = StateRows(args.state_rows) if args.state_rows else None
    if state_rows:
        for shard in (s for fold in shards for s in fold):
            state_rows.check(read_shard(shard))  # fail before hours of training, not after

    parts: list[Path] = []
    labels, predictions, eval_frames = [], [], []
    for k in range(args.folds):
        base = 5 + 90 * k / args.folds
        step = 90 / args.folds
        progress(base, f"Fold {k + 1}/{args.folds}: training on "
                       f"{sum(1 for f in fold_of.values() if f != k)} matches")
        if store:
            artifact = train_fold_matrix(store, np.flatnonzero(row_fold != k), args.trees,
                                         args.jobs, args.hero_encoding, args.fit_minute_step)
        else:
            artifact = train_fold(frame, args.trees, args.jobs, args.hero_encoding,
                                  fit_minute_step=args.fit_minute_step, rows=row_fold != k)

        progress(base + step * 0.7, f"Fold {k + 1}/{args.folds}: scoring held-out matches")
        held_out = frame.loc[row_fold == k]
        labels.append(held_out[TARGET].to_numpy(dtype=int))
        if store:
            idx = np.flatnonzero(row_fold == k)
            predictions.append(np.concatenate([
                calibrated_probabilities(store.frame(idx[i:i + 50_000]), artifact)
                for i in range(0, len(idx), 50_000)]))
        else:
            predictions.append(calibrated_probabilities(held_out, artifact))
        eval_frames.append(held_out[["match_id", "snapshot_time"]])

        score_kwargs = dict(current_patch=patch, ranked_lobby=lobby, ranked_game_mode=mode,
                            artifact=artifact,
                            model_artifact=f"crossfit fold {k + 1}/{args.folds}")
        for shard in shards[k]:
            fold_actions = read_shard(shard)
            shard.unlink()
            groups: dict[int, list[int]] = defaultdict(list)
            for index, match_id in fold_actions["match_id"].items():
                groups[int(match_id)].append(index)
            if args.fast_scoring:
                scored = score_matches_batched(
                    ((match_id if state_rows else read_json(Path(args.matches_dir) / f"{match_id}.json"),
                      fold_actions.loc[indices]) for match_id, indices in groups.items()),
                    state_rows=state_rows, **score_kwargs)
            else:
                scored = []
                for match_id, indices in groups.items():
                    match = read_json(Path(args.matches_dir) / f"{match_id}.json")
                    scored.extend(score_match_actions(match, fold_actions.loc[indices], **score_kwargs))
            scored.sort(key=lambda record: str(record["action_id"]))
            parts.append(folder / f"scored-{len(parts)}.csv")
            write_scored_actions(parts[-1], scored)
            del fold_actions, scored

    progress(96, "Writing results")
    deltas = merge_parts(Path(args.output), parts)

    y = np.concatenate(labels)
    p = np.concatenate(predictions)
    evaluation = pd.concat(eval_frames, ignore_index=True)
    pooled = score_predictions(y, p)
    if args.minute_output:
        out = evaluation.assign(p_radiant=np.round(p, 5))
        out = out.sort_values(["match_id", "snapshot_time"])
        Path(args.minute_output).parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(args.minute_output, index=False, lineterminator="\n")
    metrics = {
        "method": f"{args.folds}-fold cross-fit, action-blind, symmetric, calibrated",
        "hero_encoding": args.hero_encoding,
        "fit_minute_step": args.fit_minute_step,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "match_count": len(fold_of),
        "split_matches": {"train": len(fold_of), "calibration": 0, "test": len(fold_of)},
        "metrics": {"crossfit": pooled},
        "match_balanced_metrics": {"crossfit": score_predictions(
            y, p, sample_weight=sample_weights(evaluation))},
        "metrics_by_minute": {"crossfit": metric_breakdown_by_minute(evaluation, y, p)},
        "match_balanced_metrics_by_minute": {"crossfit": metric_breakdown_by_minute(
            evaluation, y, p, match_balanced=True)},
    }
    Path(args.metrics).parent.mkdir(parents=True, exist_ok=True)
    Path(args.metrics).write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    diagnostics = {
        "schema_version": 1,
        "generated_at": metrics["generated_at"],
        "actions_path": str(args.actions),
        "model_path": f"crossfit ({args.folds} folds)",
        "split": "all (cross-fit)",
        "prediction_mode": "out_of_sample",
        "action_blind": True,
        "input_actions": input_actions,
        "scored_actions": len(deltas),
        "matches_scored": matches_scored,
        "delta_w": {"mean": float(deltas.mean()), "median": float(np.median(deltas)),
                    "min": float(deltas.min()), "max": float(deltas.max())} if len(deltas) else None,
        "win_probability_metrics": pooled,
    }
    Path(args.diagnostics).write_text(json.dumps(diagnostics, indent=2), encoding="utf-8")
    progress(100, f"Scored {len(deltas)} purchases from {diagnostics['matches_scored']} matches")
    print(json.dumps(diagnostics, indent=2))
    return 0


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Cross-fitted first-core-item WPA scoring")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--trees", type=int, default=300)
    ap.add_argument("--jobs", type=int, default=-1)
    ap.add_argument("--fit-minute-step", type=int, default=1,
                    help="train each fold on every Nth snapshot minute per game (memory at "
                         "100k+ games); calibration and scoring always use every row")
    ap.add_argument("--hero-encoding", choices=("bag", "slot"), default="bag",
                    help="bag = one signed column per hero (default); slot = per-slot one-hot")
    ap.add_argument("--fast-scoring", action="store_true",
                    help="score purchases with one model call per ~5k state rows instead of one "
                         "per match (same numbers, see docs/rust-port.md)")
    ap.add_argument("--state-rows", default="",
                    help="with --fast-scoring: take the state rows from this directory, written by "
                         "rust/snapshots --requests (see src/state_rows.py), instead of building "
                         "them in Python from --matches-dir")
    ap.add_argument("--snapshots", default=str(DEFAULT_SNAPSHOTS))
    ap.add_argument("--matrix", default="",
                    help="low-memory path: directory written by rust/snapshots snap2mat "
                         "(X.f32.zst, X.idx, meta.i64, matrix.json); replaces --snapshots")
    ap.add_argument("--actions", default=str(DEFAULT_ACTIONS))
    ap.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    ap.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    ap.add_argument("--output", default=str(DEFAULT_OUTPUT))
    ap.add_argument("--diagnostics", default=str(DEFAULT_DIAGNOSTICS))
    ap.add_argument("--metrics", default=str(DEFAULT_METRICS))
    ap.add_argument("--minute-output", default="",
                    help="also write the out-of-sample Radiant win %% per match-minute "
                         "(match_id, snapshot_time, p_radiant) here, for export_v2.py")
    args = ap.parse_args()
    if args.state_rows and not args.fast_scoring:
        ap.error("--state-rows requires --fast-scoring")
    return args


if __name__ == "__main__":
    raise SystemExit(crossfit(parse_args()))
