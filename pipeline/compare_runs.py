"""Compare two crossfit runs: model metrics and per-item 5-minute dW.

    python pipeline/compare_runs.py RUN_A RUN_B [--min-buys 500] [--out compare.json]

A run folder holds model/crossfit_metrics.json and wpa/scored_actions.csv
(what crossfit_wpa.py writes). Items are compared on mean delta_w_5m (missing
5-minute values filled from the game-end value, as scored_fill does), in
win-chance points. Used for the retrain sanity checks: 1.5k slice old vs new,
and the 30k live build vs the 111k retrain.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

METRICS = ("log_loss", "brier_score", "accuracy", "roc_auc", "ece_20")


def load_items(run: Path) -> pd.DataFrame:
    path = run / "wpa" / "scored_actions.csv"
    scored = pd.read_csv(path, usecols=["match_id", "item_key", "delta_w", "delta_w_5m"])
    dw5 = scored["delta_w_5m"].fillna(scored["delta_w"]) * 100
    grouped = scored.assign(dw5=dw5).groupby("item_key")
    return pd.DataFrame({"buys": grouped.size(), "matches": grouped["match_id"].nunique(),
                         "dw5": grouped["dw5"].mean(), "sd": grouped["dw5"].std()})


def load_metrics(run: Path) -> dict:
    data = json.loads((run / "model" / "crossfit_metrics.json").read_text(encoding="utf-8"))
    out = {"matches": data["match_count"]}
    for kind in ("metrics", "match_balanced_metrics"):
        out[kind] = {k: round(v, 4) for k, v in data[kind]["crossfit"].items() if k in METRICS}
    return out


def compare(a: Path, b: Path, min_buys: int) -> dict:
    ia, ib = load_items(a), load_items(b)
    both = ia.join(ib, how="inner", lsuffix="_a", rsuffix="_b")
    big = both[(both["buys_a"] >= min_buys) & (both["buys_b"] >= min_buys)]
    diff = (big["dw5_b"] - big["dw5_a"])
    # How far apart two noisy means are, in standard errors of the difference.
    se = np.sqrt(big["sd_a"] ** 2 / big["matches_a"] + big["sd_b"] ** 2 / big["matches_b"])
    z = diff / se
    moved = big.assign(diff=diff, z=z).sort_values("z", key=np.abs, ascending=False)
    return {
        "a": str(a), "b": str(b), "metrics_a": load_metrics(a), "metrics_b": load_metrics(b),
        "items": {"min_buys": min_buys, "compared": int(len(big)),
                  "pearson_dw5": round(float(big["dw5_a"].corr(big["dw5_b"])), 4),
                  "spearman_dw5": round(float(big["dw5_a"].corr(big["dw5_b"], method="spearman")), 4),
                  "median_abs_diff": round(float(diff.abs().median()), 3),
                  "sign_flips": int(((big["dw5_a"] > 0) != (big["dw5_b"] > 0)).sum()),
                  "beyond_3_se": int((z.abs() > 3).sum()),
                  "biggest_moves": [{"item": k, "dw5_a": round(r.dw5_a, 2), "dw5_b": round(r.dw5_b, 2),
                                     "buys_a": int(r.buys_a), "buys_b": int(r.buys_b), "z": round(r.z, 1)}
                                    for k, r in moved.head(10).iterrows()]},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run_a")
    ap.add_argument("run_b")
    ap.add_argument("--min-buys", type=int, default=100)
    ap.add_argument("--out")
    args = ap.parse_args()
    result = compare(Path(args.run_a), Path(args.run_b), args.min_buys)
    text = json.dumps(result, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
