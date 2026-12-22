"""Compare two crossfit runs: pooled metrics and per-row predictions.

    python scripts/compare_crossfit.py BASE_minute_wp.csv NEW_minute_wp.csv \
        BASE_crossfit_metrics.json NEW_metrics.json
"""
import json
import sys

import numpy as np
import pandas as pd

a, b = (pd.read_csv(p).sort_values(["match_id", "snapshot_time"]).reset_index(drop=True) for p in sys.argv[1:3])
assert len(a) == len(b) and (a[["match_id", "snapshot_time"]].values == b[["match_id", "snapshot_time"]].values).all(), "row sets differ"
d = np.abs(a["p_radiant"].to_numpy() - b["p_radiant"].to_numpy())
print(f"rows {len(a)}  max|dp| {d.max():.5f}  mean|dp| {d.mean():.6f}  p99 {np.quantile(d, .99):.5f}")
ma, mb = (json.load(open(p))["metrics"]["crossfit"] for p in sys.argv[3:5])
worst = 0.0
for k in ("log_loss", "brier_score", "roc_auc", "accuracy", "ece_20"):
    worst = max(worst, abs(ma[k] - mb[k]))
    print(f"{k:12s} base {ma[k]:.5f}  new {mb[k]:.5f}  diff {mb[k] - ma[k]:+.5f}")
print("WITHIN 0.002" if worst <= 0.002 else "OUTSIDE 0.002")
