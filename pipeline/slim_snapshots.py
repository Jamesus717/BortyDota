"""The inputs of the draft, matchups and proof exports, from the run folder's matrix.

    python pipeline/slim_snapshots.py --run RUN --out SLIM

scripts/full_run.sh never writes snapshots.csv (about 15 GB at 228k games), but RUN/matrix holds
every column these three exports read from it. This writes only those, and only reads RUN:

  SLIM/drafts.csv      one row per match: heroes and winner (export_draft, export_matchups)
  SLIM/snapshots.csv   one row per match minute: winner and net worths (proof_pack)
  SLIM/wpa, SLIM/model links into RUN, so SLIM works as `proof_pack.py --data SLIM`

Then:

    DATA_DIR=RUN python src/export_draft.py --snapshots SLIM/drafts.csv
    python src/export_matchups.py --snapshots SLIM/drafts.csv
    python src/proof_pack.py --data SLIM

This lives outside src/ on purpose: src/ is part of full_run.sh's code id.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from matrix_store import MatrixStore  # noqa: E402

HEROES = [f"hero_{s}{i}" for s in "rd" for i in range(5)]
NETWORTHS = [f"networth_{s}{i}" for s in "rd" for i in range(5)]


def write_slim(run: Path, out: Path) -> tuple[int, int]:
    """(matches, rows) written. Values are read one matrix block at a time."""
    out.mkdir(parents=True, exist_ok=True)
    names = ("drafts.csv", "snapshots.csv")
    temps = [out / f"{name}.tmp" for name in names]
    for name in names:  # a failed rerun must not leave an earlier run's files looking current
        (out / name).unlink(missing_ok=True)
    info = run / "matrix" / "matrix.json"
    if not info.is_file() or "block_rows" not in json.loads(info.read_text(encoding="utf-8")):
        raise SystemExit(f"slim_snapshots: no usable matrix in {info.parent} (need matrix.json with block_rows)")
    store = MatrixStore(info.parent)
    where = {c: i for i, c in enumerate(store.feature_columns)}
    first = ~store.meta["match_id"].duplicated().to_numpy()
    for name in ("wpa", "model"):
        link = out / name
        if not link.is_symlink():
            link.symlink_to((run / name).resolve(), target_is_directory=True)
    try:
        with open(temps[0], "w", newline="") as drafts, open(temps[1], "w", newline="") as snaps:
            for start in range(0, store.n_rows, store.block_rows):
                rows = np.arange(start, min(start + store.block_rows, store.n_rows))
                x = store.raw(rows)
                meta = store.meta.iloc[rows].reset_index(drop=True)
                # Int64: whole numbers as in snapshots.csv, an empty cell stays empty.
                heroes = pd.DataFrame(x[:, [where[c] for c in HEROES]], columns=HEROES).astype("Int64")
                worths = pd.DataFrame(x[:, [where[c] for c in NETWORTHS]], columns=NETWORTHS).astype("Int64")
                new = first[rows]
                pd.concat([meta[["match_id", "radiant_win"]], heroes], axis=1)[new].to_csv(
                    drafts, index=False, header=start == 0)
                pd.concat([meta[["match_id", "snapshot_time", "radiant_win"]], worths], axis=1).to_csv(
                    snaps, index=False, header=start == 0)
        for temp, name in zip(temps, names):
            temp.replace(out / name)
    finally:
        for temp in temps:
            temp.unlink(missing_ok=True)
    return int(first.sum()), store.n_rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Slim export inputs from a run folder's matrix")
    ap.add_argument("--run", type=Path, required=True, help="the full_run.sh run folder")
    ap.add_argument("--out", type=Path, required=True, help="new folder, outside the run folder")
    a = ap.parse_args()
    if a.out.resolve().is_relative_to(a.run.resolve()):
        ap.error("--out must be outside the run folder")
    matches, rows = write_slim(a.run, a.out)
    print(f"slim inputs in {a.out}: {matches:,} matches, {rows:,} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
