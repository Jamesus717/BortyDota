"""The 7.42a contract exporter (src/export_v2.py) on a tiny made-up dataset written to tmp_path."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import contract_check
import export_v2 as ev

START = 1_800_000_000
SLOTS = [0, 1, 2, 3, 4, 128, 129, 130, 131, 132]


def p_rad(minute: int) -> float:
    """Made-up Radiant win prob: 0.40 at the horn, +1 point per minute, snapshots 0..20."""
    return round(0.40 + 0.01 * minute, 4)


def make_player(slot: int, hero: int, pos: int, log: list[dict] | None = None) -> dict:
    return {"player_slot": slot, "hero_id": hero, "position": pos, "lane_role": min(pos, 3), "hero_variant": 0,
            "net_worth": 20000 - 2000 * pos, "rank_tier": 70, "purchase_log": log or [],
            "ability_upgrades_arr": [100, 101, 100, 102, 100, 103, 100, 101, 101, 101, 500, 102] if hero == 1 else [],
            "neutral_item_history": [{"time": 500, "item_neutral": "ocean_heart"}] if hero == 1 else []}


def make_match(mid: int, radiant_win: bool, logs: dict[int, list[dict]] | None = None) -> dict:
    logs = logs or {}
    players = []
    for i, slot in enumerate(SLOTS):
        players.append(make_player(slot, i + 1, i % 5 + 1, logs.get(slot)))
    return {"match_id": mid, "start_time": START + mid, "duration": 1260, "radiant_win": radiant_win,
            "source": "stratz", "radiant_gold_adv": [0, 500, 1000, 2000, 4000] + [4500] * 17, "players": players}


def write_dataset(root: Path, matches: list[dict], scored: list[dict] | None = None) -> tuple[Path, Path]:
    data, config = root / "data", root / "config"
    for sub in ("matches", "wpa", "model", "constants"):
        (data / sub).mkdir(parents=True)
    config.mkdir()
    for m in matches:
        (data / "matches" / f"{m['match_id']}.json").write_text(json.dumps(m), encoding="utf-8")
    wp = [{"match_id": m["match_id"], "snapshot_time": 60 * k, "p_radiant": p_rad(k)}
          for m in matches for k in range(21)]
    pd.DataFrame(wp).to_csv(data / "wpa" / "minute_wp.csv", index=False)
    cols = ["match_id", "player_slot", "purchase_log_index", "p_team_start", "delta_w_5m", "delta_w"]
    pd.DataFrame(scored or [], columns=cols).to_csv(data / "wpa" / "scored_actions.csv", index=False)
    (data / "model" / "crossfit_metrics.json").write_text(json.dumps({
        "metrics": {"crossfit": {"accuracy": 0.63, "ece_20": 0.06, "roc_auc": 0.68}},
        "metrics_by_minute": {"crossfit": [{"minute": 0, "rows": 4, "accuracy": 0.5}]}}), encoding="utf-8")
    c = data / "constants"
    items = {
        "magic_wand": {"id": 36, "dname": "Magic Wand", "cost": 460, "qual": "common", "created": True, "img": "/m.png?t=1"},
        "black_king_bar": {"id": 116, "dname": "Black King Bar", "cost": 4050, "qual": "common", "created": True,
                           "img": "/b.png"},
        "tango": {"id": 44, "dname": "Tango", "cost": 90, "qual": "consumable", "created": False, "img": "/t.png"},
        "ocean_heart": {"id": 1859, "dname": "Ocean Heart", "cost": 0, "qual": None, "created": False, "img": "/o.png"},
    }
    heroes = {str(i): {"id": i, "name": f"npc_dota_hero_h{i}", "localized_name": f"Hero {i}", "primary_attr": "agi",
                       "roles": ["Carry"], "img": f"/h{i}.png"} for i in range(1, 11)}
    (c / "items.json").write_text(json.dumps(items), encoding="utf-8")
    (c / "heroes.json").write_text(json.dumps(heroes), encoding="utf-8")
    (c / "ability_ids.json").write_text(json.dumps({"100": "h1_q", "101": "h1_w", "102": "h1_e", "103": "h1_r",
                                                    "500": "special_bonus_h1_a"}), encoding="utf-8")
    (c / "abilities.json").write_text(json.dumps({k: {"dname": k.upper(), "img": f"/{k}.png"} for k in
                                                  ("h1_q", "h1_w", "h1_e", "h1_r", "special_bonus_h1_a")}),
                                      encoding="utf-8")
    (c / "hero_abilities.json").write_text(json.dumps({"npc_dota_hero_h1": {
        "abilities": ["h1_q", "h1_w", "h1_e", "h1_r"],
        "talents": [{"name": "special_bonus_h1_a", "level": 1}, {"name": "special_bonus_h1_b", "level": 1}]}}),
        encoding="utf-8")
    (config / "core_items.json").write_text(json.dumps({"min_cost": 2000, "include": [], "exclude": []}),
                                            encoding="utf-8")
    (config / "patch_window.json").write_text(json.dumps({"name": "7.42a", "min_start_time": START,
                                                          "min_start_time_iso": "2027-01-15T08:00:00Z",
                                                          "removed_items": ["javelin"]}), encoding="utf-8")
    return data, config


def small_matches() -> list[dict]:
    wand_pre = [{"time": -30, "key": "magic_wand"}]
    return [
        make_match(1, True, {0: [{"time": -50, "key": "tango"}, {"time": 130, "key": "magic_wand"},
                                 {"time": 1000, "key": "black_king_bar"}],
                             1: wand_pre,
                             128: [{"time": 1190, "key": "magic_wand"}]}),
        make_match(2, False, {0: [{"time": 600, "key": "magic_wand"}]}),
        make_match(3, True, {129: [{"time": 400, "key": "magic_wand"}]}),
    ]


@pytest.fixture
def small(tmp_path):
    scored = [{"match_id": 1, "player_slot": 0, "purchase_log_index": 2, "p_team_start": 0.5, "delta_w_5m": 0.07,
               "delta_w": 0.2}]
    return write_dataset(tmp_path, small_matches(), scored)


def test_buy_w_and_dw_come_from_the_minute_model(small):
    d = ev.Data(*small)
    b = d.buys
    row = b[(b["mid"] == 1) & (b["slot"] == 0) & (b["key"] == "magic_wand")].iloc[0]
    # bought at 130 s -> snapshot at minute 2 (0.42); five minutes on is minute 7 (0.47); the last snapshot is minute 20 (0.60)
    assert row["W"] == pytest.approx(0.42)
    assert row["dw5"] == pytest.approx(0.05)
    assert row["dw_end"] == pytest.approx(0.18)
    # a Dire buyer uses 1 - p_radiant, and +5 minutes clips to the last snapshot
    dire = b[(b["mid"] == 1) & (b["slot"] == 128)].iloc[0]
    assert dire["W"] == pytest.approx(1 - p_rad(19))
    assert dire["dw5"] == pytest.approx((1 - p_rad(20)) - (1 - p_rad(19)))


def test_pre_horn_buys_count_as_minute_zero(small):
    d = ev.Data(*small)
    row = d.buys[(d.buys["mid"] == 1) & (d.buys["slot"] == 1)].iloc[0]
    assert bool(row["pre_horn"]) and row["minute"] == 0
    assert row["W"] == pytest.approx(p_rad(0))
    assert row["dw5"] == pytest.approx(p_rad(5) - p_rad(0))


def test_core_buys_take_the_scored_numbers_and_get_a_core_order(small):
    d = ev.Data(*small)
    bkb = d.buys[d.buys["key"] == "black_king_bar"].iloc[0]
    assert bkb["core_order"] == 1 and bool(bkb["is_core"])
    assert (bkb["W"], bkb["dw5"], bkb["dw_end"]) == (0.5, 0.07, 0.2)
    assert d.buys[d.buys["key"] == "magic_wand"]["core_order"].isna().all()
    assert "tango" not in set(d.buys["key"])          # consumables are not reported as items


def test_tier_boundaries():
    assert [ev.tier_of(n) for n in (0, 29, 30, 99, 100, 5000)] == ["too_few", "too_few", "thin", "thin", "solid",
                                                                    "solid"]
    assert ev.grade(99, 3.0, 2.0, 4.0) == "?" and ev.grade(100, 3.0, 2.0, 4.0) == "A"
    assert ev.grade(100, 0.5, 0.1, 0.9) == "B" and ev.grade(100, -3.0, -4.0, -2.0) == "F"


@pytest.mark.parametrize("wins,n", [(0, 1), (1, 1), (5, 10), (30, 100), (0, 40), (40, 40), (123, 400)])
def test_wilson_range_contains_the_rate(wins, n):
    lo, hi = ev.wilson(wins, n)
    assert 0 <= lo <= wins / n * 100 <= hi <= 100


def test_output_has_no_nan_and_passes_the_contract_checker(small, tmp_path):
    out = tmp_path / "out"
    res = ev.export(small[0], out, small[1])
    assert res["matches"] == 3 and (out / "heroes" / "1.json").exists()

    def refuse(const):
        raise AssertionError(f"{const} in output")

    for path in out.rglob("*.json"):
        json.loads(path.read_text(encoding="utf-8"), parse_constant=refuse)
    assert contract_check.check(out) == []
    hero = json.loads((out / "heroes" / "1.json").read_text(encoding="utf-8"))
    block = hero["positions"]["all"]
    assert block["facets"] == [] and set(hero["positions"]) == {"all"}      # hero_variant is 0, under 100 games
    assert all(t["options"][0]["dw5"] is None for t in block["skill_builds"]["talents"])
    assert block["neutrals"][0]["picks"][0]["key"] == "ocean_heart" and block["neutrals"][0]["enchantments"] == []
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert meta["mock"] is False and meta["matches"] == 3 and meta["removed_items"] == ["javelin"]
    wand = json.loads((out / "items" / "magic_wand.json").read_text(encoding="utf-8"))
    assert wand["buys"] == 5 and wand["key"] == "magic_wand"
    for row in block["items"]:                                              # n >= 30 floor
        assert row["n"] >= 30


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def test_every_win_rate_sits_inside_its_wilson_range(small, tmp_path):
    out = tmp_path / "out"
    ev.export(small[0], out, small[1])
    checked = 0
    for path in out.rglob("*.json"):
        for node in walk(json.loads(path.read_text(encoding="utf-8"))):
            for lo, hi in (("lo", "hi"), ("wr_lo", "wr_hi")):
                if lo == "lo" and "dw5" in node:        # there lo/hi is the dW range, not the win-rate range
                    continue
                if node.get("wr") is not None and node.get(lo) is not None and node.get(hi) is not None:
                    assert node[lo] <= node["wr"] <= node[hi], (path.name, node)
                    checked += 1
    assert checked > 10


def many_matches(n: int) -> list[dict]:
    wand = {0: [{"time": 300, "key": "magic_wand"}, {"time": 900, "key": "black_king_bar"}]}
    return [make_match(1000 + i, i % 2 == 0, wand) for i in range(n)]


@pytest.mark.parametrize("games,cutoff,expect,sample", [
    (99, None, False, None), (100, None, True, "thin"), (299, None, True, "thin"), (300, None, True, "solid"),
    (299, 300, False, None), (300, 300, True, "solid"), (60, 50, True, "thin")])
def test_position_block_cutoff_and_sample_marker(tmp_path, games, cutoff, expect, sample):
    data, config = write_dataset(tmp_path, many_matches(games))
    out = tmp_path / "out"
    kw = {} if cutoff is None else {"position_min_games": cutoff}
    ev.export(data, out, config, **kw)
    hero = json.loads((out / "heroes" / "1.json").read_text(encoding="utf-8"))
    assert ("1" in hero["positions"]) is expect and "all" in hero["positions"]
    if expect:
        assert hero["positions"]["1"]["sample"] == sample
        assert all(it["vs"] == {"best": [], "worst": []} for it in hero["positions"]["1"]["items"])  # vs: "all" only
    assert "sample" not in hero["positions"]["all"]
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    row = next(h for h in index["heroes"] if h["id"] == "1")
    assert row["positions"] == {"1": games}  # index counts every position with games, even below the cutoff
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert meta["positions"] == {"min_games": cutoff or ev.POSITION_MIN_GAMES, "solid_games": 300}
    assert contract_check.check(out) == []


def test_position_min_games_cli_option(tmp_path, capsys):
    data, config = write_dataset(tmp_path, many_matches(150))
    out = tmp_path / "out"
    assert ev.main(["--out", str(out), "--data", str(data), "--config", str(config), "--position-min-games", "200"]) == 0
    hero = json.loads((out / "heroes" / "1.json").read_text(encoding="utf-8"))
    assert set(hero["positions"]) == {"all"}
    assert "cutoff 200" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        ev.main(["--out", str(out), "--data", str(data), "--config", str(config), "--position-min-games", "0"])


def test_default_role_cutoff_is_below_the_site_thin_line():
    from herobuild import data as hb
    assert ev.POSITION_SOLID_GAMES == hb.THIN_ROLE      # "sample": "thin" and the site's banner use one line
    assert 0 < ev.POSITION_MIN_GAMES < ev.POSITION_SOLID_GAMES


# --- per-hero vs lists -------------------------------------------------------------------------

def vs_frames(rows: list[tuple[str, int, list[int], float]]):
    """rows: (item key, how many buys, enemy heroes in those games, dw5 of each buy). One buy per match, buyer Radiant."""
    buys, enemies, mid = [], [], 0
    for key, n, foes, dw in rows:
        for _ in range(n):
            mid += 1
            buys.append({"key": key, "mid": mid, "radiant": True, "dw5": dw})
            enemies += [{"mid": mid, "radiant": True, "enemy": f} for f in foes]
    return pd.DataFrame(buys), pd.DataFrame(enemies)


def test_vs_lists_rank_enemies_by_shrunk_adjustment_with_min_sample_and_tier():
    buys, enemies = vs_frames([
        ("bkb", 200, [6, 7], 0.03),    # vs 6 and 7: +3 points
        ("bkb", 200, [8, 7], -0.01),   # vs 8 and 7: -1 point; 7 sits in every game, so it nets out
        ("bkb", 40, [9, 7], 0.04),     # vs 9: few buys, thin
        ("bkb", 20, [10, 7], 0.09),    # vs 10: under VS_MIN_BUYS, left out
    ])
    out = ev.vs_lists(buys, enemies, ["bkb", "wand"])
    assert out["wand"] == {"best": [], "worst": []}            # asked for, no buys
    mean = (200 * 0.03 + 200 * -0.01 + 40 * 0.04 + 20 * 0.09) / 460
    best, worst = out["bkb"]["best"], out["bkb"]["worst"]
    assert [v["hero"] for v in best] == ["6", "9"] and [v["hero"] for v in worst] == ["8"]
    assert best[0] == {"hero": "6", "n": 200, "adj": round(200 * (0.03 - mean) / (200 + ev.VS_K) * 100, 2),
                       "tier": "solid"}
    assert best[1]["tier"] == "thin" and best[1]["n"] == 40
    assert best[1]["adj"] == round(40 * (0.04 - mean) / (40 + ev.VS_K) * 100, 2)  # shrunk harder than raw
    assert all(v["hero"] not in ("7", "10") for v in best + worst)


def test_vs_lists_cap_at_vs_top():
    rows = [("bkb", 100, [20 + i], 0.01 * i) for i in range(8)]
    out = ev.vs_lists(*vs_frames(rows), ["bkb"])["bkb"]
    assert len(out["best"]) == ev.VS_TOP and len(out["worst"]) == ev.VS_TOP
    assert [v["hero"] for v in out["best"]] == ["27", "26", "25"] and [v["hero"] for v in out["worst"]] == ["20", "21", "22"]


def vs_dataset(root: Path, n: int = 240):
    """Hero 1 (Radiant) buys a wand at 5:00 every game. In even games the Dire side has hero 6 and the Radiant win
    chance climbs fast after the buy; in odd games hero 6 swaps sides with hero 2 and it climbs slowly."""
    matches = []
    for i in range(n):
        m = make_match(5000 + i, i % 2 == 0, {0: [{"time": 300, "key": "magic_wand"}]})
        if i % 2:
            by = {p["player_slot"]: p for p in m["players"]}
            by[1]["hero_id"], by[128]["hero_id"] = 6, 2
        matches.append(m)
    data, config = write_dataset(root, matches)
    wp = [{"match_id": m["match_id"], "snapshot_time": 60 * k,
           "p_radiant": round(0.40 + (0.02 if i % 2 == 0 else 0.005) * k, 4)}
          for i, m in enumerate(matches) for k in range(21)]
    pd.DataFrame(wp).to_csv(data / "wpa" / "minute_wp.csv", index=False)
    return data, config


def test_small_export_fills_vs_best_and_worst_per_hero(tmp_path):
    data, config = vs_dataset(tmp_path)
    out = tmp_path / "out"
    res = ev.export(data, out, config)
    assert res["vs_rows"] > 0
    hero = json.loads((out / "heroes" / "1.json").read_text(encoding="utf-8"))
    wand = next(it for it in hero["positions"]["all"]["items"] if it["key"] == "magic_wand")
    assert wand["n"] == 240
    assert [v["hero"] for v in wand["vs"]["best"]] == ["6"]    # games with hero 6 as the enemy: wand does better
    assert [v["hero"] for v in wand["vs"]["worst"]] == ["2"]
    for v in wand["vs"]["best"] + wand["vs"]["worst"]:
        assert v["n"] == 120 and v["tier"] == "solid" and v["adj"] != 0
    assert wand["vs"]["best"][0]["adj"] == -wand["vs"]["worst"][0]["adj"]
    assert all(it["vs"] == {"best": [], "worst": []} for it in hero["positions"]["1"]["items"])
    assert contract_check.check(out) == []


def test_shrink_drops_thin_vs_entries_before_item_timing(monkeypatch):
    vs = {"best": [{"hero": "5", "n": 300, "adj": 1.0, "tier": "solid"}] +
                  [{"hero": str(10 + i), "n": 40, "adj": 0.5, "tier": "thin", "pad": "x" * 300} for i in range(3)],
          "worst": [{"hero": "6", "n": 50, "adj": -0.5, "tier": "thin", "pad": "x" * 300}]}
    hero = {"positions": {"all": {"skill_builds": {"by_level": [], "orders": []}, "situational": [],
                                  "items": [{"key": "a", "n": 500, "timing": [{"from": 0}], "vs": vs}]}}}
    monkeypatch.setattr(ev, "HERO_KB_BUDGET", 0.5)
    it = ev.shrink(hero)["positions"]["all"]["items"][0]
    assert it["vs"] == {"best": [{"hero": "5", "n": 300, "adj": 1.0, "tier": "solid"}], "worst": []}
    assert "timing" in it                                       # timing stays: dropping thin vs was enough


def test_fallback_position_uses_lane_role_then_net_worth():
    team = [{"player_slot": s, "lane_role": r, "net_worth": nw}
            for s, r, nw in [(0, 3, 30000), (1, 1, 25000), (2, 2, 20000), (3, 1, 9000), (4, 1, 5000)]]
    assert ev.fallback_positions(team) == {0: 3, 1: 1, 2: 2, 3: 4, 4: 5}
    clash = [dict(p, lane_role=1) for p in team]            # roles don't make a 1-2-3: use net-worth order
    assert ev.fallback_positions(clash) == {0: 1, 1: 2, 2: 3, 3: 4, 4: 5}


def test_copy_to_mirrors_the_folder(small, tmp_path):
    out, mirror = tmp_path / "out", tmp_path / "mirror"
    ev.export(small[0], out, small[1], copy_to=mirror)
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.json")) == \
        sorted(p.relative_to(mirror).as_posix() for p in mirror.rglob("*.json"))


def test_v12_skill_kinds_attributes_and_talent_levels():
    import pandas as pd
    from export_v2 import ability_kind, norm_ability, skill_block

    assert norm_ability("attribute_bonus") == "special_bonus_attributes"
    assert norm_ability("invoker_attribute_bonus") == "special_bonus_attributes"
    assert ability_kind("special_bonus_attributes") == "attributes"
    assert ability_kind("special_bonus_unique_x") == "talent"
    assert ability_kind("h1_q") == "ability"
    base = ["h1_q", "h1_w", "h1_q", "h1_e", "h1_q", "h1_r", "h1_q", "h1_w", "h1_w"]
    abil = ([base + ["special_bonus_unique_x"]] * 20 + [base + ["h1_w"]] * 15
            + [base + ["special_bonus_attributes"]] * 5)
    block = skill_block(pd.DataFrame({"abil": abil, "won": [True, False] * 20}), "npc_dota_hero_x", {})
    lv10 = next(r for r in block["talent_levels"] if r["level"] == 10)
    assert lv10 == {"level": 10, "n": 40, "talent": 50.0, "ability": 37.5, "attributes": 12.5}
    picks = next(r for r in block["by_level"] if r["level"] == 10)["picks"]
    assert {p["kind"] for p in picks} == {"talent", "ability", "attributes"}
    assert all(p["n"] > 0 for p in picks)
    # no 16-level order reaches n >= 30, so orders fall back to levels 1-10; only the 20-player order is too thin too
    assert block["orders"] == []


def test_parts_built_straight_into_a_bigger_item_collapse_held_parts_stay():
    import pandas as pd
    from export_v2 import collapsed_components

    items = {"sange_and_yasha": {"components": ["sange", "yasha"]}, "sange": {"components": ["ogre_axe"]},
             "yasha": {}, "manta": {"components": ["yasha", "ultimate_orb"]}, "bfury": {}, "ogre_axe": {}}
    rows = [  # pid, key, t, idx
        (1, "yasha", 600, 0), (1, "bfury", 900, 1), (1, "manta", 1300, 2),        # Yasha held 700 s: stays
        (2, "yasha", 700, 0), (2, "sange", 1200, 1), (2, "sange_and_yasha", 1200, 2),  # Sange: 0 s, goes
        (3, "kaya", 500, 0), (3, "sange", 800, 1), (3, "sange_and_yasha", 880, 2),  # 80 s, nothing between: goes
        (4, "ogre_axe", 300, 0), (4, "sange", 330, 1),                             # nested part, 30 s: goes
        (5, "sange", 400, 0), (5, "bfury", 450, 1), (5, "sange_and_yasha", 500, 2),  # other item between: stays
        (6, "sange", 400, 0), (6, "yasha", 450, 1), (6, "sange_and_yasha", 500, 2),  # only parts between: goes
        (7, "sange", 400, 0), (7, "sange_and_yasha", 700, 1),                       # 300 s > 180 s: stays
    ]
    buys = pd.DataFrame(rows, columns=["pid", "key", "t", "idx"])
    gone = collapsed_components(buys, items)
    assert list(zip(buys.loc[gone, "pid"], buys.loc[gone, "key"])) == [
        (2, "sange"), (3, "sange"), (4, "ogre_axe"), (6, "sange"), (6, "yasha")]


@pytest.mark.parametrize("batch", [1, 2, 7, 10_000])
def test_collapse_in_batches_of_player_games_matches_one_batch(batch):
    items = {"sange_and_yasha": {"components": ["sange", "yasha"]}, "manta": {"components": ["yasha"]}}
    rows = []
    for pid in range(12):  # 2 to 4 buys each, so every batch size cuts inside some player-game
        rows += [(pid, "sange", 400, 0), (pid, "yasha", 450, 1), (pid, "sange_and_yasha", 500 + 40 * pid, 2),
                 (pid, "manta", 1500, 3)][:2 + pid % 3]
    buys = pd.DataFrame(rows, columns=["pid", "key", "t", "idx"]).sample(frac=1, random_state=1)  # any row order
    whole = ev.collapsed_components(buys, items, batch=len(buys))
    assert whole.any() and not whole.all()
    pd.testing.assert_series_equal(ev.collapsed_components(buys, items, batch=batch), whole)


def test_two_exports_under_different_hash_seeds_are_identical(tmp_path):
    matches = small_matches()
    keys = [f"neutral_{c}" for c in "hcfadgbe"]  # eight neutrals with tied counts
    for m in matches:
        m["players"][0]["neutral_item_history"] = [{"time": 500, "item_neutral": k} for k in keys]
    data, config = write_dataset(tmp_path, matches)
    outs = []
    for seed in ("1", "2"):
        out = tmp_path / seed
        subprocess.run([sys.executable, ev.__file__, "--out", str(out), "--data", str(data), "--config", str(config)],
                       env={**os.environ, "PYTHONHASHSEED": seed}, check=True, capture_output=True)
        outs.append({str(p.relative_to(out)): {**json.loads(p.read_text(encoding="utf-8")), "generated": None}
                     for p in out.rglob("*.json")})
    assert outs[0] == outs[1]
    picks = outs[0][str(Path("heroes") / "1.json")]["positions"]["all"]["neutrals"][0]["picks"]
    assert [p["key"] for p in picks] == sorted(keys)[:5]


def test_by_level_uses_hero_level_not_skill_point_number():
    """Jugg 7.42a bug: tier-3/4 talents sat on 'levels' 18/19 (skill points), shown as if taken at 15/20."""
    import pandas as pd
    from export_v2 import point_levels, skill_block

    assert point_levels(8)[16:19] == (18, 20, 25) and len(point_levels(8)) == 23
    assert point_levels(74)[16:19] == (17, 18, 19)                     # Invoker skips no level
    tiers = {"npc_dota_hero_x": {"talents": [{"name": "special_bonus_t3", "level": 3},
                                             {"name": "special_bonus_t4", "level": 4}]}}
    arr = ["h1_q"] * 17 + ["special_bonus_t3", "special_bonus_t4"]     # points 18 and 19
    block = skill_block(pd.DataFrame({"abil": [arr] * 30, "won": [True] * 30}), "npc_dota_hero_x", tiers, 8)
    at = {r["level"]: r["picks"][0]["ability"] for r in block["by_level"]}
    assert at[20] == "special_bonus_t3" and at[25] == "special_bonus_t4"
    assert 17 not in at and 19 not in at
    assert [t["level"] for t in block["talents"]] == [20, 25]          # tiers agree with by_level
    assert {r["level"]: r["talent"] for r in block["talent_levels"]}[20] == 100.0


def test_a_part_built_straight_in_counts_in_item_stats_but_not_in_build_order(tmp_path):
    log = [{"time": 1000, "key": "yasha"}, {"time": 1060, "key": "manta"}]
    data, config = write_dataset(tmp_path, [make_match(1, True, {0: log})])
    items = json.loads((data / "constants" / "items.json").read_text(encoding="utf-8"))
    items.update({"yasha": {"cost": 2050, "created": True},
                  "manta": {"cost": 4650, "created": True, "components": ["yasha"]}})
    (data / "constants" / "items.json").write_text(json.dumps(items), encoding="utf-8")
    d = ev.Data(data, config)
    assert d.buys["key"].tolist() == ["yasha", "manta"] and d.collapsed == 1
    assert d.buys["core_order"].fillna(0).tolist() == [0, 1]  # build order: Manta only, as the first item
    assert d.buys["key"].value_counts().to_dict() == {"yasha": 1, "manta": 1}
    block = ev.hero_block(d, 1, d.pg[d.pg["hero"] == 1], d.buys[d.buys["hero"] == 1], 1)
    assert block["core_builds"] == [] and block["early"] == []  # one build step: no 2-item path


def test_collapse_reads_the_recipe_tree_from_item_data_for_any_item():
    """No hand-made list: the real OpenDota/dotaconstants items.json decides what is a part of what."""
    import json

    import pandas as pd
    import pytest
    from export_v2 import collapsed_components

    path = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parents[1] / "data") / "constants" / "items.json"
    if not path.exists():
        pytest.skip("no OpenDota constants in data/constants")
    items = json.loads(path.read_text(encoding="utf-8"))
    cases = [("witch_blade", "devastator"), ("diffusal_blade", "disperser"), ("orchid", "bloodthorn"),
             ("dragon_lance", "hurricane_pike"), ("kaya", "meteor_hammer")]
    rows = []
    for pid, (part, big) in enumerate(cases):
        rows += [(pid, part, 1000, 0), (pid, big, 1060, 1)]                     # built straight in: goes
        rows += [(pid + 100, part, 1000, 0), (pid + 100, "black_king_bar", 1100, 1),
                 (pid + 100, big, 1500, 2)]                                     # held, other buy between: stays
    buys = pd.DataFrame(rows, columns=["pid", "key", "t", "idx"])
    gone = collapsed_components(buys, items)
    assert sorted(buys.loc[gone, "key"]) == sorted(p for p, _ in cases)
    assert (buys.loc[gone, "pid"] < 100).all()


def test_new_items_flagged_and_counted_from_opendota_games(tmp_path):
    """STRATZ drops 7.42 new-item buys, so they come from OpenDota games only and say so."""
    matches = small_matches()
    od = make_match(4, True, {0: [{"time": 900 + 30 * i, "key": "starforge"} for i in range(1)]})
    od.pop("source")  # OpenDota parses carry no source tag
    od["players"][1]["purchase_log"] = [{"time": 800, "key": "starforge"}]
    for i in range(3):
        od["players"][2 + i]["purchase_log"] = [{"time": 700 + i, "key": "starforge"}]
    matches.append(od)
    data, config = write_dataset(tmp_path, matches)
    items = json.loads((data / "constants" / "items.json").read_text(encoding="utf-8"))
    items["starforge"] = {"id": 1946, "dname": "Starforge", "cost": 4000, "qual": "epic", "created": True,
                          "components": ["blades_of_attack", "recipe_starforge", "blades_of_attack"], "img": "/s.png"}
    (data / "constants" / "items.json").write_text(json.dumps(items), encoding="utf-8")
    window = json.loads((config / "patch_window.json").read_text(encoding="utf-8"))
    window["new_items"] = ["starforge", "not_in_items_json"]
    (config / "patch_window.json").write_text(json.dumps(window), encoding="utf-8")
    out = tmp_path / "out"
    ev.export(data, out, config)
    assert contract_check.check(out) == []
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert meta["new_items"] == ["starforge"]
    assert meta["sources"] == {"opendota": 0.25, "stratz": 0.75}
    assert meta["new_items_sample"]["matches"] == 1 and meta["new_items_sample"]["source"] == "opendota"
    const = json.loads((out / "constants.json").read_text(encoding="utf-8"))
    assert const["items"]["starforge"]["is_new"] is True and const["items"]["magic_wand"]["is_new"] is False
    # v1.3: direct parts for the build view, recipes left out, a part needed twice listed twice
    assert const["items"]["starforge"]["components"] == ["blades_of_attack", "blades_of_attack"]
    assert const["items"]["magic_wand"]["components"] == []
    sf = json.loads((out / "items" / "starforge.json").read_text(encoding="utf-8"))
    assert sf["buys"] == 5 and sf["is_new"] is True and sf["sample"]["matches"] == 1
    wand = json.loads((out / "items" / "magic_wand.json").read_text(encoding="utf-8"))
    assert wand["is_new"] is False and "sample" not in wand
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    assert {r["key"]: r["is_new"] for r in index["items"]}["starforge"] is True


def test_end_vs_typical_is_zero_for_a_typical_core_buy_and_tracks_extra_wins():
    import pandas as pd
    b = pd.DataFrame({"minute": [20, 20, 20, 20, 40, 40], "W": [0.55, 0.55, 0.52, 0.58, 0.81, 0.85],
                      "won": [True, False, True, True, True, True],
                      "is_core": [True, True, True, True, True, False]})
    adj = ev.end_vs_typical(b)
    core = b["is_core"]
    assert abs(adj[core].groupby([b["minute"], (b["W"] * 10).astype(int)]).mean()).max() < 1e-9  # 0 per cell
    assert adj.iloc[5] == pytest.approx((1 - 0.85) - (1 - 0.81))   # non-core vs the core buys of its cell
    assert ev.end_vs_typical(b.iloc[:0]).empty


def test_late_fields_flag_items_that_pay_off_only_at_the_end():
    base = {"n": 500, "dw5": 0.4, "lo": -0.3, "hi": 1.1}
    late = ev.late_fields({**base, "dw_end_adj": 2.6, "end_lo": 1.5, "end_hi": 3.7})
    assert late["pays_off_late"] is True and late["dw_end_adj"] == 2.6
    assert ev.late_fields({**base, "dw_end_adj": 0.5, "end_lo": -0.6, "end_hi": 1.6})["pays_off_late"] is False
    assert ev.late_fields({**base, "n": 50, "dw_end_adj": 2.6, "end_lo": 1.5, "end_hi": 3.7})["pays_off_late"] is False
    early = {"n": 500, "dw5": 2.5, "lo": 1.9, "hi": 3.1, "dw_end_adj": 2.7, "end_lo": 1.8, "end_hi": 3.6}
    assert ev.late_fields(early)["pays_off_late"] is False     # already clear at 5 min: nothing hidden


def test_shrink_last_resort_raises_the_position_item_floor_but_keeps_all(monkeypatch):
    def block(ns):
        return {"skill_builds": {"by_level": [], "orders": []}, "situational": [f"i{n}" for n in ns],
                "items": [{"key": f"i{n}", "n": n, "pad": "x" * 400} for n in ns]}

    hero = {"positions": {"all": block([30, 40, 200, 500]), "1": block([30, 40, 50, 200, 500])}}
    monkeypatch.setattr(ev, "KEEP_ROWS", 1)
    monkeypatch.setattr(ev, "HERO_KB_BUDGET", 3)  # 3 KB: only the floor stage can get there
    out = ev.shrink(hero)
    assert [it["n"] for it in out["positions"]["all"]["items"]] == [30, 40, 200, 500]  # "all" untouched
    kept = [it["n"] for it in out["positions"]["1"]["items"]]
    assert kept and min(kept) >= 45 and 500 in kept
    assert set(out["positions"]["1"]["situational"]) == {f"i{n}" for n in kept}


def test_shrink_leaves_six_rows_to_a_role_with_few_games(monkeypatch):
    def block(ns):
        return {"skill_builds": {"by_level": [], "orders": []}, "situational": [f"i{n}" for n in ns],
                "items": [{"key": f"i{n}", "n": n, "pad": "x" * 400} for n in ns]}

    def hero():
        return {"positions": {"all": block([900]), "1": block([300, 200, 100, 80, 70, 60, 50]),
                              "3": block([2000, 1900, 1800, 1700, 1600, 1500, 90])}}

    monkeypatch.setattr(ev, "HERO_KB_BUDGET", 6)
    out = ev.shrink(hero())["positions"]
    assert [it["n"] for it in out["1"]["items"]] == [300, 200, 100, 80, 70, 60]
    assert out["1"]["situational"] == ["i300", "i200", "i100", "i80", "i70", "i60"]
    assert [it["n"] for it in out["3"]["items"]] == [2000, 1900, 1800, 1700, 1600, 1500]   # its thin row still goes

    monkeypatch.setattr(ev, "HERO_KB_BUDGET", 4)   # six rows can't fit: the file limit wins, but no role is emptied
    out = ev.shrink(hero())["positions"]
    assert [it["n"] for it in out["1"]["items"]] == [300, 200, 100]
    assert [it["n"] for it in out["3"]["items"]] == [2000, 1900, 1800]

    monkeypatch.setattr(ev, "HERO_KB_BUDGET", 10)  # a long solid role gives way before a short one is cut
    long = {"positions": {"1": block([300, 200, 100, 80, 70, 60, 50]), "3": block(range(3000, 2970, -1))}}
    out = ev.shrink(long)["positions"]
    assert len(out["1"]["items"]) == 6 and len(out["3"]["items"]) == 12


def test_shrink_drops_thin_all_rows_before_solid_position_rows(monkeypatch):
    def block(ns):
        return {"skill_builds": {"by_level": [], "orders": []}, "situational": [f"i{n}" for n in ns],
                "items": [{"key": f"i{n}", "n": n, "pad": "x" * 400} for n in ns]}

    # every position row clears 360 buys, so only the "all" block's thin rows can go
    hero = {"positions": {"all": block([30, 40, 50, 70, 400, 500]), "1": block([400, 500])}}
    monkeypatch.setattr(ev, "KEEP_ROWS", 1)
    monkeypatch.setattr(ev, "HERO_KB_BUDGET", 2.5)
    out = ev.shrink(hero)
    assert [it["n"] for it in out["positions"]["1"]["items"]] == [400, 500]  # solid position rows kept
    kept = [it["n"] for it in out["positions"]["all"]["items"]]
    assert 30 not in kept and {400, 500} <= set(kept)
    assert set(out["positions"]["all"]["situational"]) == {f"i{n}" for n in kept}


def _tree(*roots: Path) -> dict:
    return {str(p): p.read_bytes() if p.is_file() else None for r in roots for p in r.rglob("*")}


@pytest.mark.parametrize("fail", ["write halfway", "mirror copy", "swap"])
def test_a_failed_export_leaves_the_old_output_untouched(small, tmp_path, monkeypatch, fail):
    top = tmp_path / "stats"
    out, mirror = top / "all", top / "mirror"
    ev.export(small[0], out, small[1], copy_to=mirror)
    (out / "notes.txt").write_text("not the exporter's")
    (out / "heroes" / "999.json").write_text("stale")
    before = _tree(top)

    def boom(*_args, **_kwargs):
        raise OSError("injected")

    with monkeypatch.context() as m:
        if fail == "write halfway":
            real, calls = ev.write_json, []
            m.setattr(ev, "write_json", lambda *a: boom() if len(calls) == 5 else calls.append(1) or real(*a))
        elif fail == "mirror copy":
            real_copy = ev.shutil.copytree
            m.setattr(ev.shutil, "copytree",
                      lambda s, d, **kw: boom() if kw.get("dirs_exist_ok") else real_copy(s, d, **kw))
        else:
            real_rename = Path.rename
            m.setattr(Path, "rename", lambda self, to: boom() if self.name.endswith(".new") else real_rename(self, to))
        with pytest.raises(OSError, match="injected"):
            ev.export(small[0], out, small[1], copy_to=mirror)
    assert _tree(top) == before  # including: no temporary folders left

    ev.export(small[0], out, small[1])
    assert (out / "notes.txt").read_text() == "not the exporter's"
    assert not (out / "heroes" / "999.json").exists()
    assert sorted(p.name for p in top.iterdir()) == ["all", "mirror"]


def test_matchup_lists_in_batches_equal_one_join(monkeypatch):
    """The self-join runs a few matches at a time; a tiny batch must not change games, wins or order."""
    rng = np.random.default_rng(0)
    pg = pd.DataFrame({"mid": np.repeat(np.arange(60), 10), "hero": rng.integers(1, 14, 600),
                       "radiant": np.tile([True] * 5 + [False] * 5, 60), "won": rng.integers(0, 2, 600).astype(bool),
                       "slot": np.tile([0, 1, 2, 3, 4, 128, 129, 130, 131, 132], 60)})
    whole = ev.matchup_lists(pg)
    monkeypatch.setattr(ev, "MATCHUP_BATCH", 7)
    assert whole and ev.matchup_lists(pg) == whole


def test_a_second_talent_of_a_tier_is_not_a_pick():
    a, b = "special_bonus_h1_a", "special_bonus_h1_b"
    tiers = {"npc_dota_hero_x": {"talents": [{"name": a, "level": 2}, {"name": b, "level": 2}]}}
    pg = pd.DataFrame({"abil": [[a, "h1_q", b], [b]], "won": [True, False]})
    (tier,) = ev.skill_block(pg, "npc_dota_hero_x", tiers)["talents"]
    assert {o["ability"]: (o["n"], o["share"], o["wr"]) for o in tier["options"]} == {a: (1, 50.0, 100.0),
                                                                                     b: (1, 50.0, 0.0)}


def test_repeat_buys_of_an_item_count_one_player(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "ITEM_ROW_MIN", 1)
    monkeypatch.setattr(ev, "FILE_MIN_BUYS", 1)
    thrice = [{"time": t, "key": "magic_wand"} for t in (130, 400, 700)]
    data, config = write_dataset(tmp_path, [make_match(1, True, {0: thrice}),
                                            make_match(2, False, {0: [{"time": 600, "key": "magic_wand"}]})])
    d = ev.Data(data, config)
    block = ev.hero_block(d, 1, d.pg[d.pg["hero"] == 1], d.buys[d.buys["hero"] == 1], 2)
    for row in (block["items"][0], block["early"][0], ev.item_rows(d)["magic_wand"]):
        assert (row["n"], row["wr"], row["tier"]) == (2, 50.0, "too_few")
    assert block["items"][0]["avg_min"] == 6.1  # first buys at 130 s and 600 s keep the timing


def test_index_base_win_rate_counts_each_player_once_per_game(monkeypatch):
    buys = pd.DataFrame({"pid": [1, 1, 1, 1, 2], "won": [1, 1, 1, 1, 0], "part": [False] * 5})
    d = SimpleNamespace(matches=[1], buys=buys, top_core={}, pg=pd.DataFrame({"hero": [], "pos": []}))
    monkeypatch.setattr(ev, "new_items", lambda d: [])
    item = {"n": 500, "matches": 500, "wr": 55.0, "w0": 55.0, "dw5": -1.0, "lo": -2.0, "hi": 0.0, "dw_end": 0.0,
            "avg_min": 20.0, "tier": "ok"}
    monkeypatch.setattr(ev, "late_fields", lambda s: {})
    # per player the base is 50%, so 55% is over it; per buy it would be 80%
    assert ev.build_index(d, [], {"x": item})["overrated"] == ["x"]
