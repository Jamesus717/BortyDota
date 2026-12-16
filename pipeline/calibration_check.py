"""Calibration of a cross-fit run: slope/intercept of y ~ logit(p), overall and by game phase.

    python pipeline/calibration_check.py <data> [--out <json>]

<data> holds wpa/minute_wp.csv (out-of-sample p_radiant per match minute) and snapshots.csv
(radiant_win). Same calibration line as pipeline/holdout_check.py. Also reports the slope with
match-balanced weights (every game counts once, as in crossfit_metrics' match_balanced block) and
with predictions clipped to [2%, 98%], because a few near-certain late-game rows can pull a
row-weighted slope down on their own.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from holdout_check import calibration_line  # noqa: E402

PHASES = {"0-10": (0, 10), "11-20": (11, 20), "21-30": (21, 30), "31-40": (31, 40), "41+": (41, 10_000)}


def outcomes(snapshots: Path) -> pd.Series:
    parts = []
    for chunk in pd.read_csv(snapshots, usecols=["match_id", "radiant_win"], chunksize=2_000_000):
        parts.append(chunk.drop_duplicates("match_id"))
    return pd.concat(parts).drop_duplicates("match_id").set_index("match_id")["radiant_win"].astype(int)


def check(data: Path) -> dict:
    wp = pd.read_csv(data / "wpa" / "minute_wp.csv")
    y_by_match = outcomes(data / "snapshots.csv")
    wp = wp[wp["match_id"].isin(y_by_match.index)]
    y = wp["match_id"].map(y_by_match).to_numpy()
    p = np.clip(wp["p_radiant"].to_numpy(dtype=float), 1e-6, 1 - 1e-6)
    minute = (wp["snapshot_time"].to_numpy() // 60).astype(int)
    w = 1.0 / wp.groupby("match_id")["match_id"].transform("size").to_numpy()
    out = {"matches": int(wp["match_id"].nunique()), "rows": int(len(wp)),
           "overall": calibration_line(y, p),
           "overall_match_balanced": calibration_line(y, p, w),
           "overall_clipped_2_98": calibration_line(y, np.clip(p, 0.02, 0.98)),
           "by_phase": {}}
    for name, (lo, hi) in PHASES.items():
        m = (minute >= lo) & (minute <= hi)
        if m.sum() > 1000:
            out["by_phase"][name] = {**calibration_line(y[m], p[m]), "rows": int(m.sum())}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("data", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    res = check(a.data)
    text = json.dumps(res, indent=2)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
