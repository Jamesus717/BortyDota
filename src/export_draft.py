"""Data for the 5v5 draft tool: what to buy on your hero against these enemies.

    python src/export_draft.py        # -> web/public/stats/draft.json
    python src/export_draft.py --scored W/wpa/scored_actions.csv --snapshots W/snapshots.csv --output W/stats/draft.json

Uses every scored core-item purchase (data/wpa/scored_actions.csv, cross-fit,
hero-bag model) and the 5-minute dW window, which is about 2.3x less noisy than
"until sold or game end".

The score for item I on hero H against enemies E1..E5 is additive:

    score = base(H, I) + sum over enemies of vs(I, E)

- base(H, I): the hero's mean dW for the item, shrunk toward the item's
  all-hero mean (itself shrunk toward 0 with K_ITEM, so a rare item can't
  lend a big number to every hero). With n buys it moves n / (n + K_HERO) of the way, so a hero
  with 20 buys mostly shows the all-hero number and one with 2,000 its own.
- vs(I, E): how much better or worse the item does when E is on the enemy
  team, measured on what's left after base(H, I) less the item's own average
  leftover, shrunk toward 0 with K_ENEMY. Small samples give ~0, so the tool never invents a counter.

Sample sizes ride along so the page can say how sure each number is.
Not cause and effect: player skill and the rest of the draft still mix in.
"""

from __future__ import annotations

import os
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from scored_fill import fill_game_end

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
SCORED = DATA_DIR / "wpa" / "scored_actions.csv"
SNAPSHOTS = DATA_DIR / "snapshots.csv"
CONSTANTS = DATA_DIR / "constants"
SITE_STATS = ROOT / "web" / "public" / "stats" / "site.json"
OUTPUT = ROOT / "web" / "public" / "stats" / "draft.json"
CDN = "https://cdn.cloudflare.steamstatic.com"

K_ITEM = 100      # buys at which an item's all-hero mean counts half
K_HERO = 60       # buys at which a hero's own number counts half
K_ENEMY = 250     # buys at which an enemy adjustment counts half
MIN_HERO_BUYS = 15
MIN_ENEMY_BUYS = 20
SLOTS = [f"hero_{s}{i}" for s in "rd" for i in range(5)]


def tenths(value: float) -> int:
    """dW (0..1) as tenths of a percentage point, to keep the JSON small."""
    return int(round(float(value) * 1000))


def clean_img(path: str | None) -> str:
    return f"{CDN}{path.split('?')[0]}" if path else ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Export data for the 5v5 draft tool")
    ap.add_argument("--scored", default=str(SCORED))
    ap.add_argument("--snapshots", default=str(SNAPSHOTS))
    ap.add_argument("--site-stats", default=str(SITE_STATS))
    ap.add_argument("--output", default=str(OUTPUT))
    args = ap.parse_args()
    output = Path(args.output)
    scored = pd.read_csv(args.scored, usecols=["match_id", "team", "hero_id", "item_key", "delta_w_5m",
                                          "radiant_win", "p_team_start", "purchase_time"])
    scored = fill_game_end(scored, Path(args.scored).parent / "minute_wp.csv")   # games that ended inside 5 min
    scored = scored.dropna(subset=["delta_w_5m"])
    scored["dw"] = scored["delta_w_5m"].astype(float)
    radiant = scored["team"].str.lower().eq("radiant")
    scored["won"] = np.where(radiant, scored["radiant_win"], 1 - scored["radiant_win"])

    drafts = (pd.read_csv(args.snapshots, usecols=["match_id", *SLOTS])
              .drop_duplicates("match_id").set_index("match_id"))

    # Item means over all heroes, then each hero's shrunk base.
    item_stats = scored.groupby("item_key")["dw"].agg(["sum", "size"])
    item_mean = item_stats["sum"] / (item_stats["size"] + K_ITEM)
    hero_item = scored.groupby(["hero_id", "item_key"]).agg(
        n=("dw", "size"), dw=("dw", "mean"), wr=("won", "mean"), w0=("p_team_start", "mean"),
        minute=("purchase_time", "median")).reset_index()
    prior = hero_item["item_key"].map(item_mean)
    hero_item["base"] = (hero_item["n"] * hero_item["dw"] + K_HERO * prior) / (hero_item["n"] + K_HERO)
    base = hero_item.set_index(["hero_id", "item_key"])["base"]

    # Residual after the hero's own base, credited to each of the 5 enemies.
    scored["resid"] = scored["dw"] - base.reindex(
        pd.MultiIndex.from_arrays([scored["hero_id"], scored["item_key"]])).to_numpy()
    rows = scored[["match_id", "team", "item_key", "resid"]].join(drafts, on="match_id")
    # One row per (buy, enemy) as plain numbers: item names as codes, or 8.4M buys do not fit in RAM.
    codes, keys = pd.factorize(rows["item_key"], sort=True)
    team, resid = rows["team"].str.lower(), rows["resid"].to_numpy()
    parts = []
    for side, enemy in (("radiant", "d"), ("dire", "r")):
        mine = (team == side).to_numpy()
        heroes = rows.loc[mine, [f"hero_{enemy}{i}" for i in range(5)]].to_numpy(dtype=float)
        parts.append((np.tile(codes[mine], 5), heroes.ravel(order="F"), np.tile(resid[mine], 5)))
    del rows, team
    code, enemy, resid = (np.concatenate(column) for column in zip(*parts))
    del parts
    ok = (code >= 0) & ~np.isnan(enemy) & ~np.isnan(resid)
    long = pd.DataFrame({"item_key": code[ok].astype(np.int16), "enemy": enemy[ok].astype(np.int16),
                         "resid": resid[ok]}, copy=False)
    del code, enemy, resid, ok
    vs = long.groupby(["item_key", "enemy"]).agg(n=("resid", "size"), total=("resid", "sum")).reset_index()
    # The shrunk base leaves a mean per item behind: not a counter effect, and 5 enemies would count it 5 times.
    item = vs.groupby("item_key")[["total", "n"]].transform("sum")
    vs["total"] -= vs["n"] * item["total"] / item["n"]
    vs["item_key"] = keys.take(vs["item_key"])
    vs["lift"] = vs["total"] / (vs["n"] + K_ENEMY)
    vs = vs[vs["n"] >= MIN_ENEMY_BUYS]

    items_const = json.loads((CONSTANTS / "items.json").read_text(encoding="utf-8"))
    heroes_const = json.loads((CONSTANTS / "heroes.json").read_text(encoding="utf-8"))
    used_items = sorted(set(hero_item["item_key"]))
    site_stats = Path(args.site_stats)
    site = json.loads(site_stats.read_text(encoding="utf-8")) if site_stats.exists() else {}
    slug = {h["id"]: h["slug"] for h in site.get("heroes", [])}

    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": site.get("scope", {}),
        "totals": {"matches": int(scored["match_id"].nunique()), "buys": int(len(scored))},
        "method": {"window": "5 min after purchase", "k_item": K_ITEM, "k_hero": K_HERO, "k_enemy": K_ENEMY,
                   "units": "dW values are tenths of a percentage point"},
        "heroes": sorted(([int(h["id"]), h["localized_name"],
                           slug.get(str(h["id"]), h["name"].replace("npc_dota_hero_", "").replace("_", "-")),
                           clean_img(h.get("img"))] for h in heroes_const.values()), key=lambda h: h[1]),
        "items": {k: [items_const[k].get("dname", k), clean_img(items_const[k].get("img")),
                      items_const[k].get("cost")] for k in used_items if k in items_const},
        "item_all": {k: [tenths(item_mean[k]), int(item_stats.loc[k, "size"])] for k in used_items},
        "hero": {},
        "vs": {},
    }
    for row in hero_item[hero_item["n"] >= MIN_HERO_BUYS].itertuples():
        out["hero"].setdefault(str(int(row.hero_id)), {})[row.item_key] = [
            tenths(row.base), int(row.n), tenths(row.dw), round(float(row.wr) * 100, 1),
            round(float(row.w0) * 100, 1), round(float(row.minute) / 60, 1)]
    for row in vs.itertuples():
        out["vs"].setdefault(row.item_key, {})[str(row.enemy)] = [tenths(row.lift), int(row.n)]

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    spread = vs["lift"].abs()
    print(f"draft.json: {len(out['hero'])} heroes, {len(used_items)} items, {len(vs)} enemy adjustments "
          f"(median |adj| {spread.median() * 100:.2f} pts, max {spread.max() * 100:.1f}), "
          f"{output.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
