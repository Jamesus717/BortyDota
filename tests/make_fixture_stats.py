"""Made-up stats so the tests that build the site can run without the published data (CI).

    DATA_DIR=/tmp/fixture-data python tests/make_fixture_stats.py

Writes web/public/stats/{site,draft,matchups}.json, $DATA_DIR/constants/ and the 7.42a mock (site/mock/make_mock.py).
Every number is seeded random. Hero and item names come from committed public files. Marked "fixture": true, which
build_site.py refuses to build unless DOTAWPA_FIXTURE=1 (tests/conftest.py sets it), so it can't be published.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATS = ROOT / "web" / "public" / "stats"
sys.path.insert(0, str(ROOT / "site"))
from herobuild.data import MOCK  # noqa: E402
NOW = "2026-12-01T00:00:00+00:00"
CHEAP = """magic_wand bracer wraith_band null_talisman orb_of_corrosion falcon_blade mask_of_madness wind_lace
urn_of_shadows glimmer_cape force_staff power_treads phase_boots travel_boots arcane_boots tranquil_boots
boots_of_bearing soul_booster bfury tango branches quelling_blade faerie_fire circlet ward_observer ward_sentry blood_grenade
enchanted_mango gauntlets slippers mantle""".split()
rnd = random.Random("bortydota-fixture")


def read(path: str):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


def row(n: int, **extra) -> dict:
    dw = round(rnd.uniform(-3, 4), 2)
    half = round(30 / n ** 0.5, 2)
    w0 = round(rnd.uniform(44, 58), 1)
    return {**extra, "dw": dw, "lo": round(dw - half, 2), "hi": round(dw + half, 2),
            "wr": round(w0 + dw + rnd.uniform(-3, 3), 1), "w0": w0, "n": n, "matches": n - n // 60}


def curve(points: int, n: int) -> list:
    out = []
    for i in range(points):
        r = row(n // points)
        out.append([8 + 4 * i, r["dw"], r["lo"], r["hi"], r["n"]])
    return out


def constants() -> tuple[dict, dict, dict, dict]:
    parts = read("site/herobuild/item_parts.json")["parts"]
    items = {}
    for i, (k, tip) in enumerate(sorted(read("site/static/item-tips.json").items()), start=2):
        items[k] = {"id": 1 if k == "blink" else i, "dname": tip["n"], "cost": tip.get("c") or 0, "components": parts.get(k, []),
                    "img": f"/apps/dota2/images/dota_react/items/{k}.png"}
        if not items[k]["cost"]:
            items[k]["tier"] = 1
    heroes, hero_abilities, abilities = {}, {}, {}
    for hid, h in read("config/hero_roles.json")["heroes"].items():
        short = h["name"].lower().replace(" ", "_").replace("-", "").replace("'", "")
        short = {"shadow_fiend": "nevermore", "outworld_destroyer": "obsidian_destroyer"}.get(short, short)  # the game's internal name, which page URLs use
        npc = f"npc_dota_hero_{short}"
        heroes[hid] = {"id": int(hid), "name": npc, "localized_name": h["name"].replace("Destroyer", "Devourer"), "roles": h["roles"],
                       "attack_type": rnd.choice(["Melee", "Ranged"]),
                       "img": f"/apps/dota2/images/dota_react/heroes/{short}.png"}
        own = [f"{short}_skill{i}" for i in range(1, 5)]
        talents = [f"special_bonus_{short}_{i}" for i in range(8)]
        hero_abilities[npc] = {"abilities": own, "talents": [{"name": t, "level": i // 2 + 1} for i, t in enumerate(talents)]}
        abilities.update({a: {"dname": f"{h['name']} skill", "img": f"/abilities/{a}.png"} for a in own})
        abilities.update({t: {"dname": f"+{10 + i} Damage"} for i, t in enumerate(talents)})
    return items, heroes, hero_abilities, abilities


def site_stats(items: dict, heroes: dict) -> dict:
    roles = read("config/item_roles.json")["roles"]
    core = sorted({k for group in roles.values() for k in group if k in items}
                  | {"black_king_bar", "blink", "rapier", "refresher", "ultimate_scepter", "dagon", "radiance", "octarine_core"})
    tracked = list(dict.fromkeys(core + [k for k in CHEAP if k in items]))  # every item with a row anywhere
    core = [k for k in core if items[k]["cost"] >= 2000]  # the core-item tables' rule (config/core_items.json)
    hero_rows, hs, by_hero, timing, hero_curves = [], {}, {}, {}, {}
    orders = {o: {} for o in ("1", "2", "3")}
    first = {}
    for hid, h in heroes.items():
        buys = rnd.randint(2500, 9000)
        short = h["name"].removeprefix("npc_dota_hero_")
        hs[hid] = buys
        hero_rows.append({"id": hid, "slug": short.replace("_", "-"),
                          "name": h["localized_name"], "attr": rnd.choice(["str", "agi", "int", "all"]),
                          "img": f"https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/{short}.png",
                          "buys": buys, "focus": False})
        picks = ["black_king_bar", "blink", *rnd.sample([k for k in core if k not in ("black_king_bar", "blink")], 10)]
        cheap = [k for k in tracked if k not in core and k in items]
        by_hero[hid] = [row(rnd.randint(60, 900), key=k) for k in [*picks[:5], *rnd.sample(cheap, 2)]]
        first[hid] = [row(rnd.randint(60, 900), key=k) for k in [*picks[:6], *rnd.sample(cheap, 6)]]
        for i, o in enumerate(orders):
            orders[o][hid] = [row(rnd.randint(80, buys // 3), key=k) for k in picks[i:] + picks[:i]]
        for k in picks[:6]:
            timing[f"{hid}:{k}"] = {state: {f: v for f, v in row(rnd.randint(40, 400)).items() if f in ("dw", "lo", "hi", "n")}
                                    for state in ("0-10m", "10-20m", "20-30m", "losing", "even", "favored")}
            hero_curves[f"{hid}:{k}"] = curve(7, rnd.randint(700, 2500))
    overall = [row(rnd.randint(600, 30000), key=k) for k in tracked]
    cards = {k: {side: [[int(hid), r["dw"], r["lo"], r["hi"], r["n"]] for hid in rnd.sample(list(heroes), 5)
                        for r in [row(rnd.randint(100, 500))]] for side in ("best", "worst")} for k in core}
    buys = sum(r["n"] for r in overall)
    item_curves = {k: curve(9, rnd.randint(2000, 20000)) for k in tracked}
    # The home page only makes its three claims when the data backs them, so back them.
    item_curves["dagon"][0][1:4] = [3.0, 2.0, 4.0]
    for r in overall:
        if r["key"] in ("rapier", "refresher"):
            r.update(dw=0.1, lo=0.05, hi=0.15)
    return {
        "fixture": True, "generated": NOW,
        "scope": {"patch": "7.42a", "rank": "Ancient 2+", "mode": "Ranked All Pick", "item_rule": "made-up test data"},
        "data": {"patches": ["7.42a"], "first_match": "2026-10-01", "last_match": "2026-11-20"},
        "totals": {"matches": 40000, "buys": buys, "heroes": len(heroes), "min_support": 100},
        "model": {"accuracy": 72.0, "ece": 1.0, "cf_accuracy": 71.0, "cf_ece": 1.2,
                  "by_minute": [{"m": m, "acc": round(0.52 + m * 0.005, 3)} for m in range(61)],
                  "calibration": [{"p": p / 10 + 0.05, "won": p / 10 + 0.06, "n": buys // 10 + (p < buys % 10)} for p in range(10)]},
        "items": {k: {"name": items[k]["dname"], "cost": items[k]["cost"],
                      "img": "https://cdn.cloudflare.steamstatic.com" + items[k]["img"]} for k in tracked},
        "overall": overall, "heroes": hero_rows, "by_hero": by_hero, "timing": timing,
        "build": {"window": "5m", "buys": buys, "orders": [1, 2, 3],
                  "order": {o: {"overall": [row(rnd.randint(500, 9000), key=k) for k in core], "by_hero": b}
                            for o, b in orders.items()},
                  "curves": {"item": item_curves, "hero_item": hero_curves},
                  "rule": {"min_cost": 2000, "include": [], "exclude": [], "moved": 0.0},
                  "first_item": {"overall": overall, "by_hero": first},
                  "any": [row(rnd.randint(600, 30000), key=k) for k in core], "cards": cards},
    }


def main() -> None:
    real = STATS / "site.json"
    if real.exists() and not json.loads(real.read_text(encoding="utf-8")).get("fixture"):
        sys.exit(f"{real} holds real stats: not overwriting them")
    data = os.environ.get("DATA_DIR")
    if not data:
        sys.exit("set DATA_DIR to a scratch folder: made-up constants are written there")
    items, heroes, hero_abilities, abilities = constants()
    for name, obj in (("items", items), ("heroes", heroes), ("hero_abilities", hero_abilities), ("abilities", abilities)):
        write(Path(data) / "constants" / f"{name}.json", obj)
    site = site_stats(items, heroes)
    write(STATS / "site.json", site)
    core, head = list(site["items"]), {k: site[k] for k in ("generated", "scope")}
    write(STATS / "draft.json", {
        **head, "totals": {"matches": 40000, "buys": site["totals"]["buys"]},
        "method": {"window": "5 min after purchase", "k_item": 100, "k_hero": 60, "k_enemy": 250, "units": "tenths"},
        "heroes": [[int(h["id"]), h["name"], h["slug"], h["img"]] for h in site["heroes"]],
        "items": {k: [items[k]["dname"], site["items"][k]["img"], items[k]["cost"]] for k in core},
        "item_all": {k: [rnd.randint(-15, 25), rnd.randint(600, 30000)] for k in core},
        "hero": {hid: {k: [rnd.randint(-20, 40), rnd.randint(30, 900), rnd.randint(-30, 50), 50.5, 49.0, 24.0]
                       for k in rnd.sample(core, 30)} for hid in heroes},
        "vs": {k: {hid: [rnd.randint(-12, 12), rnd.randint(20, 600)] for hid in heroes} for k in core},
    })
    write(STATS / "matchups.json", {
        **head, "totals": {"matches": 40000, "min_support": 100}, "method": {"ci": "95%", "units": "percent"},
        "hero": {hid: {"all": [5000, round(rnd.uniform(44, 56), 1)], "vs": {e: [games, wr, round(wr - 4, 1), round(wr + 4, 1)]
                       for e in heroes if e != hid for games, wr in [(rnd.randint(100, 600), round(rnd.uniform(42, 58), 1))]}}
                 for hid in heroes},
    })
    minutes = [{"m": m, "acc": 52 + m * 0.5, "nw": 51 + m * 0.4, "auc": 0.55 + m * 0.005, "rows": 1000} for m in range(61)]
    write(STATS / "proof.json", {"generated": NOW, "model": {
        "matches": 40000, "rows": 100000, "folds": 5, "accuracy": 71.0, "auc": 0.8, "brier": 0.18, "ece": 1.0,
        "baselines": {"radiant": 52.0, "nw_lead": 69.0, "coin": 50.0, "brier_climate": 0.25}, "by_minute": minutes,
        "calibration": [{"p": p * 10 + 5, "won": p * 10 + 6, "n": 10000} for p in range(10)]},
        "stratz": {"bracket": "made up", "fetched": NOW[:10], "weeks": [1], "curves": {},
                   "items": {k: {"games": 5000, "wr": round(rnd.uniform(45, 55), 1)} for k in core}}})
    subprocess.run([sys.executable, str(ROOT / "site" / "mock" / "make_mock.py"), "--out", str(MOCK),
                    "--constants", str(Path(data) / "constants")], check=True)
    meta = json.loads((MOCK / "meta.json").read_text(encoding="utf-8"))
    write(MOCK / "meta.json", {**meta, "fixture": True, "generated": NOW})
    # Real site.json lacks items the export has: take one out again, after the mock has copied it.
    gone = "mask_of_madness"
    del site["items"][gone]
    dropped = sum(r["n"] for r in site["overall"] if r["key"] == gone)
    site["overall"] = [r for r in site["overall"] if r["key"] != gone]
    site["overall"][0]["n"] += dropped  # the totals still add up
    first = site["build"]["first_item"]
    first["overall"] = [r for r in first["overall"] if r["key"] != gone]
    for by_hero in (site["by_hero"], first["by_hero"]):
        for hid, rows in by_hero.items():
            by_hero[hid] = [r for r in rows if r["key"] != gone]
    curves = site["build"]["curves"]
    curves["item"].pop(gone, None)
    curves["hero_item"] = {k: v for k, v in curves["hero_item"].items() if not k.endswith(f":{gone}")}
    write(STATS / "site.json", site)


if __name__ == "__main__":
    main()
