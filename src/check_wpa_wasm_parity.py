"""Parity check: Rust evaluator (native build) vs LightGBM `booster.predict` on synthetic rows.

The rows are made up from the model's own split thresholds (exact, just below and just above each one,
plus NaN and uniform values), so every branch is hit without touching real match data.

Usage: python src/check_wpa_wasm_parity.py <wpa-model.txt> [rows=1000] [seed=7]
Exit 1 when the largest absolute difference is above 1e-6.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import lightgbm as lgb
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "wpa-wasm"
TOLERANCE = 1e-6


def synthetic_rows(booster: lgb.Booster, n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    pools: dict[int, np.ndarray] = {}
    for node in (t["tree_structure"] for t in booster.dump_model()["tree_info"]):
        stack = [node]
        while stack:
            cur = stack.pop()
            if "split_feature" in cur:
                if cur["decision_type"] == "<=":
                    pools.setdefault(cur["split_feature"], []).append(float(cur["threshold"]))
                stack += [cur["left_child"], cur["right_child"]]
    pools = {f: np.array(sorted(set(v))) for f, v in pools.items()}
    rows = np.zeros((n, booster.num_feature()))
    for f, pool in pools.items():
        lo, hi = pool.min(), pool.max()
        span = (hi - lo) or 1.0
        pick = rng.choice(pool, n)
        mode = rng.integers(0, 6, n)
        col = np.select(
            [mode == 0, mode == 1, mode == 2, mode == 3, mode == 4],
            [pick, np.nextafter(pick, np.inf), np.nextafter(pick, -np.inf),
             rng.uniform(lo - span * 0.1, hi + span * 0.1, n), np.zeros(n)],
            default=rng.choice(pool, n),
        )
        col[rng.random(n) < 0.02] = np.nan
        rows[:, f] = col
    return rows


def main(model_path: Path, n: int = 1000, seed: int = 7) -> float:
    booster = lgb.Booster(model_file=str(model_path))
    rows = synthetic_rows(booster, n, seed)
    expected = booster.predict(rows)
    subprocess.run(["cargo", "build", "--release", "-q", "-j", "2", "--bin", "parity"],
                   cwd=CRATE, check=True)
    with tempfile.TemporaryDirectory() as tmp:
        rows_file = Path(tmp) / "rows.txt"
        np.savetxt(rows_file, rows, fmt="%.17e")
        done = subprocess.run([str(CRATE / "target" / "release" / "parity"), str(model_path), str(rows_file)],
                              check=True, capture_output=True, text=True)
    got = np.array([float(x) for x in done.stdout.split()])
    diff = float(np.max(np.abs(got - expected)))
    print(f"rows={n} trees={booster.num_trees()} max_abs_diff={diff:.3e} "
          f"(p range {expected.min():.3f}..{expected.max():.3f})")
    return diff


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(0 if main(Path(sys.argv[1]), *map(int, sys.argv[2:4])) <= TOLERANCE else 1)
