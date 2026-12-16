"""Sanity report on a pulled match folder (7.42a test pull and later).

    python src/pull_report.py                    # data/matches, prints JSON
    python src/pull_report.py --output data/logs/pull_report.json

Checks the things the patch window and rank floor promise:
- every game started inside config/patch_window.json's window
- 0 buys of items removed in this patch (a leak of older games would show here)
- every match's average rank_tier rounds to >= the floor (62 = Ancient 2), the
  same rule collect_matches.py applies (61.5 counts as Ancient 2)
Plus coverage: source mix, rank mix, game length, heroes covered, games per
hero x position, position fill rate, facet (hero_variant) non-zero rate.
"""

from __future__ import annotations

import os
import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median

from match_filters import average_rank_tier

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
RANK_FLOOR = 62
POSITION_MIN_GAMES = 300


def report(matches_dir: Path, window: dict) -> dict:
    lo = int(window.get("min_start_time") or 0)
    hi = window.get("max_start_time")
    removed = set(window.get("removed_items", []))
    sources: Counter[str] = Counter()
    hero_games: Counter[int] = Counter()
    hero_pos: Counter[tuple[int, int]] = Counter()
    removed_buys: Counter[str] = Counter()
    durations, ranks, out_of_window, below_floor, no_rank = [], [], [], [], []
    players = with_position = facet_nonzero = 0
    for path in sorted(matches_dir.glob("*.json")):
        match = json.loads(path.read_text(encoding="utf-8"))
        mid = match.get("match_id")
        start = int(match.get("start_time") or 0)
        if start < lo or (hi is not None and start >= int(hi)):
            out_of_window.append(mid)
        sources[str(match.get("source", "opendota"))] += 1
        durations.append(int(match.get("duration") or 0) / 60)
        r = average_rank_tier(match)
        if r is None:
            no_rank.append(mid)
        else:
            ranks.append(r)
            if round(r) < RANK_FLOOR:
                below_floor.append(mid)
        for p in match.get("players", []):
            players += 1
            hero = int(p.get("hero_id") or 0)
            hero_games[hero] += 1
            pos = p.get("position")
            if isinstance(pos, int) and 1 <= pos <= 5:
                with_position += 1
                hero_pos[(hero, pos)] += 1
            if p.get("hero_variant"):
                facet_nonzero += 1
            for buy in p.get("purchase_log") or []:
                if isinstance(buy, dict) and buy.get("key") in removed:
                    removed_buys[buy["key"]] += 1
    n = len(durations)
    lengths = Counter("<25" if d < 25 else "25-35" if d < 35 else "35-45" if d < 45 else "45+" for d in durations)
    return {
        "matches": n,
        "window": {"from": window.get("min_start_time_iso"), "to": window.get("max_start_time")},
        "checks": {
            "out_of_window": len(out_of_window), "out_of_window_ids": out_of_window[:20],
            "removed_item_buys": dict(removed_buys), "removed_item_buys_total": sum(removed_buys.values()),
            "below_rank_floor": len(below_floor), "below_rank_floor_ids": below_floor[:20],
            "no_rank_data": len(no_rank),
            "pass": not out_of_window and not removed_buys and not below_floor,
        },
        "sources": {k: round(100 * v / n, 1) for k, v in sources.items()} if n else {},
        "rank": {"min_avg": round(min(ranks), 1), "mean_avg": round(mean(ranks), 1),
                 "max_avg": round(max(ranks), 1)} if ranks else None,
        "minutes": {"median": round(median(durations), 1), "mix": dict(lengths)} if n else None,
        "heroes_covered": len([h for h in hero_games if h]),
        "hero_games": {"min": min(hero_games.values(), default=0), "median": median(hero_games.values()) if hero_games else 0,
                       "max": max(hero_games.values(), default=0)},
        "position_fill_pct": round(100 * with_position / players, 1) if players else 0,
        "hero_positions_ge_300": sum(1 for v in hero_pos.values() if v >= POSITION_MIN_GAMES),
        "hero_positions_ge_100": sum(1 for v in hero_pos.values() if v >= 100),
        "facet_nonzero_pct": round(100 * facet_nonzero / players, 2) if players else 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--matches-dir", default=str(DATA_DIR / "matches"))
    ap.add_argument("--window", default=str(ROOT / "config" / "patch_window.json"))
    ap.add_argument("--output", default="")
    args = ap.parse_args()
    result = report(Path(args.matches_dir), json.loads(Path(args.window).read_text(encoding="utf-8")))
    text = json.dumps(result, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0 if result["checks"]["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
