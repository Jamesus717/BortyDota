"""Held-out check before a retrain goes live: new model vs the production recipe.

No production model file is saved (crossfit trains its fold models in memory),
so "production" is rebuilt from its own recipe: train_fold() on exactly the
games the live build used (the match ids in its minute_wp.csv). The new model
is train_fold() on every game except a held-out set. The held-out set is a
seeded random 20% of the games production never saw, so neither model has
seen a single held-out game. Both are scored on the same rows.

    python pipeline/holdout_check.py --snapshots data/snapshots.csv \
        --production-minutes data/_baseline_30k/minute_wp.csv --out holdout_check.json

Output: log loss, Brier, accuracy, AUC and ECE for both models (row-weighted
and match-balanced), a match-bootstrap 95% range for new minus production,
calibration slope/intercept overall and for minutes 0-10, and per-minute ECE.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from crossfit_wpa import TARGET, load_snapshots, train_fold, train_fold_matrix  # noqa: E402
from matrix_store import MatrixStore  # noqa: E402
from score_wpa import calibrated_probabilities  # noqa: E402
from train_model import logit, metric_breakdown_by_minute, sample_weights, score_predictions  # noqa: E402

EARLY_MINUTES = (0, 10)


def calibration_line(y: np.ndarray, p: np.ndarray, w: np.ndarray | None = None) -> dict[str, float]:
    """Slope and intercept of y ~ logit(p). 1 and 0 = perfectly calibrated;
    slope < 1 = too confident, > 1 = too timid."""
    fit = LogisticRegression(C=1e6, max_iter=1000).fit(logit(p)[:, None], y, sample_weight=w)
    return {"slope": round(float(fit.coef_[0][0]), 4), "intercept": round(float(fit.intercept_[0]), 4)}


def per_match_losses(match_ids: np.ndarray, y: np.ndarray, p: np.ndarray) -> pd.DataFrame:
    """Mean log loss and Brier per match, so the bootstrap resamples whole games."""
    q = np.clip(p, 1e-6, 1 - 1e-6)
    frame = pd.DataFrame({"match_id": match_ids, "ll": -(y * np.log(q) + (1 - y) * np.log(1 - q)),
                          "brier": (p - y) ** 2})
    return frame.groupby("match_id")[["ll", "brier"]].mean()


def bootstrap_diff(new: pd.DataFrame, old: pd.DataFrame, reps: int, seed: int) -> dict[str, dict[str, float]]:
    rng = np.random.default_rng(seed)
    diff = (new - old).to_numpy()
    n = len(diff)
    draws = np.stack([diff[rng.integers(0, n, n)].mean(axis=0) for _ in range(reps)])
    out = {}
    for i, name in enumerate(new.columns):
        out[name] = {"new_minus_production": round(float(diff[:, i].mean()), 5),
                     "lo95": round(float(np.percentile(draws[:, i], 2.5)), 5),
                     "hi95": round(float(np.percentile(draws[:, i], 97.5)), 5)}
    return out


def summarise(frame: pd.DataFrame, y: np.ndarray, p: np.ndarray) -> dict:
    minutes = np.floor(frame["snapshot_time"].to_numpy(dtype=float) / 60).astype(int)
    early = (minutes >= EARLY_MINUTES[0]) & (minutes <= EARLY_MINUTES[1])
    weights = sample_weights(frame)
    by_minute = metric_breakdown_by_minute(frame, y, p)
    return {
        "row_weighted": score_predictions(y, p),
        "match_balanced": score_predictions(y, p, sample_weight=weights),
        "calibration": calibration_line(y, p),
        "calibration_early": {**calibration_line(y[early], p[early]),
                              "minutes": list(EARLY_MINUTES), "rows": int(early.sum())},
        "ece_early_by_minute": {r["minute"]: round(r["ece_20"], 4) for r in by_minute
                                if EARLY_MINUTES[0] <= r["minute"] <= EARLY_MINUTES[1]},
        "by_minute": by_minute,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--snapshots", default="")
    ap.add_argument("--matrix", default="", help="low-memory path: snap2mat output directory (replaces --snapshots)")
    ap.add_argument("--production-minutes", required=True,
                    help="the live build's minute_wp.csv: its match ids are production's training games")
    ap.add_argument("--out", required=True)
    ap.add_argument("--holdout-ids", help="write the held-out match ids here (one per line)")
    ap.add_argument("--holdout-frac", type=float, default=0.2)
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--trees", type=int, default=300)
    ap.add_argument("--jobs", type=int, default=-1)
    ap.add_argument("--fit-minute-step", type=int, default=1,
                    help="train on every Nth snapshot minute (memory); scoring always uses every row")
    ap.add_argument("--bootstrap", type=int, default=1000)
    args = ap.parse_args()

    started = time.time()
    store = MatrixStore(args.matrix) if args.matrix else None
    frame = store.meta if store else load_snapshots(Path(args.snapshots))
    frame[TARGET] = frame[TARGET].astype(int)
    production_ids = set(pd.read_csv(args.production_minutes, usecols=["match_id"])["match_id"].unique())
    all_ids = np.sort(frame["match_id"].unique())
    if not production_ids & set(all_ids.tolist()):  # else the production model trains on nothing
        raise SystemExit("--production-minutes shares no match with the snapshots: wrong file, "
                         "or the live build's games are not in this run")
    unseen = np.array([m for m in all_ids if m not in production_ids])
    rng = np.random.default_rng(args.seed)
    holdout = set(rng.choice(unseen, size=int(len(unseen) * args.holdout_frac), replace=False).tolist())
    if args.holdout_ids:
        Path(args.holdout_ids).write_text("\n".join(str(m) for m in sorted(holdout)) + "\n", encoding="utf-8")
    in_holdout = frame["match_id"].isin(holdout).to_numpy()
    in_production = frame["match_id"].isin(production_ids).to_numpy()
    print(f"games: {len(all_ids):,} total, {len(production_ids & set(all_ids)):,} production, "
          f"{len(unseen):,} unseen by production, {len(holdout):,} held out", flush=True)

    held = frame.loc[in_holdout].reset_index(drop=True)
    y = held[TARGET].to_numpy(dtype=int)
    preds: dict[str, np.ndarray] = {}
    trained_on: dict[str, int] = {}
    for name, mask in (("production_recipe", in_production), ("new", ~in_holdout)):
        t = time.time()
        trained_on[name] = int(frame.loc[mask, "match_id"].nunique())
        print(f"training {name} on {trained_on[name]:,} games ({int(mask.sum()):,} rows)", flush=True)
        if store:
            artifact = train_fold_matrix(store, np.flatnonzero(mask), args.trees, args.jobs, "bag",
                                         args.fit_minute_step)
            idx = np.flatnonzero(in_holdout)
            preds[name] = np.concatenate([calibrated_probabilities(store.frame(idx[i:i + 50_000]), artifact)
                                          for i in range(0, len(idx), 50_000)])
        else:
            artifact = train_fold(frame, args.trees, args.jobs, "bag",
                                  fit_minute_step=args.fit_minute_step, rows=mask)
            preds[name] = calibrated_probabilities(held, artifact)
        del artifact
        print(f"  done in {(time.time() - t) / 60:.1f} min", flush=True)

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": ("seeded random held-out games the production build never saw; production rebuilt "
                   "from its recipe (train_fold on its own games); both scored on identical rows"),
        "seed": args.seed, "trees": args.trees, "fit_minute_step": args.fit_minute_step,
        "games": {"total": int(len(all_ids)), "production_training": trained_on["production_recipe"],
                  "new_training": trained_on["new"], "held_out": len(holdout), "held_out_rows": int(len(held))},
        "models": {name: summarise(held, y, p) for name, p in preds.items()},
    }
    ids = held["match_id"].to_numpy()
    result["paired_bootstrap"] = bootstrap_diff(per_match_losses(ids, y, preds["new"]),
                                                per_match_losses(ids, y, preds["production_recipe"]),
                                                args.bootstrap, args.seed)
    result["minutes_taken"] = round((time.time() - started) / 60, 1)
    Path(args.out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    brief = {k: {m: v["match_balanced"] | {"cal": v["calibration"], "cal_early": v["calibration_early"]}
                 for m, v in result["models"].items()} for k in ("models",)}
    print(json.dumps(brief, indent=2))
    print(json.dumps(result["paired_bootstrap"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
