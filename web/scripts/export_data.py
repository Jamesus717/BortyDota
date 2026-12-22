"""Export the pipeline results into one small JSON file for the website.

    python web/scripts/export_data.py

Reads data/wpa/results.json, the model metrics, scored actions and OpenDota
constants; writes web/public/stats/site.json. Only aggregated numbers go out:
no match IDs, player data or raw API responses.

DOTAWPA_DATA and DOTAWPA_SITE_STATS point it at another workspace (used by
pipeline/patch_day.py for dry runs). If data/wpa/scored_first_core.csv exists
(made by patch_day.py from every-purchase scoring) the first-core pages use it.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DATA = Path(os.environ.get("DOTAWPA_DATA", DATA_DIR))
CONSTANTS = DATA_DIR / "constants"
CORE_MIN_COST = json.loads((ROOT / "config" / "core_items.json").read_text(encoding="utf-8"))["min_cost"]
OUT = Path(os.environ.get("DOTAWPA_SITE_STATS", ROOT / "web" / "public" / "stats" / "site.json"))
CDN = "https://cdn.cloudflare.steamstatic.com"
MIN_HERO_ITEM_BUYS = 15     # below this a hero/item row is pure noise
MIN_CONTEXT_BUYS = 15


def pct(v):
    return None if v is None else round(v * 100, 2)


def clean_img(path):
    return CDN + path.split("?")[0] if path else None


def item_row(r):
    lo, hi = r["delta_w_bootstrap_95_ci"]
    return {
        "key": r["item_key"],
        "dw": pct(r["match_balanced_delta_w"]),
        "lo": pct(lo),
        "hi": pct(hi),
        "wr": pct(r["win_rate"]),
        "w0": pct(r["mean_initial_win_probability"]),
        "n": r["sample_size"],
        "matches": r["match_count"],
    }


def data_window(rows, patches):
    """Which patches and dates the scored rows cover. Aggregates only: no match ids.
    rows: dicts with match_start_time (unix seconds) and patch (id); patches: the patch.json list."""
    ids, lo, hi = set(), None, None
    for r in rows:
        if r.get("patch") not in (None, ""):
            ids.add(int(r["patch"]))
        t = r.get("match_start_time")
        if t not in (None, ""):
            t = int(float(t))
            lo = t if lo is None else min(lo, t)
            hi = t if hi is None else max(hi, t)
    names = {int(p["id"]): p["name"] for p in patches}

    def day(t):
        return None if t is None else datetime.fromtimestamp(t, timezone.utc).date().isoformat()

    return {"patches": [names.get(i, str(i)) for i in sorted(ids)], "first_match": day(lo), "last_match": day(hi)}


def main():
    results = json.loads((DATA / "wpa" / "results.json").read_text())
    items = json.loads((CONSTANTS / "items.json").read_text(encoding="utf-8"))
    heroes = json.loads((CONSTANTS / "heroes.json").read_text(encoding="utf-8"))
    config = json.loads((ROOT / "config" / "phase1.json").read_text())
    crossfit = json.loads((DATA / "model" / "crossfit_metrics.json").read_text())
    metrics_path = DATA / "model" / "metrics.json"
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else None
    # Patch name from the patch the results were built on, not a fixed string.
    patches = json.loads((CONSTANTS / "patch.json").read_text(encoding="utf-8"))
    window_path = ROOT / "config" / "patch_window.json"
    if window_path.exists():  # e.g. "7.42a": OpenDota's id 61 says "7.42" for both 7.42 and 7.42a
        window = json.loads(window_path.read_text(encoding="utf-8"))
        patches = [{**p, "name": window["name"]} if int(p["id"]) == int(window["opendota_patch_id"]) else p
                   for p in patches]
    patch_id = results.get("target_patch") or max(int(p["id"]) for p in patches)
    patch_name = next((p["name"] for p in patches if int(p["id"]) == int(patch_id)),
                      max(patches, key=lambda p: int(p["id"]))["name"])
    scored_path = DATA / "wpa" / "scored_first_core.csv"
    if not scored_path.exists():
        scored_path = DATA / "wpa" / "scored_actions.csv"
    min_support = results["minimum_actions"]

    used_items = {r["item_key"] for r in results["overall"]}
    item_meta = {
        key: {"name": items[key]["dname"], "cost": items[key].get("cost"), "img": clean_img(items[key].get("img"))}
        for key in used_items if key in items
    }

    by_hero: dict[str, list] = {}
    for r in results["by_hero"]:
        if r["sample_size"] >= MIN_HERO_ITEM_BUYS:
            by_hero.setdefault(str(r["hero_id"]), []).append(item_row(r))

    timing: dict[str, dict] = {}
    for r in results["by_context"]:
        if r["sample_size"] < MIN_CONTEXT_BUYS:
            continue
        slot = timing.setdefault(f'{r["hero_id"]}:{r["item_key"]}', {})
        slot[r["context_value"]] = {"dw": pct(r["match_balanced_delta_w"]), "n": r["sample_size"],
                                    "lo": pct(r["delta_w_bootstrap_95_ci"][0]),
                                    "hi": pct(r["delta_w_bootstrap_95_ci"][1])}

    hero_buys = {hid: sum(x["n"] for x in rows) for hid, rows in by_hero.items()}
    hero_list = []
    for h in heroes.values():
        hid = str(h["id"])
        if hid not in by_hero:
            continue
        hero_list.append({
            "id": hid,
            "slug": h["name"].replace("npc_dota_hero_", "").replace("_", "-"),
            "name": h["localized_name"],
            "attr": h.get("primary_attr"),
            "img": clean_img(h.get("img")),
            "buys": hero_buys[hid],
            "focus": h["localized_name"] in config["focus_heroes"],
        })
    hero_list.sort(key=lambda h: h["name"])

    # Calibration of the win % at purchase (cross-fit predictions), 10 bins.
    bins = [[0.0, 0, 0] for _ in range(10)]
    window_rows = []
    with scored_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            window_rows.append({"match_start_time": row.get("match_start_time"), "patch": row.get("patch")})
            p = float(row["p_team_start"])
            won = int((row["radiant_win"] in ("1", "True")) == (row["team"] == "radiant"))
            b = bins[min(9, int(p * 10))]
            b[0] += p; b[1] += won; b[2] += 1
    calibration = [{"p": round(b[0] / b[2] * 100, 1), "won": round(b[1] / b[2] * 100, 1), "n": b[2]}
                   for b in bins if b[2]]

    cf = crossfit["metrics"]["crossfit"]
    test = metrics["metrics"]["lightgbm_calibrated_time_bucket"] if metrics else cf
    site = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": {"patch": patch_name, "rank": "Ancient 2+", "mode": "Ranked All Pick",
                  "item_rule": f"First item worth {CORE_MIN_COST:,}+ gold"},
        "data": data_window(window_rows, patches),
        "totals": {"matches": results["match_count"], "buys": results["action_count"],
                   "heroes": len(hero_list), "min_support": min_support},
        "model": {"accuracy": pct(test["accuracy"]), "ece": pct(test["ece_20"]),
                  "cf_accuracy": pct(cf["accuracy"]), "cf_ece": pct(cf["ece_20"]),
                  "by_minute": [{"m": r["minute"], "acc": pct(r["accuracy"])}
                                for r in crossfit["metrics_by_minute"]["crossfit"]
                                if r["matches"] >= 100 and r["minute"] <= 60],
                  "calibration": calibration},
        "items": item_meta,
        "overall": [item_row(r) for r in results["overall"]],
        "heroes": hero_list,
        "by_hero": by_hero,
        "timing": timing,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(site, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size // 1024} KB): {len(hero_list)} heroes, "
          f"{len(item_meta)} items, {sum(len(v) for v in by_hero.values())} hero/item rows")


if __name__ == "__main__":
    main()
