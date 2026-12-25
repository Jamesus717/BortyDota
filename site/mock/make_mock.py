"""Write mock 7.42a stats to the data contract v1.0 shape, so pages can be built before real data lands.

Numbers are seeded from the real 7.41 site.json (item ΔW, curves, matchups) where they exist, and invented
(seeded, repeatable) where 7.41 has nothing (starting items, skills, talents, boots, early items).
**Mock numbers are not real results.** meta.json says so (`"mock": true`), and the site shows a banner.

Usage:
    python site/mock/make_mock.py [--out site/mock/out/742a/all] [--constants $DATA_DIR/constants]
Then check it:
    python site/contract_check.py site/mock/out/742a/all
"""
from __future__ import annotations

import os
import argparse
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")
sys.path.insert(0, str(ROOT / "src"))
from export_v2 import shrink  # noqa: E402  the real exporter's size budget, so mocks stay in it too
sys.path.insert(0, str(ROOT / "site"))
from herobuild.data import MOCK  # noqa: E402
CDN = "https://cdn.cloudflare.steamstatic.com"
SCALE = 1.5  # 20k matches -> pretend 30k

REMOVED = ["javelin", "helm_of_the_overlord", "angels_demise"]
NEW = ["caduceus", "skypiercer", "starforge", "ristuls_devotion", "sabatons_of_mordiggian", "bloodslinger"]


def tier(n: int) -> str:
    return "solid" if n >= 100 else "thin" if n >= 30 else "too_few"


def wilson(wr: float, n: int) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 100.0
    p, z = wr / 100, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0, c - h) * 100, 1), round(min(1, c + h) * 100, 1)


def dw_range(dw: float, n: int, sd: float = 12.0) -> tuple[float, float]:
    se = sd / math.sqrt(max(n, 1))
    return round(dw - 1.96 * se, 2), round(dw + 1.96 * se, 2)


def img(path: str | None) -> str:
    if not path:
        return ""
    return CDN + path.split("?")[0]


class Mock:
    def __init__(self, site: dict, matchups: dict, const_dir: Path) -> None:
        self.site = site
        self.matchups = matchups.get("hero", {})
        self.c_items = json.loads((const_dir / "items.json").read_text(encoding="utf-8"))
        self.c_heroes = json.loads((const_dir / "heroes.json").read_text(encoding="utf-8"))
        self.c_habil = json.loads((const_dir / "hero_abilities.json").read_text(encoding="utf-8"))
        self.c_abil = json.loads((const_dir / "abilities.json").read_text(encoding="utf-8"))
        self.items: dict = {}
        self.abilities: dict = {}

    # --- constants -----------------------------------------------------
    def constants(self) -> dict:
        heroes = {}
        for h in self.site["heroes"]:
            ch = self.c_heroes.get(h["id"], {})
            heroes[h["id"]] = {"slug": h["slug"], "name": h["name"], "attr": h["attr"], "roles": ch.get("roles", []),
                               "img": h["img"], "attack": ch.get("attack_type", "")}
        for k, it in self.c_items.items():
            name = it.get("dname")
            if not name or k.startswith("recipe_") or k in REMOVED:
                continue
            cost = int(it.get("cost") or 0)
            neutral = "tier" in it and cost == 0
            self.items[k] = {"id": it.get("id", 0), "name": name, "cost": cost, "img": img(it.get("img")),
                             "is_core": cost >= 2000 and it.get("qual") != "consumable",
                             "is_boots": "boots" in k or k in ("power_treads", "travel_boots", "travel_boots_2"),
                             "is_consumable": it.get("qual") == "consumable",
                             "is_neutral": neutral, "neutral_tier": it.get("tier") if neutral else None,
                             "is_new": k in NEW,
                             "components": [c for c in it.get("components") or [] if not c.startswith("recipe_")]}
        for npc, ha in self.c_habil.items():
            hid = None
            for i, ch in self.c_heroes.items():
                if ch.get("name") == npc:
                    hid = i
            for a in self._flat(ha.get("abilities", [])):
                if a == "generic_hidden" or a not in self.c_abil:
                    continue
                self.abilities[a] = {"name": self.c_abil[a].get("dname", a), "img": img(self.c_abil[a].get("img")),
                                     "is_talent": False, "hero_id": hid}
            for t in ha.get("talents", []):
                n = t["name"]
                self.abilities[n] = {"name": (self.c_abil.get(n, {}).get("dname") or n).replace("{s:", "").replace("}", ""),
                                     "img": "", "is_talent": True, "hero_id": hid}
        self.abilities["special_bonus_attributes"] = {"name": "Attributes", "img": "", "is_talent": False, "hero_id": None}
        return {"heroes": heroes, "items": self.items, "abilities": self.abilities}

    @staticmethod
    def _flat(xs: list) -> list:
        out = []
        for x in xs:
            out.extend(x if isinstance(x, list) else [x])
        return out

    # --- helpers -------------------------------------------------------
    def stat_row(self, rng: random.Random, key: str, n: int, games: int, dw: float, w0: float, avg_min: float) -> dict:
        lo, hi = dw_range(dw, n)
        wr = round(min(95, max(5, w0 + dw * 1.2 + rng.uniform(-1, 1))), 1)
        return {"key": key, "n": n, "share": round(100 * n / max(games, 1), 1), "avg_min": round(avg_min, 1),
                "wr": wr, "dw5": round(dw, 2), "lo": lo, "hi": hi, "tier": tier(n)}

    def timing_from_curve(self, pts: list, rng: random.Random, scale: float) -> list:
        out = []
        mids = [p[0] for p in pts]
        for i, (m, dw, lo, hi, n) in enumerate(pts):
            a = m - (m - mids[i - 1]) / 2 if i else m - 2
            b = m + (mids[i + 1] - m) / 2 if i + 1 < len(pts) else m + 2
            n2 = int(n * scale)
            w0 = round(min(80, max(25, 58 - 0.45 * (m - 15) + rng.uniform(-2, 2))), 1)
            wr = round(min(95, max(5, w0 + dw)), 1)
            wl, wh = wilson(wr, n2)
            out.append({"from": round(a, 1), "to": round(b, 1), "n": n2, "wr": wr, "wr_lo": wl, "wr_hi": wh, "w0": w0,
                        "dw5": dw, "lo": lo, "hi": hi, "tier": tier(n2)})
        return out

    @staticmethod
    def good_window(timing: list) -> dict | None:
        good = [b for b in timing if b["lo"] > 0 and b["tier"] != "too_few"]
        if not good:
            return None
        return {"from": good[0]["from"], "to": good[-1]["to"]}

    def context(self, hid: str, key: str, n: int, rng: random.Random) -> list:
        t = self.site["timing"].get(f"{hid}:{key}", {})
        names = {"losing": "behind", "even": "even", "favored": "ahead"}
        out = []
        for src, state in names.items():
            if src in t:
                r = t[src]
                out.append({"state": state, "n": int(r["n"] * SCALE), "dw5": r["dw"], "lo": r["lo"], "hi": r["hi"]})
            else:
                dw = round(rng.uniform(-1.5, 2.5) + (1.5 if state == "behind" else -0.8 if state == "ahead" else 0), 2)
                nn = max(30, n // 3)
                lo, hi = dw_range(dw, nn)
                out.append({"state": state, "n": nn, "dw5": dw, "lo": lo, "hi": hi})
        return out

    # --- builds --------------------------------------------------------
    def hero_abilities(self, hid: str) -> tuple[list, list]:
        npc = self.c_heroes.get(hid, {}).get("name")
        ha = self.c_habil.get(npc, {})
        ab = [a for a in self._flat(ha.get("abilities", [])) if a != "generic_hidden" and a in self.c_abil]
        return ab, ha.get("talents", [])

    def build(self, hid: str, games: int, rng: random.Random, attr: str, melee: bool, core_pos: bool) -> dict:
        wr_hero = round(rng.uniform(46, 55), 1)
        lo, hi = wilson(wr_hero, games)
        frac = games / max(1, self._hero_games(hid))
        order = self.site["build"]["order"]
        # core items from the real 7.41 1st/2nd/3rd tables
        rows: dict[str, dict] = {}
        for o in ("1", "2", "3"):
            for r in order[o]["by_hero"].get(hid, []):
                k = r["key"]
                if k not in self.items:
                    continue
                n = int(r["n"] * SCALE * frac)
                cur = rows.setdefault(k, {"n": 0, "dw": [], "w0": [], "wr": [], "orders": {}, "first": o})
                cur["n"] += n
                cur["dw"].append((r["dw"], n))
                cur["w0"].append((r["w0"], n))
                cur["orders"][o] = n
        items = []
        for k, r in rows.items():
            n = r["n"]
            if n < 30:
                continue
            wsum = sum(x[1] for x in r["dw"]) or 1
            dw = round(sum(a * b for a, b in r["dw"]) / wsum, 2)
            w0 = round(sum(a * b for a, b in r["w0"]) / wsum, 1)
            curve = self.site["build"]["curves"]["hero_item"].get(f"{hid}:{k}")
            avg = (sum(p[0] * p[4] for p in curve) / max(1, sum(p[4] for p in curve))) if curve else 12 + 8 * int(r["first"]) + rng.uniform(-3, 3)
            row = self.stat_row(rng, k, n, games, dw, w0, avg)
            row.pop("share")
            row.update({"matches": n - rng.randint(0, max(1, n // 50)), "buy_rate": round(min(100, 100 * n / games), 1),
                        "order_share": {o: round(100 * v / games, 1) for o, v in r["orders"].items()},
                        "median_min": round(avg - rng.uniform(0, 1), 1), "w0": w0,
                        "dw_end": round(dw * 1.6 + rng.uniform(-1, 1), 2), "grade": None,
                        "by_order": [{"order": int(o), "n": v, **dict(zip(("dw5", "lo", "hi"), (dw, *dw_range(dw, v)))),
                                      "avg_min": round(avg + 4 * (int(o) - 1), 1)} for o, v in r["orders"].items()],
                        "context": self.context(hid, k, n, rng)})
            if curve and n >= 150:
                row["timing"] = self.timing_from_curve(curve, rng, SCALE * frac)
                row["good_window"] = self.good_window(row["timing"])
            if n >= 100 and rng.random() < 0.5:
                enemies = rng.sample(list(self.site["by_hero"].keys()), 4)
                row["vs"] = {"best": [{"hero": e, "adj": round(rng.uniform(0.5, 2.0), 2), "n": rng.randint(100, 400)} for e in enemies[:2]],
                             "worst": [{"hero": enemies[2], "adj": round(rng.uniform(-2.0, -0.5), 2), "n": rng.randint(100, 300)}]}
            items.append(row)
        items.sort(key=lambda x: -x["n"])

        # early items and boots (invented)
        stat_item = {"str": "bracer", "agi": "wraith_band", "int": "null_talisman", "all": "bracer"}[attr]
        early_keys = (["magic_wand", stat_item, "orb_of_corrosion", "falcon_blade", "mask_of_madness"] if core_pos
                      else ["magic_wand", "wind_lace", "urn_of_shadows", "glimmer_cape", "force_staff"])
        early = []
        for i, k in enumerate(early_keys):
            if k not in self.items:
                continue
            share = [78, 55, 22, 15, 9][i] + rng.uniform(-6, 6)
            n = int(games * share / 100)
            if n < 30:
                continue
            e = self.stat_row(rng, k, n, games, round(rng.uniform(-1.2, 2.0), 2), round(rng.uniform(47, 53), 1), [5, 3, 7, 9, 11][i] + rng.uniform(-1, 1))
            early.append(e)
        boot_keys = (["power_treads", "phase_boots", "travel_boots"] if core_pos else ["arcane_boots", "tranquil_boots", "boots_of_bearing"])
        boots = []
        for i, k in enumerate(boot_keys):
            share = [64, 24, 6][i] + rng.uniform(-5, 5)
            n = int(games * share / 100)
            if n >= 30 and k in self.items:
                boots.append(self.stat_row(rng, k, n, games, round(rng.uniform(-0.8, 1.5), 2), 50.5, [7, 6, 32][i] + rng.uniform(-1, 1)))
        # add early items and boots to the full item list too (contract: every item with n >= 30)
        have = {x["key"] for x in items}
        for e in early + boots:
            if e["key"] in have:
                continue
            row = {k: v for k, v in e.items() if k != "share"}
            row.update({"matches": e["n"], "buy_rate": e["share"], "order_share": {}, "median_min": e["avg_min"],
                        "w0": round(e["wr"] - e["dw5"], 1), "dw_end": round(e["dw5"] * 1.4, 2), "grade": None,
                        "by_order": [], "context": self.context(hid, e["key"], e["n"], rng)})
            items.append(row)

        # starting items (invented)
        base = ["tango", "branches", "branches"]
        opt = (["quelling_blade", "faerie_fire"] if melee else ["faerie_fire", "circlet"]) if core_pos else ["ward_observer", "ward_sentry", "blood_grenade"]
        sets = []
        for i, extra in enumerate([opt[:2], opt[:1] + ["enchanted_mango"], [stat_item.replace("bracer", "gauntlets").replace("wraith_band", "slippers").replace("null_talisman", "mantle"), "circlet"]]):
            share = [41, 18, 9][i] + rng.uniform(-4, 4)
            n = int(games * share / 100)
            if n < 30:
                continue
            wr = round(rng.uniform(46, 55), 1)
            wl, wh = wilson(wr, n)
            sets.append({"items": [k for k in base + extra if k in self.items], "n": n, "share": round(share, 1), "wr": wr,
                         "lo": wl, "hi": wh, "lane_dw": round(rng.uniform(-2.5, 3.0), 2)})
        start_items = [{"key": k, "share": round(rng.uniform(40, 98), 1), "avg_count": round(rng.uniform(1, 2), 1)}
                       for k in dict.fromkeys(base + opt) if k in self.items]

        # skills
        ab, talents = self.hero_abilities(hid)
        basics, ult = (ab[:3], ab[-1]) if len(ab) >= 4 else (ab[:3], ab[-1] if ab else "talent")
        orders = []
        # 16 levels; "T" = talent, "S" = stats, ints = basic abilities, "R" = ultimate (v1.2: real keys, no placeholder)
        patterns = [[0, 1, 0, 2, 0, "R", 0, 1, 1, 1, 2, "R", 2, 2, "T", "S"],
                    [0, 1, 0, 1, 0, "R", 0, 1, 1, "T", 2, "R", 2, 2, 2, "T"],
                    [1, 0, 1, 2, 1, "R", 1, 0, 0, 0, 2, "R", 2, 2, 2, "S"]]
        left = 100.0
        for i, pat in enumerate(patterns):
            if len(basics) < 3:
                break
            share = [34, 21, 11][i] + rng.uniform(-4, 4)
            left -= share
            n = int(games * share / 100)
            wr = round(rng.uniform(46, 55), 1)
            wl, wh = wilson(wr, n)
            t10 = [t["name"] for t in talents if t.get("level") in (1, 2)]
            ti = iter(t10 or ["special_bonus_attributes"])
            levels = [ult if p == "R" else next(ti, "special_bonus_attributes") if p == "T"
                      else "special_bonus_attributes" if p == "S" else basics[p] for p in pat]
            orders.append({"levels": levels, "n": n, "share": round(share, 1), "wr": wr, "lo": wl, "hi": wh})
        by_level = []
        talent_of = {lvl: [t["name"] for t in talents if t.get("level") == i][:2]
                     for i, lvl in enumerate((10, 15, 20, 25), start=1)}
        talent_levels = []
        reached = games
        for lv in range(1, 26):
            reached = int(games * (1.0 if lv <= 15 else max(0.02, 1 - (lv - 15) * 0.1)))  # few reach 25
            if reached < 30:
                break
            if lv in (10, 15, 20, 25):
                # v1.2: at talent levels most players level an ability (backend sample: 86% ability, 14% talent, <1% stats)
                t_share = rng.uniform(10, 45)
                a_share = rng.uniform(1, 6) if lv >= 15 else rng.uniform(0, 2)
                ab_share = 100 - t_share - a_share
                talent_levels.append({"level": lv, "talent": round(t_share, 1), "ability": round(ab_share, 1),
                                      "attributes": round(100 - round(t_share, 1) - round(ab_share, 1), 1), "n": reached})
                src = [(k, "ability", ab_share * w) for k, w in zip(basics, (0.5, 0.3, 0.2))]
                src += [(k, "talent", t_share * w) for k, w in zip(talent_of.get(lv, []), (0.6, 0.4))]
                src.append(("special_bonus_attributes", "attributes", a_share))
            else:
                picks_src = ([ult] if lv in (6, 12, 18) else []) + basics
                w = [rng.uniform(1, 10) for _ in picks_src]
                if lv in (6, 12, 18):
                    w[0] = 80
                s = sum(w) or 1
                src = [(a, "ability", 100 * x / s) for a, x in zip(picks_src, w)]
            picks = sorted(({"ability": a, "kind": k, "share": round(sh, 1), "n": int(reached * sh / 100)}
                            for a, k, sh in src if sh >= 2), key=lambda p: -p["share"])
            by_level.append({"level": lv, "picks": picks[:4]})
        tal = []
        for i, lvl in enumerate((10, 15, 20, 25), start=1):
            pair = [t["name"] for t in talents if t.get("level") == i][:2]
            if len(pair) < 2:
                continue
            a = round(rng.uniform(20, 80), 1)
            opts = []
            for name, share in zip(pair, (a, round(100 - a, 1))):
                n = int(games * share / 100)
                opts.append({"ability": name, "share": share, "wr": round(rng.uniform(46, 56), 1), "n": n, "dw5": None,
                             "lo": None, "hi": None})
            tal.append({"level": lvl, "options": opts})
        max_order = []
        if len(basics) >= 3:
            for i, perm in enumerate([(0, 1, 2), (0, 2, 1), (1, 0, 2)]):
                share = [58, 27, 10][i] + rng.uniform(-4, 4)
                max_order.append({"order": [basics[j] for j in perm], "n": int(games * share / 100), "share": round(share, 1),
                                  "wr": round(rng.uniform(46, 55), 1)})

        # core paths from the top core items per slot
        slot_rows = {o: sorted((r for r in order[o]["by_hero"].get(hid, []) if r["key"] in self.items), key=lambda r: -r["n"])
                     for o in ("1", "2", "3")}
        slot = {o: [r["key"] for r in rs][:2] for o, rs in slot_rows.items()}
        slot_share = {o: {r["key"]: r["n"] / max(1, sum(x["n"] for x in rs)) for r in rs} for o, rs in slot_rows.items()}
        paths = []
        seen = set()
        for a in slot["1"]:
            for b in slot["2"]:
                if b == a:
                    continue
                for c in slot["3"] + [None]:
                    if c in (a, b):
                        continue
                    p = tuple(x for x in (a, b, c) if x)
                    if p in seen:
                        continue
                    seen.add(p)
                    # path share follows the real 7.41 slot counts, so "most played" matches what people buy
                    share = 100 * slot_share["1"].get(a, 0) * slot_share["2"].get(b, 0) * (slot_share["3"].get(c, 0) if c else 1)
                    n = int(games * share / 100)
                    if n < 30:
                        continue
                    wr = round(rng.uniform(45, 58), 1)
                    wl, wh = wilson(wr, n)
                    dws = [round(rng.uniform(-1.5, 3.5), 2) for _ in p]
                    los = [dw_range(d, n)[0] for d in dws]
                    his = [dw_range(d, n)[1] for d in dws]
                    mins = sorted(round(12 + 6 * i + rng.uniform(-2, 2), 1) for i in range(len(p)))
                    paths.append({"path": list(p), "n": n, "share": round(share, 1), "wr": wr, "wr_lo": wl, "wr_hi": wh,
                                  "avg_min": mins, "dw5": dws, "dw5_lo": los, "dw5_hi": his, "tier": tier(n)})
        paths.sort(key=lambda p: -p["n"])
        threes = [p for p in paths if len(p["path"]) == 3][:6]
        twos = [p for p in paths if len(p["path"]) == 2]
        situational = [x["key"] for x in items if self.items[x["key"]]["is_core"] and x["buy_rate"] < 20 and x["lo"] > 0]
        return {"games": games, "share": 100.0, "wr": wr_hero, "lo": lo, "hi": hi, "facets": [],
                "starting_items": {"sets": sets, "items": start_items},
                "skill_builds": {"orders": orders, "by_level": by_level, "talents": tal, "max_order": max_order,
                                 "talent_levels": talent_levels},
                "boots": boots, "early": early, "core_builds": threes + twos, "items": items,
                "situational": situational, "neutrals": self.neutrals(games, wr_hero)}

    def neutrals(self, games: int, wr: float) -> list[dict]:
        keys = [k for k, v in self.items.items() if v["is_neutral"]][:2]  # no rng: other made-up numbers stay as they were
        picks = [{"key": k, "n": games // 4, "share": 25.0, "wr": wr} for k in keys]
        return [{"tier": 1, "picks": picks}] if picks else []

    def _hero_games(self, hid: str) -> int:
        for h in self.site["heroes"]:
            if h["id"] == hid:
                return int(h["buys"] * SCALE)
        return 1000

    def positions_for(self, hid: str) -> list[tuple[str, float]]:
        roles = self.c_heroes.get(hid, {}).get("roles", [])
        ranged = self.c_heroes.get(hid, {}).get("attack_type") == "Ranged"
        if "Support" in roles and "Carry" not in roles:
            return [("5", 0.55), ("4", 0.45)]
        if "Carry" in roles and "Support" in roles:
            return [("1", 0.5), ("4", 0.5)] if not ranged else [("2", 0.5), ("4", 0.5)]
        if "Carry" in roles:
            return [("1", 0.85), ("2", 0.15)]
        if ranged and "Nuker" in roles:
            return [("2", 0.75), ("4", 0.25)]
        return [("3", 0.8), ("2", 0.2)]

    def hero_file(self, h: dict) -> dict:
        hid = h["id"]
        rng = random.Random(f"wpa-mock-{hid}")
        total = self._hero_games(hid)
        melee = self.c_heroes.get(hid, {}).get("attack_type") == "Melee"
        pos_list = self.positions_for(hid)
        main_core = pos_list[0][0] in ("1", "2", "3")
        positions = {"all": self.build(hid, total, rng, h["attr"], melee, main_core)}
        for pos, share in pos_list:
            g = int(total * share)
            if g >= 300:
                b = self.build(hid, g, random.Random(f"wpa-mock-{hid}-{pos}"), h["attr"], melee, pos in ("1", "2", "3"))
                b["share"] = round(share * 100, 1)
                positions[pos] = b
        mu = self.matchups.get(hid, {}).get("vs", {})
        enemies = [{"hero": e, "games": int(v[0] * SCALE), "wr": v[1], "lo": v[2], "hi": v[3]} for e, v in mu.items()]
        return {"hero": hid, "bracket": "all", "positions": positions, "matchups": {"enemies": enemies, "allies": []}}

    def item_file(self, row: dict, rng: random.Random) -> dict:
        k = row["key"]
        curve = self.site["build"]["curves"]["item"].get(k, [])
        timing = self.timing_from_curve(curve, rng, SCALE) if curve else []
        n = int(row["n"] * SCALE)
        best, worst = [], []
        for hid, rows in self.site["by_hero"].items():
            for r in rows:
                if r["key"] == k and r["n"] >= 100:
                    best.append({"hero": hid, "n": int(r["n"] * SCALE), "dw5": r["dw"], "lo": r["lo"], "hi": r["hi"]})
        best.sort(key=lambda x: -x["dw5"])
        worst = sorted(best, key=lambda x: x["dw5"])[:5]
        avg = (sum(p[0] * p[4] for p in curve) / max(1, sum(p[4] for p in curve))) if curve else 20.0
        return {"key": k, "bracket": "all", "buys": n, "matches": int(row["matches"] * SCALE), "wr": row["wr"], "w0": row["w0"],
                "dw5": row["dw"], "lo": row["lo"], "hi": row["hi"], "dw_end": round(row["dw"] * 1.5, 2),
                "avg_min": round(avg, 1), "median_min": round(avg - 0.5, 1), "timing": timing,
                "good_window": self.good_window(timing) if timing else None,
                "context": [{"state": s, "n": n // 3, "dw5": round(row["dw"] + d, 2), **dict(zip(("lo", "hi"), dw_range(row["dw"] + d, n // 3)))}
                            for s, d in (("behind", 0.9), ("even", 0.0), ("ahead", -0.6))],
                "by_order": [{"order": o, "n": n // (o + 1), "dw5": round(row["dw"] + 0.3 * (o - 1), 2),
                              **dict(zip(("lo", "hi"), dw_range(row["dw"] + 0.3 * (o - 1), n // (o + 1))))} for o in (1, 2, 3)],
                "heroes": {"best": best[:5], "worst": worst}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(MOCK))
    ap.add_argument("--site", default=str(ROOT / "web" / "public" / "stats" / "site.json"))
    ap.add_argument("--matchups", default=str(ROOT / "web" / "public" / "stats" / "matchups.json"))
    ap.add_argument("--constants", default=str(DATA_DIR / "constants"))
    a = ap.parse_args()
    site = json.loads(Path(a.site).read_text(encoding="utf-8"))
    mu = json.loads(Path(a.matchups).read_text(encoding="utf-8")) if Path(a.matchups).exists() else {}
    m = Mock(site, mu, Path(a.constants))
    out = Path(a.out)
    (out / "heroes").mkdir(parents=True, exist_ok=True)
    (out / "items").mkdir(parents=True, exist_ok=True)
    const = m.constants()

    def dump(rel: str, obj) -> None:
        (out / rel).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    dump("constants.json", const)
    model = site["model"]
    matches = int(site["totals"]["matches"] * SCALE)
    dump("meta.json", {"mock": True, "patch": "7.42a",
                       "window": {"from": "2026-11-25T00:00:00Z", "to": "2026-11-28T06:00:00Z"},
                       "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "rank_floor": "Ancient 2+", "mode": "Ranked All Pick", "matches": matches,
                       "buys": int(site["build"]["buys"] * SCALE), "sources": {"stratz": 0.97, "opendota": 0.03},
                       "model": {"cf_accuracy": model["cf_accuracy"], "cf_ece": model["cf_ece"], "auc": 0.81,
                                 "by_minute": model["by_minute"], "calibration": model["calibration"]},
                       "removed_items": REMOVED, "new_items": NEW})
    index_heroes = []
    for h in site["heroes"]:
        hf = shrink(m.hero_file(h))  # mock counts scale with the real site.json: big data needs the trim too
        dump(f"heroes/{h['id']}.json", hf)
        allb = hf["positions"]["all"]
        top = next((p["path"] for p in allb["core_builds"] if len(p["path"]) == 3), [])
        best = max((x for x in allb["items"] if x["tier"] == "solid" and m.items[x["key"]]["is_core"]),
                   key=lambda x: x["dw5"], default=None)
        index_heroes.append({"id": h["id"], "games": allb["games"], "wins": int(allb["games"] * allb["wr"] / 100),
                             "wr": allb["wr"], "lo": allb["lo"], "hi": allb["hi"], "pick_rate": round(100 * allb["games"] / matches / 2 * 10, 1),
                             "tier": tier(allb["games"]), "top_core": top,
                             "best_item": {"key": best["key"], "dw5": best["dw5"]} if best else None,
                             "positions": {p: b["games"] for p, b in hf["positions"].items() if p != "all"}})
    index_items = []
    rng = random.Random("wpa-mock-items")
    for row in site["overall"]:
        if row["key"] not in m.items:
            continue
        dump(f"items/{row['key']}.json", m.item_file(row, rng))
        n = int(row["n"] * SCALE)
        gap = row["wr"] - row["w0"]
        index_items.append({"key": row["key"], "buys": n, "n": n, "matches": int(row["matches"] * SCALE), "wr": row["wr"], "w0": row["w0"],
                            "dw5": row["dw"], "lo": row["lo"], "hi": row["hi"], "dw_end": round(row["dw"] * 1.5, 2),
                            "avg_min": 20.0, "tier": tier(n), "grade": None,
                            "overrated": gap - row["dw"] > 2.5, "underrated": row["dw"] - gap > 1.0})
    over = sorted(index_items, key=lambda x: -(x["wr"] - x["w0"] - x["dw5"]))[:10]
    under = sorted(index_items, key=lambda x: (x["wr"] - x["w0"] - x["dw5"]))[:10]
    dump("index.json", {"bracket": "all", "heroes": index_heroes, "items": index_items,
                        "overrated": [x["key"] for x in over], "underrated": [x["key"] for x in under]})
    print(f"Mock 7.42a stats written to {out} ({len(index_heroes)} heroes, {len(index_items)} items). NOT real data.")


if __name__ == "__main__":
    main()
