"""Proof pack: the numbers behind /proof/, worked out from the real model outputs.

    python src/proof_pack.py --data data_742a            # model checks (local data only)
    python src/proof_pack.py --data data_742a --stratz   # + independent STRATZ cross-check (127 API calls)

Reads (never writes) the cross-fit model outputs:
  <data>/model/crossfit_metrics.json   5-fold cross-fit metrics (out of sample)
  <data>/wpa/minute_wp.csv             out-of-sample win chance for every match minute
  <data>/snapshots.csv                 radiant_win + net worth per player, for the net worth baseline
and writes web/public/stats/proof.json, which site/build_site.py turns into /proof/.

The STRATZ part asks STRATZ's public hero stats (heroStats.itemFullPurchase, Divine and Immortal,
latest week) how often each item's buyers won, so the site's win rates can be checked against a
source that shares none of our code or matches.
"""

from __future__ import annotations

import os
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
OUT = ROOT / "web" / "public" / "stats" / "proof.json"
SITE_JSON = ROOT / "web" / "public" / "stats" / "site.json"
BINS = 10
MAX_MINUTE = 60
SLOTS = [f"networth_r{i}" for i in range(5)] + [f"networth_d{i}" for i in range(5)]


def r(x: float, d: int = 2) -> float:
    return round(float(x), d)


def auc(y: np.ndarray, p: np.ndarray) -> float:
    """ROC AUC by ranks (ties averaged), no sklearn needed."""
    ranks = pd.Series(p).rank().to_numpy()
    pos = y == 1
    n1, n0 = pos.sum(), (~pos).sum()
    return float((ranks[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def load_minutes(data: Path) -> pd.DataFrame:
    wp = pd.read_csv(data / "wpa" / "minute_wp.csv")
    cols = ["match_id", "snapshot_time", "radiant_win", *SLOTS]
    parts = []
    for chunk in pd.read_csv(data / "snapshots.csv", usecols=cols, chunksize=500_000):
        nw = chunk[SLOTS[:5]].sum(axis=1) - chunk[SLOTS[5:]].sum(axis=1)
        parts.append(pd.DataFrame({"match_id": chunk["match_id"], "snapshot_time": chunk["snapshot_time"],
                                   "radiant_win": chunk["radiant_win"].astype(int), "nw_lead": nw}))
    snaps = pd.concat(parts, ignore_index=True)
    df = wp.merge(snaps, on=["match_id", "snapshot_time"], how="inner")
    df["minute"] = (df["snapshot_time"] // 60).astype(int)
    return df


def model_section(data: Path) -> dict:
    m = json.loads((data / "model" / "crossfit_metrics.json").read_text(encoding="utf-8"))
    cf = m["metrics"]["crossfit"]
    df = load_minutes(data)
    y, p = df["radiant_win"].to_numpy(), df["p_radiant"].to_numpy()
    pred = (p >= 0.5).astype(int)
    # Net worth baseline: "the team ahead in net worth wins". At an exact tie, call it a coin flip (half right).
    lead = df["nw_lead"].to_numpy()
    nw_right = np.where(lead == 0, 0.5, ((lead > 0).astype(int) == y).astype(float))
    df["model_right"] = (pred == y).astype(float)
    df["nw_right"] = nw_right

    edges = np.linspace(0, 1, BINS + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, BINS - 1)
    cal = []
    for b in range(BINS):
        sel = idx == b
        if sel.sum():
            cal.append({"p": r(p[sel].mean() * 100, 1), "won": r(y[sel].mean() * 100, 1), "n": int(sel.sum())})

    by_min = []
    cf_min = {row["minute"]: row for row in m["metrics_by_minute"]["crossfit"]}
    g = df[df["minute"] <= MAX_MINUTE].groupby("minute")
    for minute, grp in g:
        row = cf_min.get(int(minute), {})
        by_min.append({"m": int(minute), "acc": r(grp["model_right"].mean() * 100, 1),
                       "nw": r(grp["nw_right"].mean() * 100, 1),
                       "auc": r(row.get("roc_auc", float("nan")), 3), "rows": int(len(grp))})

    base_rate = y.mean()
    brier = float(np.mean((p - y) ** 2))
    return {
        "method": m.get("method"), "hero_encoding": m.get("hero_encoding"), "generated_at": m.get("generated_at"),
        "matches": int(m["match_count"]), "rows": int(len(df)), "folds": 5,
        "accuracy": r(cf["accuracy"] * 100, 1), "auc": r(cf["roc_auc"], 3), "brier": r(cf["brier_score"], 3),
        "log_loss": r(cf["log_loss"], 3), "ece": r(cf["ece_20"] * 100, 1),
        "check": {"accuracy": r(df["model_right"].mean() * 100, 1), "auc": r(auc(y, p), 3), "brier": r(brier, 3)},
        "baselines": {"coin": 50.0, "radiant": r(max(base_rate, 1 - base_rate) * 100, 1),
                      "nw_lead": r(nw_right.mean() * 100, 1),
                      "brier_climate": r(base_rate * (1 - base_rate), 3)},
        "calibration": cal, "by_minute": by_min,
    }


STRATZ_QUERY = """query($h: Short!) { heroStats { itemFullPurchase(heroId: $h, bracketBasicIds: [DIVINE_IMMORTAL]) {
  itemId instance time matchCount winCount week } } }"""


def stratz_section(data: Path) -> dict:
    sys.path.insert(0, str(ROOT / "src"))
    from dotenv import load_dotenv

    load_dotenv(data.parent / ".env")  # the main checkout's .env when --data points there (worktrees have none)
    from stratz_source import StratzClient

    site = json.loads(SITE_JSON.read_text(encoding="utf-8"))
    consts = json.loads((data.parent / "data" / "constants" / "items.json").read_text(encoding="utf-8")) \
        if (data.parent / "data" / "constants" / "items.json").exists() \
        else json.loads((DATA_DIR / "constants" / "items.json").read_text(encoding="utf-8"))
    id_key = {v["id"]: k for k, v in consts.items() if isinstance(v, dict) and "id" in v}
    wanted = {row["key"] for row in site["build"]["any"]}
    client = StratzClient()
    games, wins, weeks = {}, {}, set()
    timing: dict[str, dict[int, list[int]]] = {}
    for h in site["heroes"]:
        hid = int(h["id"])
        try:
            rows = client.query(STRATZ_QUERY, {"h": hid})["heroStats"]["itemFullPurchase"] or []
        except Exception as exc:  # one hero failing shouldn't sink the whole check
            print(f"hero {hid}: {exc}", file=sys.stderr)
            continue
        for row in rows:
            key = id_key.get(row["itemId"])
            if key not in wanted or row.get("instance", 0) != 0:
                continue
            weeks.add(row.get("week"))
            games[key] = games.get(key, 0) + int(row["matchCount"] or 0)
            wins[key] = wins.get(key, 0) + int(row["winCount"] or 0)
            t = timing.setdefault(key, {})
            cell = t.setdefault(int(row["time"] or 0), [0, 0])
            cell[0] += int(row["matchCount"] or 0)
            cell[1] += int(row["winCount"] or 0)
        time.sleep(0.2)
    items = {k: {"games": games[k], "wr": r(wins[k] / games[k] * 100, 2)} for k in games if games[k]}
    curves = {k: sorted([m, c[0], r(c[1] / c[0] * 100, 1)] for m, c in t.items() if c[0])
              for k, t in timing.items() if k in ("bfury", "radiance", "black_king_bar", "blink", "hand_of_midas")}
    return {"source": "STRATZ public hero stats (heroStats.itemFullPurchase)", "bracket": "Divine and Immortal",
            "weeks": sorted(w for w in weeks if w is not None), "fetched": datetime.now(timezone.utc).date().isoformat(),
            "items": items, "curves": curves}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DATA_DIR)
    ap.add_argument("--stratz", action="store_true", help="also run the STRATZ cross-check (127 API calls)")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    old = json.loads(a.out.read_text(encoding="utf-8")) if a.out.exists() else {}
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": model_section(a.data)}
    out["stratz"] = stratz_section(a.data) if a.stratz else old.get("stratz")
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    mm = out["model"]
    print(f"accuracy {mm['accuracy']} (check {mm['check']['accuracy']}), AUC {mm['auc']} (check {mm['check']['auc']}), "
          f"net worth baseline {mm['baselines']['nw_lead']}, rows {mm['rows']:,}")
    if out["stratz"]:
        print(f"STRATZ items: {len(out['stratz']['items'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
