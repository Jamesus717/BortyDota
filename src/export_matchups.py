"""Hero vs hero numbers for the "best and worst matchups" block on hero pages.

    python src/export_matchups.py     # -> web/public/stats/matchups.json

For every match in data/snapshots.csv we know both drafts and who won. For hero
H and enemy hero E we count the games where H and E were on opposite teams and
how often H's team won. Output is aggregated only: no match ids, no player data.

- Only pairs with at least `min_support` games are written (the same minimum as
  the item tables, read from site.json). That keeps the file small and means a
  thin pair can never be shown as a counter.
- Each pair carries a 95% Wilson range for H's win rate against E. The page
  calls E a counter only if that whole range sits below H's overall win rate
  (and a good matchup if it sits above), like the ΔW verdicts.

Win rate here is the team's win rate with H in the game, not ΔW: it mixes in
player skill and the rest of the draft, and the page says so.
"""

from __future__ import annotations

import os
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
SNAPSHOTS = DATA_DIR / "snapshots.csv"
SITE_STATS = ROOT / "web" / "public" / "stats" / "site.json"
OUTPUT = ROOT / "web" / "public" / "stats" / "matchups.json"
DEFAULT_MIN = 100
Z = 1.96
SLOTS = [f"hero_{s}{i}" for s in "rd" for i in range(5)]


def wilson(wins: int, n: int, z: float = Z) -> tuple[float, float]:
    """95% range for a win rate (0..1). Stays inside 0..1 even for tiny samples."""
    if n <= 0:
        return 0.0, 1.0
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def pair_counts(drafts: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(per-hero games and wins, per hero-vs-enemy games and wins) from one row per match."""
    hero_parts, pair_parts = [], []
    for side, me, enemy in ((1, "r", "d"), (0, "d", "r")):
        won = (drafts["radiant_win"].astype(int) == side).astype(int).to_numpy()
        mine = [drafts[f"hero_{me}{i}"].to_numpy() for i in range(5)]
        theirs = [drafts[f"hero_{enemy}{j}"].to_numpy() for j in range(5)]
        for a in mine:
            hero_parts.append(pd.DataFrame({"h": a, "w": won}))
            for b in theirs:
                pair_parts.append(pd.DataFrame({"h": a, "e": b, "w": won}))
    heroes = pd.concat(hero_parts).dropna().astype(int).groupby("h")["w"].agg(n="size", wins="sum")
    pairs = pd.concat(pair_parts).dropna().astype(int).groupby(["h", "e"])["w"].agg(n="size", wins="sum")
    return heroes, pairs


def build(drafts: pd.DataFrame, min_support: int, scope: dict | None = None) -> dict:
    heroes, pairs = pair_counts(drafts)
    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": scope or {},
        "totals": {"matches": int(len(drafts)), "min_support": int(min_support)},
        "method": {"ci": "95% Wilson range for the hero's win rate against the enemy hero",
                   "units": "percent; hero entry is [games, win rate], pair is [games, win rate, low, high]"},
        "hero": {},
    }
    for (h, e), row in pairs[pairs["n"] >= min_support].iterrows():
        lo, hi = wilson(int(row["wins"]), int(row["n"]))
        base = heroes.loc[h]
        entry = out["hero"].setdefault(str(h), {"all": [int(base["n"]), round(base["wins"] / base["n"] * 100, 1)], "vs": {}})
        entry["vs"][str(e)] = [int(row["n"]), round(row["wins"] / row["n"] * 100, 1), round(lo * 100, 1), round(hi * 100, 1)]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Export hero vs hero win rates")
    ap.add_argument("--snapshots", default=str(SNAPSHOTS))
    ap.add_argument("--site-stats", default=str(SITE_STATS))
    ap.add_argument("--output", default=str(OUTPUT))
    args = ap.parse_args()
    drafts = (pd.read_csv(args.snapshots, usecols=["match_id", "radiant_win", *SLOTS])
              .drop_duplicates("match_id"))
    site_path = Path(args.site_stats)
    site = json.loads(site_path.read_text(encoding="utf-8")) if site_path.exists() else {}
    min_support = site.get("totals", {}).get("min_support", DEFAULT_MIN)
    out = build(drafts, min_support, site.get("scope"))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    pairs = sum(len(v["vs"]) for v in out["hero"].values())
    print(f"matchups.json: {len(out['hero'])} heroes, {pairs} matchups with {min_support}+ games, "
          f"{output.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
