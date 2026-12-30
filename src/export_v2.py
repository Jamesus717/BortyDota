"""7.42a contract exporter: writes the per-hero and per-item stats files the new site reads.

Spec: the data contract (kept in the private repo) (v1.1). Checker: site/contract_check.py.

    python src/export_v2.py --out web/public/stats/742a/all
    python src/export_v2.py --out web/public/stats/742a/all --position-min-games 150
    python src/export_v2.py --out web/public/stats/742a/all --copy-to <dir>
    python src/export_v2.py --out <dir> --tables <dir>   # match tables from rust `flatten`, far less memory

Writes meta.json, constants.json, index.json, heroes/<id>.json and items/<key>.json.

How the numbers are made
- Every item purchase (buy) gets W (the buyer team's win % at the buy minute) and dW from the
  out-of-sample per-minute model (data/wpa/minute_wp.csv, one row per match per 60 s):
  W = p_team at the snapshot at or before the buy (pre-horn buys count as minute 0),
  dw5 = p_team five snapshots later minus W (clipped to the last snapshot),
  dw_end = p_team at the last snapshot minus W (we have no sell times, so "held" = to game end).
  Core item buys take the scored values from data/wpa/scored_actions.csv instead when present.
- Win rates carry a Wilson 95% range. dW carries the match-clustered 95% range from
  src/wpa_breakdown.py, so one game can't count ten times.
- Tier by n: 100+ solid, 30-99 thin, under 30 too_few. Units: percent (1 dp), dW in points (2 dp).
- Core item = core_items rule (config/core_items.json), ranked 1st/2nd/3rd by buy time per player.
- Roles: a hero gets a pos-N block from POSITION_MIN_GAMES (100, --position-min-games) games in that role;
  under POSITION_SOLID_GAMES (300) the block says "sample": "thin". meta.json `positions` records both lines.
- items[].vs (all-roles block only): per hero, the enemy heroes the item does best / worst against (vs_lists).
- No NaN in the output: anything without data is left out, or null where the contract wants the key.
"""

from __future__ import annotations

import os
import argparse
import contextlib
import json
import math
import shutil
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
sys.path.insert(0, str(HERE))

import flat_tables  # noqa: E402
from core_items import is_core  # noqa: E402
from wpa_breakdown import clustered_ci  # noqa: E402

CDN = "https://cdn.cloudflare.steamstatic.com"
SOLID, THIN = 100, 30
POSITION_MIN_GAMES = 100    # a role (pos 1-5) gets its own block from this many games (--position-min-games)
POSITION_SOLID_GAMES = 300  # under this a role block is marked "sample": "thin" (site herobuild THIN_ROLE: same line)
ITEM_ROW_MIN = 30          # hero page `items` / `early` floor (contract)
TIMING_MIN = 150           # hero x item timing floor (contract)
FILE_MIN_BUYS = 5          # an item gets its own file and an index row from this many buys
HERO_ITEM_MIN = 10         # a hero needs this many buys of an item to show in its best/worst list
MATCHUP_MIN = 5
VS_ROW_MIN = SOLID         # an item row needs this many buys on the hero before it gets vs lists
VS_MIN_BUYS = THIN         # buys of the item on this hero against one enemy hero to enter vs.best/worst
VS_K = 100                 # buys at which an enemy adjustment counts half (shrinks small samples towards 0)
VS_TOP = 3                 # entries per list (the site shows up to 3)
HERO_KB_BUDGET = 150
KEEP_ROWS = 6              # shrink() leaves a role this many item rows (a full inventory) if the file can fit
BOOTS = {"power_treads", "phase_boots", "arcane_boots", "tranquil_boots", "travel_boots", "travel_boots_2",
         "boots_of_bearing"}
EXTRA_ITEMS = {"aghanims_shard", "bottle"}   # ordinary items for the page though they have no recipe
NEUTRAL_TIER_MINUTES = (15, 25, 35, 60)      # neutral tier 1 unlocks at 5:00, 2 at 15:00, ... 5 at 60:00
MEDALS = {1: "Herald", 2: "Guardian", 3: "Crusader", 4: "Archon", 5: "Legend", 6: "Ancient", 7: "Divine",
          8: "Immortal"}
GRADE = {"a_min_dw": 1.5, "f_max_dw": -1.5, "min_buys": 100}


# --- small maths -------------------------------------------------------------------------------

def tier_of(n: int) -> str:
    return "solid" if n >= SOLID else "thin" if n >= THIN else "too_few"


def wilson(wins: int, n: int) -> tuple[float, float]:
    """95% Wilson interval for a win rate, in percent."""
    if n <= 0:
        return 0.0, 100.0
    z, p = 1.96, wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half) * 100, min(1.0, centre + half) * 100


def r1(x) -> float | None:
    return None if x is None or not math.isfinite(float(x)) else round(float(x), 1)


def r2(x) -> float | None:
    return None if x is None or not math.isfinite(float(x)) else round(float(x), 2)


def wr_fields(wins: int, n: int, prefix: str = "") -> dict:
    lo, hi = wilson(wins, n)
    return {"wr": r1(wins / n * 100), f"{prefix}lo": r1(lo), f"{prefix}hi": r1(hi)}


def dw_ci(points: pd.Series, matches: pd.Series) -> tuple[float | None, float | None, float | None]:
    """Mean dW in points with the match-clustered 95% range."""
    mean, lo, hi = clustered_ci(points, matches)
    if not math.isfinite(mean):
        return None, None, None
    return r2(mean), r2(lo), r2(hi)


def grade(n: int, dw: float | None, lo: float | None, hi: float | None) -> str:
    """A to F from the 5-minute dW range, same cut-offs as the site's report card (config/core_items.json)."""
    if n < GRADE["min_buys"] or dw is None or lo is None or hi is None:
        return "?"
    if lo > 0:
        return "A" if dw >= GRADE["a_min_dw"] else "B"
    if hi < 0:
        return "F" if dw <= GRADE["f_max_dw"] else "D"
    return "C"


def clean(obj):
    """JSON-safe copy: numpy to python, NaN/inf to None."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return float(obj) if math.isfinite(float(obj)) else None
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def write_json(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(clean(obj), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    return len(text.encode("utf-8")) + 1


# --- positions ---------------------------------------------------------------------------------

def fallback_positions(team: list[dict]) -> dict[int, int]:
    """Position 1-5 for one team when STRATZ gave none: top 3 by net worth are the cores, placed by
    lane_role (1 safe = pos 1, 2 mid = pos 2, 3 off = pos 3) when the three roles are all different,
    else by net-worth rank; the other two are 4 and 5 by net worth."""
    ranked = sorted(team, key=lambda p: -(p.get("net_worth") or 0))
    out: dict[int, int] = {}
    cores = ranked[:3]
    roles = [p.get("lane_role") or 0 for p in cores]
    if sorted(roles) == [1, 2, 3]:
        for p in cores:
            out[p["player_slot"]] = int(p["lane_role"])
    else:
        for i, p in enumerate(cores):
            out[p["player_slot"]] = i + 1
    for i, p in enumerate(ranked[3:5]):
        out[p["player_slot"]] = 4 + i
    return out


def position_agreement(matches: list[dict]) -> tuple[int, int]:
    """(agree, total) of the fallback rule against the source position, where the source has one."""
    agree = total = 0
    for m in matches:
        for side in (lambda s: s < 128, lambda s: s >= 128):
            team = [p for p in m["players"] if side(p["player_slot"])]
            if not team or any(p.get("position") not in (1, 2, 3, 4, 5) for p in team):
                continue
            guess = fallback_positions(team)
            for p in team:
                total += 1
                agree += guess.get(p["player_slot"]) == p["position"]
    return agree, total


# --- loading -----------------------------------------------------------------------------------

def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# Keys the exporter never reads. Dropped on load: a parsed match is ~0.5 MB in memory with them,
# ~0.14 MB without, so 111k games need ~15 GB instead of ~56 GB.
UNUSED_MATCH_KEYS = ("metadata", "objectives", "radiant_xp_adv", "od_data", "stratz")
UNUSED_PLAYER_KEYS = ("networth_t", "xp_t", "gold_t", "times", "obs_log", "sen_log", "obs_left_log", "sen_left_log")


def load_matches(data: Path, window: dict | None, wp_ids: set[int]) -> list[dict]:
    out = []
    low = (window or {}).get("min_start_time")
    high = (window or {}).get("max_start_time")
    for path in sorted((data / "matches").glob("*.json")):
        try:
            m = read_json(path)
        except (OSError, ValueError):
            continue
        st = m.get("start_time")
        if m.get("match_id") not in wp_ids or not isinstance(m.get("players"), list) or len(m["players"]) != 10:
            continue
        if isinstance(st, (int, float)) and ((low is not None and st < low) or (high is not None and st >= high)):
            continue
        if m.get("radiant_win") is None:
            continue
        for k in UNUSED_MATCH_KEYS:
            m.pop(k, None)
        for p in m["players"]:
            for k in UNUSED_PLAYER_KEYS:
                p.pop(k, None)
        out.append(m)
    return out


def source_of(match: dict) -> str:
    """STRATZ conversions say so; OpenDota parses carry no source tag."""
    return match.get("source") or "opendota"


def new_items(d: Data) -> list[str]:
    """Items added this patch (patch_window.json new_items) that exist in items.json."""
    return [k for k in (d.window or {}).get("new_items", []) if k in d.items]


def new_items_sample(d: Data) -> dict | None:
    """STRATZ drops buys of items it doesn't know yet, so new-item stats come only from OpenDota games."""
    keys = new_items(d)
    if not keys:
        return None
    od = sum(source_of(m) == "opendota" for m in d.matches)
    return {"source": "opendota", "matches": od, "items": keys,
            "note": f"New 7.42 items: STRATZ does not report their purchases yet, so their numbers come from "
                    f"the {od:,} OpenDota-parsed games only (of {len(d.matches):,})."}


def trackable(key: str, items: dict, core_cfg: dict, neutral_keys: set[str]) -> bool:
    """An item the pages report on: assembled (or listed as ordinary), not a recipe, consumable or neutral."""
    it = items.get(key)
    if it is None or key in neutral_keys or key.startswith("recipe_"):
        return False
    if str(it.get("qual") or "").startswith("consumable"):
        return False
    return bool(it.get("created")) or key in EXTRA_ITEMS or key in core_cfg["include"]


def components(items: dict, key: str, seen: set | None = None) -> set[str]:
    """Every item that goes into `key`, all the way down (recipes left out)."""
    seen = set() if seen is None else seen
    for part in (items.get(key) or {}).get("components") or []:
        if part not in seen:
            seen.add(part)
            components(items, part, seen)
    return seen


COLLAPSE_SECONDS = 180
COLLAPSE_BATCH = 200_000  # buys handled at once (bounds the merge below); a batch holds whole player-games


def collapsed_components(buys: pd.DataFrame, items: dict, window: float = COLLAPSE_SECONDS,
                         batch: int = COLLAPSE_BATCH) -> pd.Series:
    """Borty's rule: a part built straight into a bigger item is shown as the bigger item only, in build
    order and early-item lists. Item stats still count it (dropping it needed to know the future).
    "Straight away" = the big item comes within `window` seconds AND no other tracked item is bought
    in between (only more parts of the big item). Sange -> Sange and Yasha (median 26 s) and
    Kaya -> Meteor Hammer (median 84 s, farming the Crown) collapse; Yasha held while other items
    are bought, then Manta, stays its own step. `buys` must hold only tracked items. True = such a part."""
    keys = set(buys["key"].unique())
    parents: dict[str, list[str]] = {}
    for big in keys:
        for part in components(items, big):
            if part in keys:
                parents.setdefault(part, []).append(big)
    gone = pd.Series(False, index=buys.index)
    if not parents:
        return gone
    order = np.argsort(buys["pid"].to_numpy(), kind="stable")
    pids = buys["pid"].to_numpy()[order]
    columns = buys.columns.get_indexer(["pid", "key", "t", "idx"])
    start = 0
    while start < len(order):  # a part and its bigger item share a pid, so batches don't change the result
        end = int(np.searchsorted(pids, pids[min(start + batch, len(order)) - 1], side="right"))
        gone.loc[_collapsed(buys.iloc[order[start:end], columns], items, parents, window)] = True
        start = end
    return gone


def _collapsed(buys: pd.DataFrame, items: dict, parents: dict[str, list[str]], window: float) -> list:
    """Index labels of the parts to drop among these buys."""
    part_rows = buys[buys["key"].isin(parents)]
    if part_rows.empty:
        return []
    part_rows = part_rows.assign(big=part_rows["key"].map(parents)).explode("big").reset_index()
    big_rows = buys[["pid", "key", "t", "idx"]].rename(columns={"key": "big", "t": "t_big", "idx": "idx_big"})
    pairs = part_rows.merge(big_rows, on=["pid", "big"])
    hit = pairs[(pairs["idx_big"] > pairs["idx"]) & (pairs["t_big"] >= pairs["t"])
                & (pairs["t_big"] - pairs["t"] <= window)]
    if hit.empty:
        return []
    gone = []
    seq = {pid: list(zip(g["idx"], g["key"]))
           for pid, g in buys[buys["pid"].isin(hit["pid"].unique())].sort_values("idx").groupby("pid")}
    parts_of: dict[str, set[str]] = {}
    for row in hit.itertuples(index=False):
        allowed = parts_of.setdefault(row.big, components(items, row.big))
        between = (k for i, k in seq[row.pid] if row.idx < i < row.idx_big)
        if all(k in allowed for k in between):
            gone.append(row.index)
    return gone


def neutral_tier_by_time(seconds: float) -> int:
    return 1 + sum(seconds >= m * 60 for m in NEUTRAL_TIER_MINUTES)


class Data:
    """Everything the exporter reads, flattened into two frames: player-games (pg) and buys."""

    def __init__(self, data: Path, config: Path, tables: Path | None = None):
        self.data = data
        consts = data / "constants"
        self.items = read_json(consts / "items.json")
        self.heroes = read_json(consts / "heroes.json")
        self.ability_ids = read_json(consts / "ability_ids.json")
        self.abilities = read_json(consts / "abilities.json")
        self.hero_abilities = read_json(consts / "hero_abilities.json")
        self.window = read_json(config / "patch_window.json") if (config / "patch_window.json").exists() else None
        if (config / "phase1.json").exists():  # Blink etc.: bought outright, no recipe, still core
            EXTRA_ITEMS.update(read_json(config / "phase1.json").get("core_items", {}).get("include", []))
        cc = read_json(config / "core_items.json")
        self.core_cfg = {"min_cost": int(cc["min_cost"]), "include": list(cc.get("include", [])),
                         "exclude": list(cc.get("exclude", [])), "grades": cc.get("grades", {})}
        for k in ("a_min_dw", "f_max_dw"):
            if self.core_cfg["grades"].get(k) is not None:
                GRADE[k] = float(self.core_cfg["grades"][k])
        if self.core_cfg["grades"].get("min_buys") is not None:
            GRADE["min_buys"] = int(self.core_cfg["grades"]["min_buys"])
        wp = pd.read_csv(data / "wpa" / "minute_wp.csv", usecols=["match_id", "snapshot_time", "p_radiant"])
        wp_ids = set(wp["match_id"].unique())
        if tables:
            flat = self._read_tables(tables, wp_ids)
        else:
            self.matches = load_matches(data, self.window, wp_ids)
            self.position_agree = position_agreement(self.matches)
        self.metrics = read_json(data / "model" / "crossfit_metrics.json")
        self.wp = wp
        del wp  # so _wp_matrix can free the unfiltered rows
        self._wp_matrix()
        if tables:
            self._take_tables(flat)
        else:
            self._flatten()
        self._price()
        self._override_with_scored(data / "wpa" / "scored_actions.csv")
        self._derive()

    def _read_tables(self, directory: Path, wp_ids: set[int]) -> dict:
        flat = flat_tables.read(directory, lambda a: norm_ability(self.ability_ids.get(str(a))))
        meta, window = flat["meta"], self.window or {}
        tracked = sorted(k for k in self.items if trackable(k, self.items, self.core_cfg, set()))
        if (meta["window"] != [window.get("min_start_time"), window.get("max_start_time")]
                or meta["tracked"] != tracked or meta["wp_matches"] != len(wp_ids)
                or any(m["match_id"] not in wp_ids for m in flat["matches"])):
            raise SystemExit(f"{directory} was built from another patch window, item list or minute_wp.csv: "
                             "run flatten again")
        self.matches = flat["matches"]  # match_id, radiant_win, start_time, source only
        self.position_agree = tuple(meta["position_agree"])
        return flat

    def _take_tables(self, flat: dict) -> None:
        self._set_neutrals(flat["neutral_obs"])
        self.pg, self.buys = flat.pop("pg"), flat.pop("buys")  # pop: no second reference

    def _set_neutrals(self, neutral_obs: dict[str, list[int]]) -> None:
        self.neutral_tier = {k: Counter(v).most_common(1)[0][0] for k, v in neutral_obs.items()}
        self.neutral_keys = set(neutral_obs)

    # model probabilities as a matrix: row = match, column = minute (snapshot_time // 60)
    def _wp_matrix(self) -> None:
        ids = [m["match_id"] for m in self.matches]
        self.mi_of = {mid: i for i, mid in enumerate(ids)}
        wp = self.wp = self.wp[self.wp["match_id"].isin(self.mi_of)]  # only the exported matches
        width = int(wp["snapshot_time"].max() // 60) + 1 if len(wp) else 1
        mat = np.full((len(ids), width), np.nan)
        rows = wp["match_id"].map(self.mi_of).to_numpy()
        cols = (wp["snapshot_time"].to_numpy() // 60).astype(int)
        mat[rows, cols] = wp["p_radiant"].to_numpy()
        self.last = np.zeros(len(ids), dtype=int)
        for i in range(len(ids)):
            ok = np.flatnonzero(~np.isnan(mat[i]))
            if len(ok) == 0:
                mat[i, 0] = 0.5
                continue
            self.last[i] = ok[-1]
            filled = pd.Series(mat[i, : ok[-1] + 1]).ffill().bfill().to_numpy()
            mat[i, : ok[-1] + 1] = filled
        self.P = mat

    def p_team(self, mi: np.ndarray, minute: np.ndarray, radiant: np.ndarray) -> np.ndarray:
        col = np.minimum(np.maximum(minute, 0), self.last[mi])
        p = self.P[mi, col]
        return np.where(radiant, p, 1 - p)

    def _flatten(self) -> None:
        pg_rows, buy_rows = [], []
        neutral_obs: dict[str, list[int]] = {}
        for mi, m in enumerate(self.matches):
            adv = m.get("radiant_gold_adv") or []
            guess = {}
            for side in (lambda s: s < 128, lambda s: s >= 128):
                team = [p for p in m["players"] if side(p["player_slot"])]
                if any(p.get("position") not in (1, 2, 3, 4, 5) for p in team):
                    guess.update(fallback_positions(team))
            for p in m["players"]:
                slot = p["player_slot"]
                radiant = slot < 128
                won = bool(m["radiant_win"]) == radiant
                pos = p.get("position") if p.get("position") in (1, 2, 3, 4, 5) else guess.get(slot)
                pid = len(pg_rows)
                abil = [norm_ability(self.ability_ids.get(str(a))) if a else None
                        for a in (p.get("ability_upgrades_arr") or [])]
                neutrals = []
                for h in p.get("neutral_item_history") or []:
                    key = h.get("item_neutral")
                    if key:
                        neutrals.append(key)
                        neutral_obs.setdefault(key, []).append(neutral_tier_by_time(h.get("time") or 0))
                pre = sorted(e["key"] for e in (p.get("purchase_log") or []) if e["time"] < 0 and e["key"] in self.items
                             and not e["key"].startswith("recipe_"))
                pg_rows.append({"pid": pid, "mid": m["match_id"], "mi": mi, "slot": slot, "radiant": radiant,
                                "hero": int(p["hero_id"]), "pos": pos, "facet": int(p.get("hero_variant") or 0),
                                "won": won, "abil": abil, "neutrals": neutrals, "pre": pre,
                                "source": source_of(m)})
                for idx, e in enumerate(p.get("purchase_log") or []):
                    t = e["time"]
                    minute = 0 if t < 0 else int(t // 60)
                    lead = np.nan
                    if adv:
                        a = adv[min(minute, len(adv) - 1)]
                        lead = a if radiant else -a
                    buy_rows.append((pid, m["match_id"], mi, slot, idx, e["key"], t, radiant, won, lead))
        self._set_neutrals(neutral_obs)
        self.pg = pd.DataFrame(pg_rows)
        buys = pd.DataFrame(buy_rows, columns=["pid", "mid", "mi", "slot", "idx", "key", "t", "radiant", "won",
                                               "lead"])
        keep = buys["key"].map(lambda k: trackable(k, self.items, self.core_cfg, self.neutral_keys)).astype(bool)
        buys = buys[keep].astype({"pid": int, "mid": int, "mi": int, "slot": int, "idx": int, "t": float,
                                  "radiant": bool, "won": bool, "lead": float})
        self.buys = buys.reset_index(drop=True)

    def _price(self) -> None:
        buys = self.buys
        buys["minute"] = np.where(buys["t"] < 0, 0, buys["t"] // 60).astype(int)
        buys["pre_horn"] = buys["t"] < 0
        mi, minute, rad = buys["mi"].to_numpy(), buys["minute"].to_numpy(), buys["radiant"].to_numpy()
        buys["W"] = self.p_team(mi, minute, rad)
        buys["dw5"] = self.p_team(mi, minute + 5, rad) - buys["W"]
        buys["dw_end"] = self.p_team(mi, self.last[mi], rad) - buys["W"]
        if len(self.pg):
            pgm, pgr = self.pg["mi"].to_numpy(), self.pg["radiant"].to_numpy()
            zeros = np.zeros(len(self.pg), dtype=int)
            self.pg["lane_dw"] = self.p_team(pgm, zeros + 10, pgr) - self.p_team(pgm, zeros, pgr)
        self.pg = self.pg.set_index("pid", drop=False)

    def _override_with_scored(self, path: Path) -> None:
        """Core item buys: take W / dW from the scored table (the headline numbers on the site today)."""
        if not path.exists() or self.buys.empty:
            return
        cols = ["match_id", "player_slot", "purchase_log_index", "p_team_start", "delta_w_5m", "delta_w"]
        s = pd.read_csv(path, usecols=cols).rename(columns={"match_id": "mid", "player_slot": "slot",
                                                            "purchase_log_index": "idx"})
        if s.empty:
            return
        merged = self.buys[["mid", "slot", "idx"]].merge(s, on=["mid", "slot", "idx"], how="left")  # keys only: small
        for mine, theirs in (("W", "p_team_start"), ("dw5", "delta_w_5m"), ("dw_end", "delta_w")):
            ok = merged[theirs].notna().to_numpy()
            self.buys.loc[ok, mine] = merged.loc[ok, theirs].to_numpy()

    def _derive(self) -> None:
        self.collapsed = 0
        del self.buys["mi"]  # not read after pricing; not worth copying below
        b = self.buys
        b["part"] = collapsed_components(b, self.items) if len(b) else False
        self.collapsed = int(b["part"].sum())
        b["hero"] = b["pid"].map(self.pg["hero"])
        costs = {k: self.items[k].get("cost") for k in b["key"].unique()}
        b["is_core"] = b["key"].map(lambda k: k not in BOOTS and is_core(k, costs.get(k), self.core_cfg)).astype(bool)
        order = b.loc[b["is_core"] & ~b["part"], ["pid", "t", "idx"]].sort_values(["pid", "t", "idx"], kind="mergesort")
        b["core_order"] = np.nan
        b.loc[order.index, "core_order"] = order.groupby("pid").cumcount().to_numpy() + 1
        first = order.groupby("pid")["t"].min()
        b["first_core_t"] = b["pid"].map(first)
        del b["idx"]
        b["dw_end_adj"] = end_vs_typical(b)
        self.pg_by_hero = self.pg.groupby("hero").indices  # row numbers; hero_file takes one hero at a time
        # each player-game seen from the other team: (mid, buyer side) -> the 5 enemy heroes
        self.enemies = pd.DataFrame({"mid": self.pg["mid"].to_numpy(), "radiant": ~self.pg["radiant"].to_numpy(),
                                     "enemy": self.pg["hero"].to_numpy()}) if len(self.pg) else \
            pd.DataFrame(columns=["mid", "radiant", "enemy"])
        self.top_core: dict[int, list[str]] = {}


def end_vs_typical(b: pd.DataFrame) -> pd.Series:
    """Carried to the end of the game, against a typical core buy at the same point: the buyer's
    result (1/0) minus W, minus the mean of that for every core buy in the same 3-minute bucket and
    win % decile. Borty's 2026-11-27 question: dw5 misses items that pay off in late fights (Assault
    Cuirass, Shiva's: +2-3 here, ~0 at 5 min). The baseline takes out the game-time drift of the
    model and the extra wins buyers get on average, so 0 means "as good as a typical core item then"."""
    if b.empty:
        return pd.Series(dtype=float)
    out = b["won"].astype(float) - b["W"]
    cell = (b["minute"] // 3).clip(upper=20) * 10 + (b["W"] * 10).clip(0, 9.999).astype(int)
    core = b["is_core"].to_numpy()
    if "part" in b:
        core = core & ~b["part"].to_numpy()  # the baseline stays one row per build step
    base = out[core].groupby(cell[core]).mean() if core.any() else pd.Series(dtype=float)
    return out - cell.map(base).fillna(out[core].mean() if core.any() else 0.0)


# --- stat rows ---------------------------------------------------------------------------------

def first_buys(buys: pd.DataFrame) -> pd.DataFrame:
    """One row per player-game and item, the first buy: item numbers count players in games, not buys."""
    return buys[~buys.sort_values("t", kind="mergesort").duplicated(["pid", "key"]).sort_index()]


def buy_stats(sub: pd.DataFrame) -> dict:
    """The common numbers for a set of buys (item callers pass first_buys)."""
    n = len(sub)
    wins = int(sub["won"].sum())
    dw, lo, hi = dw_ci(sub["dw5"] * 100, sub["mid"])
    adj, end_lo, end_hi = dw_ci(sub["dw_end_adj"] * 100, sub["mid"]) if "dw_end_adj" in sub else (None,) * 3
    return {"n": n, "matches": int(sub["mid"].nunique()), **wr_fields(wins, n),
            "w0": r1(sub["W"].mean() * 100), "dw5": dw, "lo": lo, "hi": hi,
            "dw_end": r2(sub["dw_end"].mean() * 100), "dw_end_adj": adj, "end_lo": end_lo, "end_hi": end_hi, "avg_min": r1(sub["t"].clip(lower=0).mean() / 60),
            "median_min": r1(sub["t"].clip(lower=0).median() / 60), "tier": tier_of(n)}


def timing_buckets(sub: pd.DataFrame) -> list[dict]:
    """3-minute buckets merged until each has n >= 30, so the curve has no thin bins."""
    if len(sub) < THIN:
        return []
    bins = (sub["minute"] // 3 * 3).to_numpy()
    edges = sorted(set(bins))
    groups: list[list[int]] = []
    cur: list[int] = []
    n_cur = 0
    count = Counter(bins)
    for e in edges:
        cur.append(e)
        n_cur += count[e]
        if n_cur >= THIN:
            groups.append(cur)
            cur, n_cur = [], 0
    if cur:
        if groups:
            groups[-1].extend(cur)
        else:
            groups.append(cur)
    out = []
    for g in groups:
        part = sub[(bins >= g[0]) & (bins <= g[-1])]
        n = len(part)
        wins = int(part["won"].sum())
        dw, lo, hi = dw_ci(part["dw5"] * 100, part["mid"])
        out.append({"from": int(g[0]), "to": int(g[-1] + 3), "n": n, **wr_fields(wins, n, "wr_"),
                    "w0": r1(part["W"].mean() * 100), "dw5": dw, "lo": lo, "hi": hi, "tier": tier_of(n)})
    return out


def good_window(buckets: list[dict]) -> dict | None:
    """The longest run of buckets whose whole dW range is above 0."""
    best: list[dict] = []
    run: list[dict] = []
    for b in buckets:
        if b["lo"] is not None and b["lo"] > 0:
            run.append(b)
            if len(run) > len(best):
                best = list(run)
        else:
            run = []
    return {"from": best[0]["from"], "to": best[-1]["to"]} if best else None


def context_rows(sub: pd.DataFrame) -> list[dict]:
    """dW by net-worth lead at the buy minute: behind under -3k, even within 3k, ahead over +3k."""
    out = []
    lead = sub["lead"]
    for state, mask in (("behind", lead < -3000), ("even", (lead >= -3000) & (lead <= 3000)),
                        ("ahead", lead > 3000)):
        part = sub[mask]
        if part.empty:
            continue
        dw, lo, hi = dw_ci(part["dw5"] * 100, part["mid"])
        out.append({"state": state, "n": len(part), "dw5": dw, "lo": lo, "hi": hi})
    return out


def by_order_rows(sub: pd.DataFrame) -> list[dict]:
    out = []
    core = sub[sub["core_order"].notna()]
    for order in range(1, 6):
        part = core[core["core_order"] == order]
        if part.empty:
            continue
        dw, lo, hi = dw_ci(part["dw5"] * 100, part["mid"])
        out.append({"order": order, "n": len(part), "dw5": dw, "lo": lo, "hi": hi,
                    "avg_min": r1(part["t"].clip(lower=0).mean() / 60)})
    return out


def order_share(sub: pd.DataFrame) -> dict:
    core = sub[sub["core_order"].notna()]
    if core.empty:
        return {}
    counts = core["core_order"].astype(int).value_counts()
    return {str(int(k)): r1(v / len(core) * 100) for k, v in sorted(counts.items()) if k <= 5}


# --- one hero position block -------------------------------------------------------------------

def start_block(pg: pd.DataFrame) -> dict:
    games = len(pg)
    sets = Counter(tuple(p) for p in pg["pre"] if p)
    rows = []
    for combo, n in sets.most_common(5):
        sel = pg[pg["pre"].map(lambda p, c=combo: tuple(p) == c)]
        wins = int(sel["won"].sum())
        rows.append({"items": list(combo), "n": n, "share": r1(n / games * 100), **wr_fields(wins, n),
                     "lane_dw": r2(sel["lane_dw"].mean() * 100)})
    per_key: Counter = Counter()
    counts: Counter = Counter()
    for pre in pg["pre"]:
        for k, c in Counter(pre).items():
            per_key[k] += 1
            counts[k] += c
    items = [{"key": k, "share": r1(v / games * 100), "avg_count": r1(counts[k] / v)}
             for k, v in per_key.most_common(10)]
    return {"sets": rows, "items": items}


ATTRIBUTES = "special_bonus_attributes"
ATTRIBUTE_KEYS = {"special_bonus_attributes", "attribute_bonus", "invoker_attribute_bonus"}
TALENT_LEVELS = (10, 15, 20, 25)
MIN_SKILL_N = 30
# ability_upgrades_arr holds one entry per skill POINT, not per hero level. Heroes get no
# point at levels 17, 19, 21-24 and 26, so point 17 = level 18, 18 = 20, 19 = 25, 20 = 27, ... 23 = 30.
SKILL_POINT_LEVELS = (*range(1, 17), 18, 20, 25, *range(27, 31))
INVOKER = 74  # skills at every level: up to 25 points seen in 7.42a games, none skipped


def point_levels(hero_id: int | None) -> tuple[int, ...]:
    """Hero level of each skill point (index 0 = first point) for this hero."""
    return tuple(range(1, 31)) if hero_id == INVOKER else SKILL_POINT_LEVELS


def norm_ability(key: str | None) -> str | None:
    """Attribute points have several ids (730, 5002, Invoker's 5690); report one key."""
    return ATTRIBUTES if key in ATTRIBUTE_KEYS else key


def ability_kind(key: str) -> str:
    if key == ATTRIBUTES:
        return "attributes"
    return "talent" if key.startswith("special_bonus") else "ability"


def exact_orders(abil: list, won: list, games: int, depth: int, top: int = 3) -> list[dict]:
    orders: Counter = Counter()
    order_wins: Counter = Counter()
    for a, w in zip(abil, won):
        if len(a) >= depth and all(a[:depth]):
            levels = tuple(a[:depth])
            orders[levels] += 1
            order_wins[levels] += w
    return [{"levels": list(k), "n": n, "share": r1(n / games * 100), **wr_fields(int(order_wins[k]), n)}
            for k, n in orders.most_common(top) if n >= MIN_SKILL_N]


def skill_block(pg: pd.DataFrame, hero_name: str, hero_abilities: dict, hero_id: int | None = None) -> dict:
    games = len(pg)
    abil = list(pg["abil"])
    won = list(pg["won"])
    levels_of_point = point_levels(hero_id)
    point_of_level = {lv: i + 1 for i, lv in enumerate(levels_of_point)}
    # orders (v1.2): top 3 exact orders of levels 1-16 with n >= 30, else levels 1-10
    order_rows = exact_orders(abil, won, games, 16) or exact_orders(abil, won, games, 10)
    # by level (v1.2): every hero level reached by >= 30 players; picks with share >= 2% (at least top 4)
    by_level = []
    for point, level in enumerate(levels_of_point, start=1):
        picks = Counter(a[point - 1] for a in abil if len(a) >= point and a[point - 1])
        reached = sum(picks.values())
        if reached < MIN_SKILL_N:
            continue
        ranked = picks.most_common()
        keep = [(k, v) for i, (k, v) in enumerate(ranked) if i < 4 or v / reached * 100 >= 2]
        by_level.append({"level": level, "picks": [
            {"ability": k, "kind": ability_kind(k), "n": v, "share": r1(v / reached * 100)} for k, v in keep]})
    # talent_levels (v1.2): what players took with the point they get at hero level 10/15/20/25
    talent_levels = []
    for level in TALENT_LEVELS:
        point = point_of_level[level]
        kinds = Counter(ability_kind(a[point - 1]) for a in abil if len(a) >= point and a[point - 1])
        n = sum(kinds.values())
        if n:
            talent_levels.append({"level": level, "n": n, **{k: r1(kinds[k] / n * 100)
                                                           for k in ("talent", "ability", "attributes")}})
    # talents: tier 1-4 of the hero's talent list = level 10/15/20/25
    tier_of_talent = {t["name"]: int(t["level"]) for t in (hero_abilities.get(hero_name) or {}).get("talents", [])}
    picked: dict[int, Counter] = {}
    picked_w: dict[int, Counter] = {}
    for a, w in zip(abil, won):
        seen_tiers: set[int] = set()  # levels 27-30 buy a tier's other talent: not the tier's choice
        for k in a:
            if k in tier_of_talent and tier_of_talent[k] not in seen_tiers:
                tr = tier_of_talent[k]
                seen_tiers.add(tr)
                picked.setdefault(tr, Counter())[k] += 1
                picked_w.setdefault(tr, Counter())[k] += w
    talents = []
    for tr in sorted(picked):
        total = sum(picked[tr].values())
        opts = []
        for k, n in picked[tr].most_common():
            opts.append({"ability": k, "share": r1(n / total * 100), "n": n,
                         **wr_fields(int(picked_w[tr][k]), n), "dw5": None})
        talents.append({"level": 10 + 5 * (tr - 1), "options": opts})
    # max order: the order the basic abilities reach 4 points
    max_orders: Counter = Counter()
    max_wins: Counter = Counter()
    for a, w in zip(abil, won):
        seen: Counter = Counter()
        order = []
        for k in a:
            if not k or ability_kind(k) != "ability":
                continue
            seen[k] += 1
            if seen[k] == 4:
                order.append(k)
            if len(order) == 3:
                break
        if len(order) >= 2:
            max_orders[tuple(order)] += 1
            max_wins[tuple(order)] += w
    max_rows = [{"order": list(k), "n": n, "share": r1(n / games * 100), "wr": r1(max_wins[k] / n * 100)}
                for k, n in max_orders.most_common(3)]
    return {"orders": order_rows, "by_level": by_level, "talent_levels": talent_levels,
            "talents": talents, "max_order": max_rows}


def core_builds(core: pd.DataFrame, games: int) -> list[dict]:
    """Top 6 three-item paths by n, plus the top 10 two-item prefixes as their own rows."""
    if core.empty:
        return []
    steps = core[core["core_order"] <= 3]
    wide = {}
    for col in ("key", "t", "dw5"):
        wide[col] = steps.pivot(index="pid", columns="core_order", values=col)
    keys, ts, dws = wide["key"], wide["t"].reindex(columns=[1, 2, 3]), wide["dw5"]
    meta = steps.groupby("pid")[["mid", "won"]].first()
    rows = []

    def make(length: int, limit: int) -> None:
        cols = list(range(1, length + 1))
        have = keys.reindex(columns=cols).dropna().index
        if len(have) == 0:
            return
        paths = keys.loc[have, cols].apply(tuple, axis=1)
        groups = paths.groupby(paths).groups
        ranked = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:limit]
        for path, pids in ranked:
            n = len(pids)
            wins = int(meta.loc[pids, "won"].sum())
            d = {c: dw_ci(dws.loc[pids, c] * 100, meta.loc[pids, "mid"]) for c in cols}
            rows.append({"path": list(path), "n": n, "share": r1(n / games * 100),
                         **wr_fields(wins, n, "wr_"),
                         "avg_min": [r1(ts.loc[pids, c].clip(lower=0).mean() / 60) for c in cols],
                         "dw5": [d[c][0] for c in cols], "dw5_lo": [d[c][1] for c in cols],
                         "dw5_hi": [d[c][2] for c in cols], "tier": tier_of(n)})

    make(3, 6)
    make(2, 10)
    return rows


def vs_lists(buys: pd.DataFrame, enemies: pd.DataFrame, keys) -> dict[str, dict]:
    """Per item (one hero's buys): the enemy heroes it does best and worst against.

    adj = how much more ΔW (5 min, points) this item adds on this hero when that enemy is in the game than it
    does on this hero overall: the mean of (buy dw5 - the hero's mean dw5 for the item) over those buys,
    shrunk towards 0 as sum / (n + VS_K), so a small sample can't top the list on luck. Only enemies with
    VS_MIN_BUYS+ buys count; `tier` is tier_of(n) ("thin" under SOLID buys: show it as low-sample).
    best: adj > 0, biggest first; worst: adj < 0, most negative first; VS_TOP each. Same idea as draft.json
    `vs` (src/export_draft.py), but per hero rather than pooled over every buyer."""
    keys = set(keys)
    empty = {k: {"best": [], "worst": []} for k in keys}
    b = buys.loc[buys["key"].isin(keys), ["key", "mid", "radiant", "dw5"]].dropna(subset=["dw5"])
    if b.empty or enemies.empty:
        return empty
    b = b.assign(resid=b["dw5"] - b.groupby("key")["dw5"].transform("mean"))
    long = b.merge(enemies, on=["mid", "radiant"], how="inner")
    g = long.groupby(["key", "enemy"])["resid"].agg(n="size", total="sum").reset_index()
    g = g[g["n"] >= VS_MIN_BUYS]
    g["adj"] = (g["total"] / (g["n"] + VS_K) * 100).round(2)   # rounded first: float noise is not a signal
    out = empty
    for key, rows in g.groupby("key"):
        def entry(r) -> dict:
            return {"hero": str(int(r.enemy)), "n": int(r.n), "adj": float(r.adj), "tier": tier_of(int(r.n))}
        pos = rows[rows["adj"] > 0].sort_values(["adj", "enemy"], ascending=[False, True]).head(VS_TOP)
        neg = rows[rows["adj"] < 0].sort_values(["adj", "enemy"], ascending=[True, True]).head(VS_TOP)
        out[key] = {"best": [entry(r) for r in pos.itertuples()], "worst": [entry(r) for r in neg.itertuples()]}
    return out


def hero_block(d: Data, hero_id: int, pg: pd.DataFrame, buys: pd.DataFrame, total_games: int,
               with_vs: bool = False) -> dict:
    games = len(pg)
    wins = int(pg["won"].sum())
    name = d.heroes[str(hero_id)]["name"]
    facets = []
    for fid, g in pg[pg["facet"] != 0].groupby("facet"):
        facets.append({"id": int(fid), "n": len(g), "share": r1(len(g) / games * 100),
                       **wr_fields(int(g["won"].sum()), len(g))})
    block = {"games": games, "share": r1(games / total_games * 100), "wins": wins, **wr_fields(wins, games),
             "facets": facets, "starting_items": start_block(pg),
             "skill_builds": skill_block(pg, name, d.hero_abilities, hero_id)}

    def rows(sub: pd.DataFrame, min_n: int, limit: int | None = None) -> list[dict]:
        out = []
        for key, g in first_buys(sub).groupby("key"):
            if len(g) < min_n:
                continue
            s = buy_stats(g)
            players = g["pid"].nunique()
            out.append({"key": key, "share": r1(players / games * 100), **{k: s[k] for k in
                        ("n", "avg_min", "wr", "dw5", "lo", "hi", "tier")}})
        out.sort(key=lambda r: -r["n"])
        return out[:limit] if limit else out

    steps = buys[~buys["part"]]  # boots and early items read as a build: the bigger item only
    block["boots"] = rows(steps[steps["key"].isin(BOOTS)], 1, 4)
    early = steps[(~steps["is_core"]) & (~steps["key"].isin(BOOTS)) & (~steps["pre_horn"])
                 & (steps["t"] < steps["first_core_t"].fillna(np.inf))
                 & (steps["key"].map(lambda k: (d.items[k].get("cost") or 0) < 2000).astype(bool))]
    # a component of a core item that player bought later (Perseverance -> Battle Fury) is not an early item
    parts = buys[buys["is_core"]].groupby("pid")["key"].agg(
        lambda ks: set().union(*(components(d.items, k) for k in ks)))
    early = early.loc[np.array([k not in parts.get(pid, ()) for k, pid in zip(early["key"], early["pid"])],
                               dtype=bool)]
    block["early"] = rows(early, ITEM_ROW_MIN, 10)
    block["core_builds"] = core_builds(buys[buys["core_order"].notna()], games)
    items = []
    once = first_buys(buys)
    counts = once["key"].value_counts()
    # vs lists only in the all-roles block: per role the samples against one enemy are too small (and the
    # hero files are at their size budget). Role blocks keep empty lists.
    vs = vs_lists(once, d.enemies, counts[counts >= VS_ROW_MIN].index) if with_vs else {}
    for key in counts[counts >= ITEM_ROW_MIN].index:
        g = once[once["key"] == key]
        s = buy_stats(g)
        row = {"key": key, "n": s["n"], "matches": s["matches"],
               "buy_rate": r1(g["pid"].nunique() / games * 100), "order_share": order_share(g),
               "avg_min": s["avg_min"], "median_min": s["median_min"], "wr": s["wr"], "w0": s["w0"],
               "dw5": s["dw5"], "lo": s["lo"], "hi": s["hi"], "dw_end": s["dw_end"], "tier": s["tier"],
               "grade": grade(s["n"], s["dw5"], s["lo"], s["hi"]), "by_order": by_order_rows(g)}
        if s["n"] >= TIMING_MIN:
            row["timing"] = timing_buckets(g)
            row["good_window"] = good_window(row["timing"])
        row["vs"] = vs.get(key) or {"best": [], "worst": []}
        row["context"] = context_rows(g)
        items.append(row)
    items.sort(key=lambda r: -r["n"])
    block["items"] = items
    block["situational"] = [r["key"] for r in items if r["tier"] == "solid" and r["buy_rate"] < 20
                            and r["lo"] is not None and r["lo"] > 0][:10]
    block["neutrals"] = neutrals_block(d, pg)
    return block


def neutrals_block(d: Data, pg: pd.DataFrame) -> list[dict]:
    per_tier: dict[int, Counter] = {}
    wins: dict[tuple[int, str], int] = {}
    for neutrals, won in zip(pg["neutrals"], pg["won"]):
        for key in set(neutrals):
            tr = d.neutral_tier.get(key)
            if tr is None:
                continue
            per_tier.setdefault(tr, Counter())[key] += 1
            wins[(tr, key)] = wins.get((tr, key), 0) + int(won)
    out = []
    for tr in sorted(per_tier):
        total = sum(per_tier[tr].values())
        picks = [{"key": k, "n": n, "share": r1(n / total * 100), "wr": r1(wins[(tr, k)] / n * 100)}
                 for k, n in sorted(per_tier[tr].items(), key=lambda kv: (-kv[1], kv[0]))[:5]]  # ties: by key
        out.append({"tier": tr, "picks": picks, "enchantments": []})
    return out


MATCHUP_BATCH = 20_000  # matches joined at once (the self-join is 100 rows a match)


def matchup_lists(pg_all: pd.DataFrame) -> dict[int, dict]:
    """Per hero: enemy and ally heroes with games, win rate and Wilson range (games >= MATCHUP_MIN, top 25)."""
    a = pg_all[["mid", "hero", "radiant", "won", "slot"]]
    mids = a["mid"].unique()
    counts: dict[str, list[pd.DataFrame]] = {"enemies": [], "allies": []}
    for start in range(0, len(mids), MATCHUP_BATCH):  # games and wins add up, so batches don't change them
        part = a[a["mid"].isin(mids[start:start + MATCHUP_BATCH])]
        both = part.merge(part, on="mid", suffixes=("", "_o"))
        both = both[both["slot"] != both["slot_o"]]
        for kind, mask in (("enemies", both["radiant"] != both["radiant_o"]),
                           ("allies", both["radiant"] == both["radiant_o"])):
            counts[kind].append(both[mask].groupby(["hero", "hero_o"])["won"].agg(["size", "sum"]))
    out: dict[int, dict] = {}
    for kind, parts in counts.items():
        grp = pd.concat(parts).groupby(level=["hero", "hero_o"]).sum().rename(columns={"sum": "wins"}).reset_index()
        grp = grp[grp["size"] >= MATCHUP_MIN]
        for hero, g in grp.groupby("hero"):
            g = g.sort_values(["size", "hero_o"], ascending=[False, True]).head(25)
            out.setdefault(int(hero), {"enemies": [], "allies": []})[kind] = [
                {"hero": str(int(r.hero_o)), "games": int(r.size), **wr_fields(int(r.wins), int(r.size))}
                for r in g.itertuples()]
    return out


# --- files -------------------------------------------------------------------------------------

def hero_file(d: Data, hero_id: int, matchups: dict, position_min_games: int = POSITION_MIN_GAMES) -> dict:
    """positions: "all" plus a block per role with position_min_games+ games. A role block under
    POSITION_SOLID_GAMES carries "sample": "thin" (the site's "Few games in this role" banner), else "solid"."""
    pg = d.pg.take(d.pg_by_hero[hero_id])
    buys = d.buys[d.buys["pid"].isin(pg["pid"])]
    total = len(pg)
    all_block = hero_block(d, hero_id, pg, buys, total, with_vs=True)
    positions = {"all": all_block}
    counts = pg["pos"].value_counts()
    for pos, n in counts.items():
        if pd.notna(pos) and n >= position_min_games:
            sub = pg[pg["pos"] == pos]
            block = hero_block(d, hero_id, sub, buys[buys["pid"].isin(sub["pid"])], total)
            block["sample"] = "thin" if n < POSITION_SOLID_GAMES else "solid"
            positions[str(int(pos))] = block
    return {"hero": str(hero_id), "bracket": "all", "positions": positions,
            "matchups": matchups.get(hero_id, {"enemies": [], "allies": []})}


def shrink(hero: dict) -> dict:
    """Over budget: drop by_level beyond 18 first, then item timing, then by_level altogether."""
    def raw() -> int:
        return len(json.dumps(clean(hero), separators=(",", ":"), allow_nan=False).encode("utf-8"))

    limit = HERO_KB_BUDGET * 1024
    if raw() <= limit:
        return hero
    for b in hero["positions"].values():
        b["skill_builds"]["by_level"] = [r for r in b["skill_builds"]["by_level"] if r["level"] <= 18]
    if raw() <= limit:
        return hero
    # low-sample vs entries next ("thin": under SOLID buys against that enemy); the solid ones stay
    for b in hero["positions"].values():
        for it in b["items"]:
            vs = it.get("vs")
            if vs:
                it["vs"] = {side: [v for v in vs.get(side, []) if v.get("tier") == "solid"] for side in ("best", "worst")}
    if raw() <= limit:
        return hero
    for b in hero["positions"].values():
        for it in b["items"]:
            it.pop("timing", None)
            it.pop("good_window", None)
    if raw() <= limit:
        return hero
    for b in hero["positions"].values():
        b["skill_builds"]["by_level"] = []
    if raw() <= limit:
        return hero
    # Still over (a very popular hero with lots of data): raise the item-row floor in the single-position
    # blocks, a step at a time. Those rows have the fewest buys and the widest ranges; "all" stays whole.
    def raise_floor(floor: int, blocks, keep: int = KEEP_ROWS) -> None:
        for b in blocks:
            # A role with few games can sit under the floor: keep its most bought rows, or its page has no item table.
            top = sorted((it["n"] for it in b["items"]), reverse=True)[:keep]
            b["items"] = [it for it in b["items"] if it["n"] >= min(floor, top[-1] if top else 0)]
            kept = {it["key"] for it in b["items"]}
            b["situational"] = [k for k in b.get("situational", []) if k in kept]

    singles = [b for pos, b in hero["positions"].items() if pos != "all"]
    every = [hero["positions"]["all"]] if "all" in hero["positions"] else []
    for floor in (45, 60, 90, 120, 180, 240, 360):
        raise_floor(floor, singles)
        if raw() <= limit:
            return hero
    # Still over (at 111k games the most played heroes have 360+ buys on every position row): drop the
    # "all" block's thin rows (under SOLID buys) next, as they are weaker than any row left, then keep
    # raising both floors.
    for floor in (45, 60, 90, SOLID):
        raise_floor(floor, every)
        if raw() <= limit:
            return hero
    for floor in (480, 720, 960, 1440):
        raise_floor(floor, singles)
        raise_floor(min(floor // 2, 480), every)
        if raw() <= limit:
            return hero
    # Still over, and an over-budget file fails the contract check: cap the length of every list, longest first,
    # and go under KEEP_ROWS only when that alone can't fit.
    for keep in (40, 30, 20, 12, KEEP_ROWS, 3, 1):
        raise_floor(math.inf, singles, keep)
        raise_floor(math.inf, every, 2 * keep)
        if raw() <= limit:
            return hero
    return hero


def item_rows(d: Data) -> dict[str, dict]:
    out = {}
    counts = d.buys[["pid", "key"]].drop_duplicates()["key"].value_counts()
    for key in counts[counts >= FILE_MIN_BUYS].index:
        out[key] = buy_stats(first_buys(d.buys[d.buys["key"] == key]))  # not the rows: all items together are all the buys
    return out


def hero_lists(sub: pd.DataFrame) -> dict:
    rows = []
    for hid, g in sub.groupby("hero"):
        if len(g) < HERO_ITEM_MIN:
            continue
        dw, lo, hi = dw_ci(g["dw5"] * 100, g["mid"])
        rows.append({"hero": str(int(hid)), "n": len(g), "dw5": dw, "lo": lo, "hi": hi})
    rows.sort(key=lambda r: (-r["dw5"], r["hero"]))
    best = [r for r in rows if r["dw5"] > 0][:5]
    taken = {r["hero"] for r in best}
    worst = [r for r in reversed(rows) if r["dw5"] < 0 and r["hero"] not in taken][:5]
    return {"best": best, "worst": worst}


def late_fields(s: dict) -> dict:
    """Contract v1.3 (additive, item files + index only: hero files are at their size budget): the to-game-end number against a typical core buy, with its range,
    and `pays_off_late` when that range is clearly above 0 while the 5-minute number isn't."""
    late = (s["n"] >= SOLID and s["end_lo"] is not None and s["end_lo"] > 0
            and (s["lo"] is None or s["lo"] <= 0 or (s["dw_end_adj"] or 0) >= (s["dw5"] or 0) + 1))
    return {"dw_end_adj": s["dw_end_adj"], "end_lo": s["end_lo"], "end_hi": s["end_hi"], "pays_off_late": bool(late)}


def item_file(key: str, sub: pd.DataFrame, s: dict) -> dict:
    timing = timing_buckets(sub)
    return {"key": key, "bracket": "all", "buys": s["n"], "matches": s["matches"], "wr": s["wr"], "w0": s["w0"],
            "dw5": s["dw5"], "lo": s["lo"], "hi": s["hi"], "dw_end": s["dw_end"], **late_fields(s),
            "avg_min": s["avg_min"], "median_min": s["median_min"], "timing": timing, "good_window": good_window(timing),
            "context": context_rows(sub), "by_order": by_order_rows(sub), "heroes": None}


def build_constants(d: Data, abil_keys: set[str]) -> dict:
    heroes = {}
    for hid, h in d.heroes.items():
        slug = h["name"].replace("npc_dota_hero_", "")
        heroes[str(hid)] = {"slug": slug, "name": h.get("localized_name") or slug,
                            "attr": h.get("primary_attr"), "roles": h.get("roles") or [],
                            "img": CDN + (h.get("img") or "").split("?")[0]}
    items = {}
    fresh = set(new_items(d))
    for key, it in d.items.items():
        if it.get("id") is None:
            continue
        cost = int(it.get("cost") or 0)
        neutral = key in d.neutral_keys
        items[key] = {"id": int(it["id"]), "name": it.get("dname") or key, "cost": cost,
                      "img": CDN + (it.get("img") or "").split("?")[0],
                      "is_core": bool(key not in BOOTS and trackable(key, d.items, d.core_cfg, d.neutral_keys)
                                      and is_core(key, cost, d.core_cfg)),
                      "is_neutral": neutral, "neutral_tier": d.neutral_tier.get(key) if neutral else None,
                      "is_new": key in fresh,
                      # direct parts, recipes left out; a part needed twice is listed twice
                      "components": [p for p in (it.get("components") or [])
                                     if isinstance(p, str) and not p.startswith("recipe_")]}
    owner = {}
    for name, ha in d.hero_abilities.items():
        hid = next((str(h["id"]) for h in d.heroes.values() if h["name"] == name), None)
        for k in ha.get("abilities", []):
            owner.setdefault(k, hid)
        for t in ha.get("talents", []):
            owner.setdefault(t["name"], hid)
    abilities = {}
    for key in sorted(abil_keys | {ATTRIBUTES}):
        a = d.abilities.get(key) or {}
        abilities[key] = {"name": "Attributes" if key == ATTRIBUTES else a.get("dname") or key, "img": CDN + (a.get("img") or "").split("?")[0],
                          "is_talent": ability_kind(key) == "talent", "hero_id": owner.get(key)}
    return {"heroes": heroes, "items": items, "abilities": abilities}


def ability_keys(d: Data, heroes_out: list[dict]) -> set[str]:
    keys: set[str] = set()
    for h in heroes_out:
        for b in h["positions"].values():
            sb = b["skill_builds"]
            for o in sb["orders"]:
                keys.update(o["levels"])
            for lv in sb["by_level"]:
                keys.update(p["ability"] for p in lv["picks"])
            for t in sb["talents"]:
                keys.update(o["ability"] for o in t["options"])
            for m in sb["max_order"]:
                keys.update(m["order"])
    return keys


def iso(ts) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def build_meta(d: Data) -> dict:
    mets = d.metrics
    cf = mets["metrics"]["crossfit"]
    by_min = [{"m": int(r["minute"]), "acc": r1(r["accuracy"] * 100), "n": int(r["rows"])}
              for r in mets["metrics_by_minute"]["crossfit"]]
    rw = {m["match_id"]: int(bool(m["radiant_win"])) for m in d.matches}
    wp = d.wp[["p_radiant"]].assign(rw=d.wp["match_id"].map(rw))  # a map, not a merge: no second table
    calib = []
    if len(wp):
        bins = np.minimum((wp["p_radiant"] * 20).astype(int), 19)
        for b, g in wp.groupby(bins):
            calib.append({"p": r1(g["p_radiant"].mean() * 100), "won": r1(g["rw"].mean() * 100), "n": len(g)})
    w = d.window or {}
    starts = [m["start_time"] for m in d.matches if isinstance(m.get("start_time"), (int, float))]
    to_ts = w.get("max_start_time") or (max(starts) if starts else None)
    src = Counter(source_of(m) for m in d.matches)
    rank = 62
    try:
        rank = int(read_json(ROOT / "config" / "phase1.json")["min_avg_rank_tier"])
    except (OSError, KeyError, ValueError):
        pass
    return {"patch": w.get("name", "7.42a"), "window": {"from": w.get("min_start_time_iso") or iso(w.get("min_start_time")),
                                                        "to": iso(to_ts)},
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "rank_floor": f"{MEDALS.get(rank // 10, 'Ancient')} {rank % 10}+", "mode": "Ranked All Pick",
            "count_unit": "games",  # item n = player-games (#314); the site words its counts by this
            "matches": len(d.matches), "buys": int(len(d.buys)),
            "collapse_parts": {"within_s": COLLAPSE_SECONDS, "rule": "no other item bought in between", "collapsed_buys": int(getattr(d, "collapsed", 0))},
            "sources": {k: round(v / len(d.matches), 3) for k, v in sorted(src.items())} if d.matches else {},
            "model": {"cf_accuracy": r1(cf["accuracy"] * 100), "cf_ece": r1(cf["ece_20"] * 100),
                      "auc": round(float(cf["roc_auc"]), 3), "by_minute": by_min, "calibration": calib},
            "metrics": {"dw_end_adj": "to game end: buyer's result minus W, minus the same for a typical core buy "
                                      "in the same 3-minute bucket and win % decile (0 = as good as a typical core "
                                      "item then). end_lo/end_hi = match-clustered 95% range. pays_off_late = range "
                                      "above 0 with 100+ buys while the 5-minute number is unclear or clearly smaller."},
            "removed_items": list(w.get("removed_items", [])), "new_items": new_items(d), "new_items_sample": new_items_sample(d),
            "mock": False}


def build_index(d: Data, heroes_out: list[dict], item_stats: dict[str, dict]) -> dict:
    total_matches = max(len(d.matches), 1)
    hero_rows = []
    pos_games = d.pg.dropna(subset=["pos"]).groupby(["hero", "pos"]).size()
    for h in heroes_out:
        b = h["positions"]["all"]
        hp = pos_games.get(int(h["hero"]))
        position_games = {} if hp is None else {str(int(p)): int(n) for p, n in hp.items() if n > 0}
        top_core = d.top_core.get(int(h["hero"]), [])
        best = [r for r in b["items"] if r["dw5"] is not None]
        best_item = max(best, key=lambda r: r["dw5"]) if best else None
        hero_rows.append({"id": h["hero"], "games": b["games"], "wins": b["wins"], "wr": b["wr"], "lo": b["lo"],
                          "hi": b["hi"], "pick_rate": r1(b["games"] / total_matches * 100),
                          "tier": tier_of(b["games"]), "top_core": top_core,
                          "best_item": {"key": best_item["key"], "dw5": best_item["dw5"]} if best_item else None,
                          "positions": position_games})
    hero_rows.sort(key=lambda r: (-r["games"], int(r["id"])))
    # each player once per game, like the item rows wr is compared with: many buys must not weigh a game more (#314)
    base = float(d.buys.loc[~d.buys["part"]].drop_duplicates("pid")["won"].mean() * 100) if len(d.buys) else 50.0
    rows = []
    fresh = set(new_items(d))
    for key, s in item_stats.items():
        rows.append({"key": key, "buys": s["n"], "n": s["n"], "matches": s["matches"], "wr": s["wr"], "w0": s["w0"],
                     "dw5": s["dw5"], "lo": s["lo"], "hi": s["hi"], "dw_end": s["dw_end"], **late_fields(s),
                     "avg_min": s["avg_min"], "tier": s["tier"], "grade": grade(s["n"], s["dw5"], s["lo"], s["hi"]),
                     "overrated": False, "underrated": False, "is_new": key in fresh})
    rows.sort(key=lambda r: (-r["buys"], r["key"]))
    graded = [r for r in rows if r["tier"] != "too_few" and r["dw5"] is not None]
    over = sorted((r for r in graded if r["wr"] > base + 2 and r["dw5"] <= 0), key=lambda r: -r["wr"])[:10]
    under = sorted((r for r in graded if r["wr"] < base - 2 and r["lo"] is not None and r["lo"] > 0),
                   key=lambda r: -r["dw5"])[:10]
    for r in over:
        r["overrated"] = True
    for r in under:
        r["underrated"] = True
    return {"heroes": hero_rows, "items": rows, "overrated": [r["key"] for r in over],
            "underrated": [r["key"] for r in under]}


@contextlib.contextmanager
def staged(out: Path):
    """A sibling folder to write into, swapped in for `out` only if the block succeeds. It starts
    as a copy of `out` without heroes/ and items/, so files the exporter doesn't own are kept."""
    out = out.resolve()
    new, old = out.with_name(f".{out.name}.new"), out.with_name(f".{out.name}.old")
    if old.exists() and not out.exists():  # a run was killed between the two renames
        old.rename(out)
    shutil.rmtree(new, ignore_errors=True)
    try:
        if out.exists():
            shutil.copytree(out, new, symlinks=True,
                            ignore=lambda d, _: ("heroes", "items") if Path(d) == out else ())
        else:
            new.mkdir(parents=True)
        yield new
        shutil.rmtree(old, ignore_errors=True)
        if out.exists():
            out.rename(old)  # Windows can't rename onto an existing folder
        try:
            new.rename(out)
        except OSError:
            if old.exists():
                old.rename(out)
            raise
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(new, ignore_errors=True)


def write_export(data: Path, out: Path, config: Path | None, position_min_games: int,
                 tables: Path | None) -> dict:
    started = time.time()
    d = Data(data, config or ROOT / "config", tables)
    if not d.matches:
        raise SystemExit("no matches in the patch window with minute_wp rows")
    matchups = matchup_lists(d.pg)
    heroes_out, sizes = [], {}
    for hid in sorted(d.pg_by_hero):
        if str(hid) not in d.heroes:
            continue
        hero = shrink(hero_file(d, hid, matchups, position_min_games))
        core = d.buys[(d.buys["hero"] == hid) & d.buys["core_order"].notna()]
        d.top_core[hid] = [str(k) for k in first_buys(core)["key"].value_counts().head(3).index]
        heroes_out.append(hero)
    istats = item_rows(d)
    fresh, sample = set(new_items(d)), new_items_sample(d)
    for h in heroes_out:
        sizes[f"heroes/{h['hero']}.json"] = write_json(out / "heroes" / f"{h['hero']}.json", h)
    for key, s in istats.items():
        sub = first_buys(d.buys[d.buys["key"] == key])
        f = item_file(key, sub, s)
        f["heroes"] = hero_lists(sub)
        if key in fresh:
            f["sample"] = sample
        f["is_new"] = key in fresh
        sizes[f"items/{key}.json"] = write_json(out / "items" / f"{key}.json", f)
    write_json(out / "constants.json", build_constants(d, ability_keys(d, heroes_out)))
    write_json(out / "meta.json", {**build_meta(d), "positions": {"min_games": position_min_games,
                                                                   "solid_games": POSITION_SOLID_GAMES}})
    write_json(out / "index.json", build_index(d, heroes_out, istats))
    agree, total = d.position_agree
    roles = [p for h in heroes_out for p in h["positions"] if p != "all"]
    thin_roles = sum(h["positions"][p].get("sample") == "thin" for h in heroes_out for p in h["positions"] if p != "all")
    vs_rows = sum(bool(it["vs"]["best"] or it["vs"]["worst"]) for h in heroes_out for it in h["positions"]["all"]["items"])
    return {"matches": len(d.matches), "buys": int(len(d.buys)), "heroes": len(heroes_out), "items": len(istats),
            "role_blocks": (len(roles), thin_roles), "vs_rows": vs_rows,
            "seconds": round(time.time() - started, 1), "position_agree": (agree, total),
            "largest_hero": max(((k, v) for k, v in sizes.items() if k.startswith("heroes/")),
                                key=lambda kv: kv[1], default=("", 0))}


def export(data: Path, out: Path, config: Path | None = None, copy_to: Path | None = None,
           position_min_games: int = POSITION_MIN_GAMES, tables: Path | None = None) -> dict:
    with staged(out) as new:
        result = write_export(data, new, config, position_min_games, tables)
        if copy_to:  # both folders are fully written before either is swapped in
            with staged(copy_to) as mirror:
                shutil.copytree(new, mirror, dirs_exist_ok=True)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, help="output folder, e.g. web/public/stats/742a/all")
    ap.add_argument("--data", default=str(DATA_DIR))
    ap.add_argument("--config", default=str(ROOT / "config"))
    ap.add_argument("--copy-to", default=None, help="also mirror the output folder here")
    ap.add_argument("--tables", default=None,
                    help="read the match tables of rust `flatten` from this folder instead of data/matches")
    ap.add_argument("--position-min-games", type=int, default=POSITION_MIN_GAMES,
                    help=f"games a hero needs in a role (pos 1-5) for its own block (default {POSITION_MIN_GAMES}; "
                         f"blocks under {POSITION_SOLID_GAMES} are marked \"sample\": \"thin\")")
    args = ap.parse_args(argv)
    if args.position_min_games < 1:
        ap.error("--position-min-games must be 1 or more")
    res = export(Path(args.data), Path(args.out), Path(args.config), Path(args.copy_to) if args.copy_to else None,
                 position_min_games=args.position_min_games, tables=Path(args.tables) if args.tables else None)
    a, t = res["position_agree"]
    print(f"{res['matches']} matches, {res['buys']} buys -> {res['heroes']} hero files, {res['items']} item files "
          f"in {res['seconds']}s; largest hero file {res['largest_hero'][0]} {res['largest_hero'][1] / 1024:.1f} KB")
    rb, rt = res["role_blocks"]
    print(f"{rb} role blocks ({rt} thin, under {POSITION_SOLID_GAMES} games; cutoff {args.position_min_games}); "
          f"{res['vs_rows']} all-roles item rows with vs lists")
    print(f"position fallback (lane_role + net-worth rank) agrees with the source position on {a}/{t}"
          + (f" ({a / t * 100:.0f}%)" if t else " (no fully labelled team to compare)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
