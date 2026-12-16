"""Check a stats folder against the 7.42a data contract (v1.2).

The contract lives in the data contract (kept in the private repo). Backend exports and the
frontend's mock data must both pass this, so pages built on mocks work on real data.

Usage:
    python site/contract_check.py web/public/stats/742a/all
Exit code 0 = pass, 1 = problems (listed one per line).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

TIERS = {"solid", "thin", "too_few"}
STATES = {"behind", "even", "ahead"}
KINDS = {"ability", "talent", "attributes"}  # v1.2: what a skill point went into
ATTRIBUTES = "special_bonus_attributes"
POSITIONS = {"all", "1", "2", "3", "4", "5"}
POSITION_FLOOR = 300   # role-block floor for exports whose meta.json has no `positions` (before the 100-game cutoff)
SAMPLES = {"thin", "solid"}
NUM = (int, float)


class Checker:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def err(self, where: str, msg: str) -> None:
        self.problems.append(f"{where}: {msg}")

    # --- small helpers -------------------------------------------------
    def keys(self, obj, where: str, required: dict[str, type | tuple]) -> bool:
        if not isinstance(obj, dict):
            self.err(where, f"expected object, got {type(obj).__name__}")
            return False
        ok = True
        for k, t in required.items():
            if k not in obj:
                self.err(where, f"missing '{k}'")
                ok = False
            elif obj[k] is not None and not isinstance(obj[k], t):
                self.err(where, f"'{k}' should be {t}, got {type(obj[k]).__name__}")
                ok = False
        return ok

    def rng(self, obj: dict, where: str, val: str, lo: str = "lo", hi: str = "hi") -> None:
        v, a, b = obj.get(val), obj.get(lo), obj.get(hi)
        if v is None or a is None or b is None:
            return
        if not (a - 1e-6 <= v <= b + 1e-6):
            self.err(where, f"{val}={v} not inside {lo}..{hi} ({a}..{b})")

    def pct(self, obj: dict, where: str, *names: str) -> None:
        for n in names:
            v = obj.get(n)
            if isinstance(v, NUM) and not (0 <= v <= 100):
                self.err(where, f"'{n}'={v} is not a percent 0-100")

    def tier(self, obj: dict, where: str) -> None:
        t = obj.get("tier")
        if t not in TIERS:
            self.err(where, f"tier '{t}' not in {sorted(TIERS)}")
            return
        n = obj.get("n")
        if isinstance(n, int):
            want = "solid" if n >= 100 else "thin" if n >= 30 else "too_few"
            if t != want:
                self.err(where, f"tier '{t}' but n={n} means '{want}'")

    def stat(self, obj: dict, where: str, *, dw: bool = True, wr_range: bool = False) -> None:
        """Common stat row: n, wr (+ optional wr_lo/wr_hi), dw5 with lo/hi, tier."""
        req: dict = {"n": int, "wr": NUM}
        if dw:
            req.update({"dw5": NUM, "lo": NUM, "hi": NUM, "tier": str})
        if not self.keys(obj, where, req):
            return
        self.pct(obj, where, "wr", "w0", "share", "buy_rate", "wr_lo", "wr_hi")
        if dw:
            self.rng(obj, where, "dw5")
            self.tier(obj, where)
        if wr_range:
            self.keys(obj, where, {"wr_lo": NUM, "wr_hi": NUM})
            self.rng(obj, where, "wr", "wr_lo", "wr_hi")

    def timing(self, buckets, where: str) -> None:
        if not isinstance(buckets, list):
            self.err(where, "timing should be a list")
            return
        prev_to = None
        for i, b in enumerate(buckets):
            w = f"{where}[{i}]"
            if not self.keys(b, w, {"from": NUM, "to": NUM, "n": int, "wr": NUM, "wr_lo": NUM, "wr_hi": NUM,
                                    "w0": NUM, "dw5": NUM, "lo": NUM, "hi": NUM, "tier": str}):
                continue
            if b["from"] >= b["to"]:
                self.err(w, f"from {b['from']} >= to {b['to']}")
            if prev_to is not None and b["from"] < prev_to - 1e-6:
                self.err(w, "buckets overlap or are out of order")
            prev_to = b["to"]
            self.rng(b, w, "dw5")
            self.rng(b, w, "wr", "wr_lo", "wr_hi")
            self.pct(b, w, "wr", "wr_lo", "wr_hi", "w0")
            self.tier(b, w)

    def window(self, gw, where: str) -> None:
        if gw is None:
            return
        if self.keys(gw, where, {"from": NUM, "to": NUM}) and gw["from"] > gw["to"]:
            self.err(where, "good_window from > to")

    def context(self, ctx, where: str) -> None:
        if not isinstance(ctx, list):
            self.err(where, "context should be a list")
            return
        for i, c in enumerate(ctx):
            w = f"{where}[{i}]"
            if self.keys(c, w, {"state": str, "n": int, "dw5": NUM, "lo": NUM, "hi": NUM}):
                if c["state"] not in STATES:
                    self.err(w, f"state '{c['state']}' not in {sorted(STATES)}")
                self.rng(c, w, "dw5")

    # --- files ---------------------------------------------------------
    def meta(self, d: dict) -> None:
        self.keys(d, "meta", {"patch": str, "window": dict, "generated": str, "rank_floor": str, "mode": str,
                              "matches": int, "buys": int, "model": dict, "removed_items": list, "new_items": list})
        self.keys(d.get("model", {}), "meta.model", {"cf_accuracy": NUM, "cf_ece": NUM, "by_minute": list,
                                                      "calibration": list})

    def constants(self, d: dict) -> None:
        if not self.keys(d, "constants", {"heroes": dict, "items": dict, "abilities": dict}):
            return
        for hid, h in list(d["heroes"].items())[:400]:
            self.keys(h, f"constants.heroes[{hid}]", {"slug": str, "name": str, "img": str})
        for k, it in d["items"].items():
            self.keys(it, f"constants.items[{k}]", {"name": str, "cost": int, "img": str, "is_core": bool,
                                                    "is_neutral": bool, "components": list})
        for k, ab in d["abilities"].items():
            self.keys(ab, f"constants.abilities[{k}]", {"name": str, "is_talent": bool})
        if ATTRIBUTES not in d["abilities"]:
            self.err("constants.abilities", f"missing '{ATTRIBUTES}' (v1.2: stat points)")

    def index(self, d: dict, items_known: set[str]) -> None:
        if not self.keys(d, "index", {"heroes": list, "items": list, "overrated": list, "underrated": list}):
            return
        for i, h in enumerate(d["heroes"]):
            w = f"index.heroes[{i}]"
            if self.keys(h, w, {"id": str, "games": int, "wr": NUM, "lo": NUM, "hi": NUM, "tier": str,
                                "top_core": list, "positions": dict}):
                self.rng(h, w, "wr")
                bad = set(h["positions"]) - (POSITIONS - {"all"})
                if bad:
                    self.err(w, f"positions has unknown keys {sorted(bad)}")
        for i, it in enumerate(d["items"]):
            w = f"index.items[{i}]"
            self.stat(it, w)
            self.keys(it, w, {"key": str, "w0": NUM, "avg_min": NUM})
            if items_known and it.get("key") not in items_known:
                self.err(w, f"item '{it.get('key')}' not in constants")

    def build(self, b: dict, where: str, items_known: set[str], abil_known: set[str]) -> None:
        req = {"games": int, "share": NUM, "wr": NUM, "lo": NUM, "hi": NUM, "facets": list, "starting_items": dict,
               "skill_builds": dict, "boots": list, "early": list, "core_builds": list, "items": list,
               "situational": list, "neutrals": list}
        if not self.keys(b, where, req):
            return
        self.rng(b, where, "wr")
        for i, f in enumerate(b["facets"]):
            self.keys(f, f"{where}.facets[{i}]", {"id": int, "n": int, "share": NUM, "wr": NUM})
        si = b["starting_items"]
        if self.keys(si, f"{where}.starting_items", {"sets": list, "items": list}):
            for i, s in enumerate(si["sets"]):
                w = f"{where}.starting_items.sets[{i}]"
                if self.keys(s, w, {"items": list, "n": int, "share": NUM, "wr": NUM, "lo": NUM, "hi": NUM,
                                    "lane_dw": NUM}):
                    self.rng(s, w, "wr")
                    self._items_exist(s["items"], w, items_known)
        sb = b["skill_builds"]
        if self.keys(sb, f"{where}.skill_builds", {"orders": list, "by_level": list, "talents": list,
                                                   "max_order": list, "talent_levels": list}):
            for i, o in enumerate(sb["orders"]):
                w = f"{where}.skill_builds.orders[{i}]"
                if self.keys(o, w, {"levels": list, "n": int, "share": NUM, "wr": NUM, "lo": NUM, "hi": NUM}):
                    if len(o["levels"]) > 16:
                        self.err(w, f"orders cover levels 1-16, got {len(o['levels'])}")
                    if "talent" in o["levels"]:
                        self.err(w, "the 'talent' placeholder is retired in v1.2: use the real talent key")
                    self._abil_exist(o["levels"], w, abil_known)
            for i, lv in enumerate(sb["by_level"]):
                w = f"{where}.skill_builds.by_level[{i}]"
                if not self.keys(lv, w, {"level": int, "picks": list}):
                    continue
                for j, pk in enumerate(lv["picks"]):
                    wj = f"{w}.picks[{j}]"
                    if not self.keys(pk, wj, {"ability": str, "kind": str, "n": int, "share": NUM}):
                        continue
                    if pk["kind"] not in KINDS:
                        self.err(wj, f"kind '{pk['kind']}' not in {sorted(KINDS)}")
                    elif (pk["kind"] == "attributes") != (pk["ability"] == ATTRIBUTES):
                        self.err(wj, f"kind 'attributes' goes with '{ATTRIBUTES}' only")
                    self.pct(pk, wj, "share")
                    self._abil_exist([pk["ability"]], wj, abil_known)
            for i, tl in enumerate(sb["talent_levels"]):
                w = f"{where}.skill_builds.talent_levels[{i}]"
                if self.keys(tl, w, {"level": int, "talent": NUM, "ability": NUM, "attributes": NUM, "n": int}):
                    if tl["level"] not in (10, 15, 20, 25):
                        self.err(w, f"talent level {tl['level']} not 10/15/20/25")
                    tot = tl["talent"] + tl["ability"] + tl["attributes"]
                    if abs(tot - 100) > 1.5:
                        self.err(w, f"talent + ability + attributes = {tot:.1f}, should be about 100")
            for i, t in enumerate(sb["talents"]):
                w = f"{where}.skill_builds.talents[{i}]"
                if self.keys(t, w, {"level": int, "options": list}):
                    if t["level"] not in (10, 15, 20, 25):
                        self.err(w, f"talent level {t['level']} not 10/15/20/25")
                    for j, op in enumerate(t["options"]):
                        self.keys(op, f"{w}.options[{j}]", {"ability": str, "share": NUM, "wr": NUM, "n": int})
                        if "dw5" not in op:
                            self.err(f"{w}.options[{j}]", "missing 'dw5' (send null until P2)")
        for i, x in enumerate(b["boots"]):
            w = f"{where}.boots[{i}]"
            self.stat(x, w)
            self.keys(x, w, {"key": str, "share": NUM, "avg_min": NUM})
        for i, x in enumerate(b["early"]):
            w = f"{where}.early[{i}]"
            self.stat(x, w)
            self.keys(x, w, {"key": str, "share": NUM, "avg_min": NUM})
        for i, p in enumerate(b["core_builds"]):
            w = f"{where}.core_builds[{i}]"
            if not self.keys(p, w, {"path": list, "n": int, "share": NUM, "wr": NUM, "wr_lo": NUM, "wr_hi": NUM,
                                    "avg_min": list, "dw5": list, "dw5_lo": list, "dw5_hi": list, "tier": str}):
                continue
            L = len(p["path"])
            if L not in (2, 3):
                self.err(w, f"path length {L}, expected 2 or 3")
            for arr in ("avg_min", "dw5", "dw5_lo", "dw5_hi"):
                if len(p[arr]) != L:
                    self.err(w, f"'{arr}' has {len(p[arr])} entries for a path of {L}")
            self.rng(p, w, "wr", "wr_lo", "wr_hi")
            self.tier(p, w)
            self._items_exist(p["path"], w, items_known)
        for i, it in enumerate(b["items"]):
            w = f"{where}.items[{i}]"
            self.stat(it, w)
            if not self.keys(it, w, {"key": str, "matches": int, "buy_rate": NUM, "order_share": dict,
                                     "avg_min": NUM, "median_min": NUM, "w0": NUM, "dw_end": NUM,
                                     "by_order": list, "context": list}):
                continue
            if it.get("n", 0) < 30:
                self.err(w, f"n={it.get('n')} below the n >= 30 export floor")
            self._items_exist([it["key"]], w, items_known)
            if "timing" in it:
                self.timing(it["timing"], f"{w}.timing")
                if it.get("n", 0) < 150:
                    self.err(w, "timing sent for a pair with n < 150")
            self.window(it.get("good_window"), f"{w}.good_window")
            self.context(it["context"], f"{w}.context")
            self.vs(it.get("vs"), f"{w}.vs")
        self._items_exist(b["situational"], f"{where}.situational", items_known)

    def vs(self, vs, where: str) -> None:
        """items[].vs: {"best": [...], "worst": [...]}, entries {hero, n, adj, tier}; best adj > 0, worst adj < 0."""
        if vs is None:
            return
        if not self.keys(vs, where, {"best": list, "worst": list}):
            return
        for side, sign in (("best", 1), ("worst", -1)):
            for i, v in enumerate(vs[side]):
                w = f"{where}.{side}[{i}]"
                if not self.keys(v, w, {"hero": str, "n": int, "adj": NUM}):
                    continue
                if "tier" in v:
                    self.tier(v, w)
                if v["adj"] is not None and v["adj"] * sign <= 0:
                    self.err(w, f"adj {v['adj']} on the wrong list")

    def hero(self, d: dict, name: str, items_known: set[str], abil_known: set[str],
             floor: int = POSITION_FLOOR, solid: int = POSITION_FLOOR) -> None:
        w = f"heroes/{name}"
        if not self.keys(d, w, {"hero": str, "bracket": str, "positions": dict, "matchups": dict}):
            return
        if "all" not in d["positions"]:
            self.err(w, "positions must include 'all'")
        for pos, b in d["positions"].items():
            if pos not in POSITIONS:
                self.err(w, f"unknown position '{pos}'")
                continue
            if pos != "all" and isinstance(b, dict):
                games = b.get("games", 0)
                if games < floor:
                    self.err(f"{w}.positions[{pos}]", f"games={games} below the {floor}-game position floor")
                if "sample" in b and b["sample"] not in SAMPLES:
                    self.err(f"{w}.positions[{pos}]", f"sample '{b['sample']}' not one of {sorted(SAMPLES)}")
                elif "sample" in b and (b["sample"] == "thin") != (games < solid):
                    self.err(f"{w}.positions[{pos}]", f"sample '{b['sample']}' does not match games={games}")
            self.build(b, f"{w}.positions[{pos}]", items_known, abil_known)

    def item(self, d: dict, name: str, items_known: set[str]) -> None:
        w = f"items/{name}"
        if not self.keys(d, w, {"key": str, "bracket": str, "buys": int, "matches": int, "wr": NUM, "w0": NUM,
                                "dw5": NUM, "lo": NUM, "hi": NUM, "dw_end": NUM, "avg_min": NUM, "timing": list,
                                "context": list, "by_order": list, "heroes": dict}):
            return
        self.rng(d, w, "dw5")
        self.timing(d["timing"], f"{w}.timing")
        self.window(d.get("good_window"), f"{w}.good_window")
        self.context(d["context"], f"{w}.context")
        self.keys(d["heroes"], f"{w}.heroes", {"best": list, "worst": list})

    def _items_exist(self, keys, where, known):
        if known:
            for k in keys:
                if k not in known:
                    self.err(where, f"item '{k}' not in constants")

    def _abil_exist(self, keys, where, known):
        if known:
            for k in keys:
                if k not in known:
                    self.err(where, f"ability '{k}' not in constants")


def check(folder: Path) -> list[str]:
    c = Checker()

    def load(rel: str):
        p = folder / rel
        if not p.exists():
            c.err(rel, "file missing")
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            c.err(rel, f"bad JSON: {e}")
            return None

    meta = load("meta.json")
    floor = solid = POSITION_FLOOR
    if meta is not None:
        c.meta(meta)
        pm = meta.get("positions") if isinstance(meta.get("positions"), dict) else {}
        floor, solid = int(pm.get("min_games", floor)), int(pm.get("solid_games", solid))
    const = load("constants.json")
    items_known: set[str] = set()
    abil_known: set[str] = set()
    if const is not None:
        c.constants(const)
        items_known = set(const.get("items", {}))
        abil_known = set(const.get("abilities", {}))
    idx = load("index.json")
    if idx is not None:
        c.index(idx, items_known)
    hero_files = sorted((folder / "heroes").glob("*.json"))
    if not hero_files:
        c.err("heroes/", "no hero files")
    for p in hero_files:
        d = load(f"heroes/{p.name}")
        if d is not None:
            c.hero(d, p.name, items_known, abil_known, floor, solid)
            kb = p.stat().st_size / 1024
            if kb > 150:
                c.err(f"heroes/{p.name}", f"{kb:.0f} KB is over the 150 KB budget (v1.1)")
    item_files = sorted((folder / "items").glob("*.json"))
    if not item_files:
        c.err("items/", "no item files")
    for p in item_files:
        d = load(f"items/{p.name}")
        if d is not None:
            c.item(d, p.name, items_known)
    return c.problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    folder = Path(argv[1])
    problems = check(folder)
    if problems:
        shown = problems[:200]
        print("\n".join(shown))
        if len(problems) > len(shown):
            print(f"... and {len(problems) - len(shown)} more")
        print(f"FAIL: {len(problems)} problem(s) in {folder}")
        return 1
    print(f"PASS: {folder} matches data contract v1.2")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
