"""The site's core item rule: which buys count as core, and their 1st/2nd/3rd rank.

Extraction (config/phase1.json, src/extract_all_purchases.py) keeps every
assembled item worth 1,900+ gold plus a short include list (Drum, Vanguard,
Veil, Distiller, Mekansm, Blink), and numbers them in buy order (core_order).
That still lets cheap pickups like Mask of Madness or Drum take the "1st core
item" slot. This module applies a stricter, configurable rule on top
(config/core_items.json, default 2,000+ gold) and re-ranks each player's
remaining core buys 1st, 2nd, 3rd by purchase time, the way Coachless does.

It can only tighten the extraction rule: anything cheaper was never extracted
or scored, so a min_cost under 1,900 adds nothing (rule() warns about it).

    from core_items import rule, rerank
    r = rule(min_cost=2500)
    frame["core_order"] = rerank(frame, costs, r)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Mapping

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "core_items.json"
EXTRACT_CONFIG = ROOT / "config" / "phase1.json"
PLAYER = ["match_id", "player_slot"]


def rule(min_cost: int | None = None, path: Path = CONFIG) -> dict:
    """The core item rule from config/core_items.json, with an optional min_cost override."""
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {"min_cost": int(cfg["min_cost"] if min_cost is None else min_cost),
           "include": list(cfg.get("include", [])), "exclude": list(cfg.get("exclude", []))}
    floor = extract_floor()
    if floor is not None and out["min_cost"] < floor:
        print(f"warning: min_cost {out['min_cost']} is under the extraction floor {floor}; "
              f"cheaper items were never scored, so this is the same as {floor}", file=sys.stderr)
    return out


def extract_floor(path: Path = EXTRACT_CONFIG) -> int | None:
    try:
        return int(json.loads(Path(path).read_text(encoding="utf-8"))["core_items"]["min_cost"])
    except (OSError, KeyError, ValueError):
        return None


def is_core(key: str, cost: float | None, r: Mapping) -> bool:
    """True if a buy of this item counts as core under rule r."""
    if key in r["exclude"]:
        return False
    if key in r["include"]:
        return True
    return cost is not None and cost == cost and cost >= r["min_cost"]


def rerank(frame: pd.DataFrame, costs: Mapping[str, float], r: Mapping) -> pd.Series:
    """New core order per buy (1 = the player's first core item under rule r), NaN for buys that are no longer core.

    frame needs match_id, player_slot, item_key and purchase_time, and only the
    buys that already count as core under the extraction rule (one row per buy).
    Ties in purchase_time keep the old core_order, then the row order.
    """
    keep = frame["item_key"].map(lambda k: is_core(k, costs.get(k), r))
    core = frame[keep]
    by = ["purchase_time"] + (["core_order"] if "core_order" in core else [])
    ordered = core.sort_values(by, kind="mergesort")
    rank = ordered.groupby(PLAYER, sort=False).cumcount() + 1
    return rank.reindex(frame.index).astype(float).rename("core_order")


def moved(old: pd.Series, new: pd.Series) -> float:
    """Share of the old 1st core items that are no longer 1st under the new rule."""
    first = old == 1
    return float((new[first] != 1).mean()) if first.any() else 0.0


def item_costs(constants: Path) -> dict[str, float]:
    """Item key -> gold cost from OpenDota's items.json."""
    items = json.loads(Path(constants).read_text(encoding="utf-8"))
    return {k: v.get("cost") for k, v in items.items() if isinstance(v, dict)}
