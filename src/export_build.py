"""Add the 5-minute build data to site.json: 1st/2nd/3rd core item tables and timing curves.

    python src/export_build.py
    python src/export_build.py --scored W/wpa/scored_actions.csv --actions W/wpa/actions.csv --site-stats W/stats/site.json

Run after web/scripts/export_data.py (which rewrites site.json from scratch).
Reads every scored core-item purchase and its core order (1 = first core item),
and writes one new key, "build", into site.json:

- order["1"|"2"|"3"]: the 1st, 2nd and 3rd core item, all heroes ("overall")
  and per hero ("by_hero"), in the same row shape as site.json's other tables.
- curves: dW against the minute the item was bought, per item ("item") and per
  hero + item ("hero_item"). Each point is [minute, dW, low, high, buys].
- rule: the core item rule used (config/core_items.json, default 2,000+ gold,
  --min-cost to change it) and "moved", the share of old 1st items it re-ranked.
  Core order is recomputed per player under that rule (src/core_items.py).
- first_item: the old view, the 1st item under the extraction rule (1,900+ plus
  Drum, Vanguard, Veil, Distiller, Mekansm), for the site's toggle.
- any / cards: every core buy per item whatever its order, and each item's
  clearest best and worst heroes, for the item report card.

Every number is the 5-minute window (win chance 5 minutes after the buy minus
at the buy): about 2.3x tighter than "until sold or game end", and the same
window the draft tool uses. Ranges are match-clustered 95% intervals. Only
aggregates go out: no match IDs or player data.
"""

from __future__ import annotations

import os
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from core_items import item_costs, moved, rerank, rule as core_rule
from scored_fill import fill_game_end
from wpa_breakdown import clustered_ci

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
SCORED = DATA_DIR / "wpa" / "scored_actions.csv"
ACTIONS = DATA_DIR / "wpa" / "actions.csv"
SITE_STATS = ROOT / "web" / "public" / "stats" / "site.json"
CONSTANTS = DATA_DIR / "constants" / "items.json"

CDN = "https://cdn.cloudflare.steamstatic.com"   # same as web/scripts/export_data.py
ORDERS = (1, 2, 3)
MIN_ROW_BUYS = 15        # same floor as export_data.MIN_HERO_ITEM_BUYS
MIN_POINT_BUYS = 50      # a curve point needs this many buys
MIN_CURVE_POINTS = 3     # fewer points is not a curve
# Purchase-minute bins for the curves, narrow where most core items are bought.
# The x value of a point is the bin's median minute.
BIN_EDGES = [0, 10, 12, 14, 16, 18, 20, 23, 26, 30, 35, 40, 45, 50, 60, 999]
CARD_HERO_BUYS = 100     # a hero needs this many buys of an item to be on its report card
CARD_HEROES = 3          # best and worst heroes shown per item


def pct(v: float) -> float | None:
    return None if v is None or not np.isfinite(v) else round(float(v) * 100, 2)


def load(scored_path: Path, actions_path: Path, costs: dict | None = None, rule: dict | None = None) -> pd.DataFrame:
    """Scored buys with their core order. With costs and rule, core_order is re-ranked under
    that rule (NaN = no longer core) and the extraction order is kept as first_order."""
    scored = pd.read_csv(scored_path, dtype={"action_id": str}, usecols=[
        "action_id", "match_id", "team", "radiant_win", "hero_id", "item_key",
        "purchase_time", "p_team_start", "delta_w_5m"])
    scored = fill_game_end(scored, scored_path.parent / "minute_wp.csv")   # games that ended inside 5 min
    if not actions_path.exists():
        raise SystemExit(f"{actions_path} not found: it holds each buy's core order")
    order = pd.read_csv(actions_path, dtype={"action_id": str},
                        usecols=["action_id", "match_id", "player_slot", "item_key", "purchase_time", "core_order"])
    order = apply_rule(order.dropna(subset=["core_order"]), costs, rule)
    keep = [c for c in ("action_id", "core_order", "first_order") if c in order]
    return prepare(scored.merge(order[keep], on="action_id", how="left"))


def apply_rule(order: pd.DataFrame, costs: dict | None, rule: dict | None) -> pd.DataFrame:
    """Re-rank every accepted core buy (scored or not) under the rule, so a player's
    2nd item is 2nd even when their 1st had no 5-minute dW."""
    if costs is None or rule is None:
        return order
    return order.assign(first_order=order["core_order"], core_order=rerank(order, costs, rule))


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """Buys with a 5-minute dW, plus won (0/1) for the buyer's team."""
    frame = frame.dropna(subset=["delta_w_5m"]).copy()
    frame["dw"] = frame["delta_w_5m"].astype(float)
    radiant = frame["team"].str.lower().eq("radiant")
    frame["won"] = np.where(radiant, frame["radiant_win"], 1 - frame["radiant_win"]).astype(float)
    frame["hero_id"] = frame["hero_id"].astype(int)
    return frame


def row(key: str, g: pd.DataFrame) -> dict:
    dw, lo, hi = clustered_ci(g["dw"], g["match_id"])
    if len(g) < 2:
        lo = hi = None
    return {"key": key, "dw": pct(dw), "lo": pct(lo), "hi": pct(hi),
            "wr": pct(g["won"].mean()), "w0": pct(g["p_team_start"].mean()),
            "n": int(len(g)), "matches": int(g["match_id"].nunique())}


def table(frame: pd.DataFrame, min_buys: int = MIN_ROW_BUYS) -> list[dict]:
    rows = [row(key, g) for key, g in frame.groupby("item_key") if len(g) >= min_buys]
    return sorted(rows, key=lambda r: -r["dw"])


def order_tables(frame: pd.DataFrame) -> dict[str, dict]:
    out = {}
    for order in ORDERS:
        part = frame[frame["core_order"] == order]
        by_hero = {str(hid): rows for hid, g in part.groupby("hero_id") if (rows := table(g))}
        out[str(order)] = {"overall": table(part, 1), "by_hero": by_hero}
    return out


def bins(g: pd.DataFrame) -> list[tuple]:
    """(minute interval, its buys) per purchase-minute bin with enough buys."""
    g = g.assign(minute=g["purchase_time"].astype(float) / 60)
    cut = pd.cut(g["minute"], BIN_EDGES, right=False)
    return [(iv, b) for iv, b in g.groupby(cut, observed=True) if len(b) >= MIN_POINT_BUYS]


def curve(g: pd.DataFrame) -> list[list]:
    """[minute, dW, low, high, buys] per purchase-minute bin with enough buys."""
    points = []
    for _, b in bins(g):
        dw, lo, hi = clustered_ci(b["dw"], b["match_id"])
        points.append([round(float(b["minute"].median()), 1), pct(dw), pct(lo), pct(hi), int(len(b))])
    return points if len(points) >= MIN_CURVE_POINTS else []


def curves(frame: pd.DataFrame) -> dict[str, dict]:
    item = {key: c for key, g in frame.groupby("item_key") if (c := curve(g))}
    hero_item = {f"{hid}:{key}": c for (hid, key), g in frame.groupby(["hero_id", "item_key"])
                 if len(g) >= MIN_POINT_BUYS * MIN_CURVE_POINTS and (c := curve(g))}
    return {"item": item, "hero_item": hero_item}


def curve_edges(frame: pd.DataFrame, found: dict) -> dict[str, dict]:
    """[low, high] minute of each curve point's bin, same keys and order; high None = open-ended."""
    def edges(g: pd.DataFrame) -> list[list]:
        return [[int(iv.left), None if iv.right == BIN_EDGES[-1] else int(iv.right)] for iv, _ in bins(g)]

    return {"item": {key: edges(g) for key, g in frame.groupby("item_key") if key in found["item"]},
            "hero_item": {name: edges(g) for (hid, key), g in frame.groupby(["hero_id", "item_key"])
                          if (name := f"{hid}:{key}") in found["hero_item"]}}


def first_item(frame: pd.DataFrame) -> dict:
    """The old 1st item (extraction rule) overall and per hero, for the site's toggle."""
    part = frame[frame["first_order"] == 1]
    return {"overall": table(part, 1),
            "by_hero": {str(hid): rows for hid, g in part.groupby("hero_id") if (rows := table(g))}}


def cards(core: pd.DataFrame) -> dict[str, dict]:
    """Per item: the heroes it clearly helps most and hurts most, any core order.
    Each entry is [hero_id, dW, low, high, buys]; only heroes with CARD_HERO_BUYS buys
    whose range is clear of zero."""
    out: dict[str, dict] = {}
    for key, g in core.groupby("item_key"):
        rows = []
        for hid, h in g.groupby("hero_id"):
            if len(h) >= CARD_HERO_BUYS:
                r = row(str(hid), h)
                rows.append([int(hid), r["dw"], r["lo"], r["hi"], r["n"]])
        best = sorted((r for r in rows if r[2] is not None and r[2] > 0), key=lambda r: -r[1])[:CARD_HEROES]
        worst = sorted((r for r in rows if r[3] is not None and r[3] < 0), key=lambda r: r[1])[:CARD_HEROES]
        if best or worst:
            out[key] = {"best": best, "worst": worst}
    return out


def build(frame: pd.DataFrame, rule: dict | None = None) -> dict:
    """The build key. With first_order in frame (a rule was applied) it adds the rule, the
    old 1st-item view and the report card data. Rows with core_order NaN are not core."""
    core = frame.dropna(subset=["core_order"])
    out = {"window": "5m", "buys": int(len(core)), "orders": list(ORDERS),
           "order": order_tables(core), "curves": curves(core)}
    out["curves"]["edges"] = curve_edges(core, out["curves"])
    if "first_order" in frame:
        out["rule"] = {**(rule or {}), "moved": round(moved(frame["first_order"], frame["core_order"]), 4)}
        out["first_item"] = first_item(frame)
        out["any"] = table(core, 1)
        out["cards"] = cards(core)
    return out


def add_missing_items(items: dict, rows: list[dict], constants: Path) -> None:
    """Name, cost and picture for core items site.json doesn't list. export_data.py only lists items that
    were somebody's first core item, which an item built from counted parts (Octarine Core) never is."""
    known = json.loads(Path(constants).read_text(encoding="utf-8"))
    for key in (r["key"] for r in rows if r["n"] >= MIN_ROW_BUYS):
        meta = known.get(key) or {}
        if key not in items and meta.get("dname"):
            img = meta.get("img")
            items[key] = {"name": meta["dname"], "cost": meta.get("cost"), "img": CDN + img.split("?")[0] if img else None}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scored", default=str(SCORED))
    ap.add_argument("--actions", default=str(ACTIONS))
    ap.add_argument("--site-stats", default=str(SITE_STATS))
    ap.add_argument("--constants", default=str(CONSTANTS), help="OpenDota items.json, for item costs")
    ap.add_argument("--min-cost", type=int, default=None,
                    help="core items cost this much or more (default: config/core_items.json, 2000)")
    args = ap.parse_args()
    stats_path = Path(args.site_stats)
    site = json.loads(stats_path.read_text(encoding="utf-8"))
    rule = core_rule(args.min_cost)
    data = build(load(Path(args.scored), Path(args.actions), item_costs(Path(args.constants)), rule), rule)
    add_missing_items(site["items"], data["any"], Path(args.constants))
    # Curves only for items the site knows (it has names and pictures for those).
    known = set(site["items"])
    for part in (data["curves"], data["curves"]["edges"]):
        part["item"] = {k: v for k, v in part["item"].items() if k in known}
        part["hero_item"] = {k: v for k, v in part["hero_item"].items() if k.split(":", 1)[1] in known}
    for part in [*data["order"].values(), data["first_item"]]:
        part["overall"] = [r for r in part["overall"] if r["key"] in known]
        part["by_hero"] = {h: kept for h, rows in part["by_hero"].items() if (kept := [r for r in rows if r["key"] in known])}
    data["any"] = [r for r in data["any"] if r["key"] in known]
    data["cards"] = {k: v for k, v in data["cards"].items() if k in known}
    site["build"] = data
    stats_path.write_text(json.dumps(site, separators=(",", ":")), encoding="utf-8")
    rows = {o: sum(len(v) for v in p["by_hero"].values()) for o, p in data["order"].items()}
    print(f"Wrote build data to {stats_path} ({stats_path.stat().st_size // 1024} KB): {data['buys']:,} buys, "
          f"hero/item rows by order {rows}, curves: {len(data['curves']['item'])} items, "
          f"{len(data['curves']['hero_item'])} hero/item pairs. Core items: {rule['min_cost']:,}+ gold, "
          f"{data['rule']['moved']:.1%} of old 1st items re-ranked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
