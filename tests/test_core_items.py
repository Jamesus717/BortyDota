"""The core item rule and 1st/2nd/3rd re-ranking (src/core_items.py, src/export_build.py)."""

import json
import math

import pandas as pd

import core_items as ci
import export_build as eb

COSTS = {"mask_of_madness": 1775, "ancient_janggo": 1650, "blink": 2250, "bfury": 4100,
         "black_king_bar": 4050, "dragon_lance": 1900}
RULE = {"min_cost": 2000, "include": [], "exclude": []}


def player(match, slot, items, start=600, gap=300):
    """One player's accepted core buys in buy order, old core_order 1, 2, 3..."""
    return pd.DataFrame({"action_id": [f"{match}:{slot}:{i}" for i in range(len(items))],
                         "match_id": match, "player_slot": slot, "item_key": items,
                         "purchase_time": [start + i * gap for i in range(len(items))],
                         "core_order": range(1, len(items) + 1)})


def test_cost_threshold_include_and_exclude():
    assert ci.is_core("blink", 2250, RULE)
    assert not ci.is_core("mask_of_madness", 1775, RULE)
    assert ci.is_core("ancient_janggo", 1650, {**RULE, "include": ["ancient_janggo"]})
    assert not ci.is_core("bfury", 4100, {**RULE, "exclude": ["bfury"]})
    assert not ci.is_core("unknown", None, RULE) and not ci.is_core("x", float("nan"), RULE)
    assert ci.is_core("dragon_lance", 1900, {**RULE, "min_cost": 1900})   # the threshold is inclusive


def test_cheap_first_item_drops_out_and_the_rest_move_up():
    buys = player(1, 0, ["mask_of_madness", "bfury", "black_king_bar"])
    new = ci.rerank(buys, COSTS, RULE)
    assert math.isnan(new[0]) and list(new[1:]) == [1.0, 2.0]


def test_ranks_are_per_player_and_by_purchase_time():
    a = player(1, 0, ["bfury", "black_king_bar"])
    b = player(1, 128, ["blink", "ancient_janggo", "bfury"])
    c = player(2, 0, ["blink"], start=900)
    buys = pd.concat([b, c, a], ignore_index=True).sample(frac=1, random_state=3)   # any row order
    new = ci.rerank(buys, COSTS, RULE)
    got = dict(zip(buys["action_id"], new))
    assert got["1:0:0"] == 1 and got["1:0:1"] == 2
    assert got["1:128:0"] == 1 and math.isnan(got["1:128:1"]) and got["1:128:2"] == 2
    assert got["2:0:0"] == 1


def test_a_higher_threshold_only_drops_items():
    buys = player(1, 0, ["blink", "bfury", "black_king_bar"])
    new = ci.rerank(buys, COSTS, {**RULE, "min_cost": 4000})
    assert math.isnan(new[0]) and list(new[1:]) == [1.0, 2.0]


def test_moved_counts_old_firsts_that_lost_the_slot():
    old = pd.Series([1, 2, 1, 1])
    new = pd.Series([float("nan"), 1, 1, 2])
    assert ci.moved(old, new) == 2 / 3


def test_rule_reads_the_config_and_takes_an_override(tmp_path):
    cfg = tmp_path / "core.json"
    cfg.write_text(json.dumps({"min_cost": 2000, "include": ["blink"]}), encoding="utf-8")
    assert ci.rule(path=cfg) == {"min_cost": 2000, "include": ["blink"], "exclude": []}
    assert ci.rule(2500, path=cfg)["min_cost"] == 2500


def test_shipped_config_defaults_to_2000_gold():
    assert ci.rule()["min_cost"] == 2000


def scored(buys, dw=0.02):
    """Scored-actions columns for some buys: Radiant, all won, flat dW."""
    return buys.assign(team="radiant", radiant_win=1, hero_id=1, p_team_start=0.5, delta_w_5m=dw)


def test_build_keeps_the_old_first_item_view_next_to_the_new_ranks():
    raw = pd.concat([player(m, 0, ["mask_of_madness", "bfury"]) for m in range(20)]
                    + [player(m, 1, ["blink", "black_king_bar"]) for m in range(20)], ignore_index=True)
    ordered = eb.apply_rule(raw, COSTS, RULE)
    frame = eb.prepare(scored(ordered))
    data = eb.build(frame, RULE)
    new_first = {r["key"] for r in data["order"]["1"]["overall"]}
    old_first = {r["key"] for r in data["first_item"]["overall"]}
    assert new_first == {"bfury", "blink"} and old_first == {"mask_of_madness", "blink"}
    assert data["rule"]["min_cost"] == 2000 and data["rule"]["moved"] == 0.5
    assert data["buys"] == 60                                     # 20 Mask buys are no longer core
    assert {r["key"] for r in data["any"]} == {"bfury", "blink", "black_king_bar"}
    assert "1" in data["first_item"]["by_hero"]


def test_build_without_a_rule_is_unchanged():
    frame = eb.prepare(scored(player(1, 0, ["blink", "bfury"])))
    assert set(eb.build(frame)) == {"window", "buys", "orders", "order", "curves"}


def test_report_card_lists_only_heroes_clearly_above_or_below_zero():
    n = eb.CARD_HERO_BUYS
    def hero(hid, dw, count=n):
        rows = pd.concat([player(hid * 1000 + m, 0, ["blink"]) for m in range(count)], ignore_index=True)
        return scored(rows, dw).assign(hero_id=hid)
    frame = eb.prepare(pd.concat([hero(1, 0.03), hero(2, 0.01), hero(3, -0.02), hero(4, 0.05, n - 1)],
                                 ignore_index=True))
    card = eb.cards(frame)["blink"]
    assert [r[0] for r in card["best"]] == [1, 2]                 # hero 4 is one buy short
    assert [r[0] for r in card["worst"]] == [3] and card["worst"][0][1] == -2.0
