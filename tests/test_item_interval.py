"""Pins how a purchase becomes a holding window (the original extract_item_actions)."""

import json

from extract_item_actions import find_inventory_interval, load_item_constants, next_same_purchase

ITEM = 1
UPGRADE = 2
ITEMS = {UPGRADE: {"components": ["blade"]}}


def player(*held_by_time):
    return {"inventory_snapshot": [
        {"game_time": t, "item_id": ids, "backpack_item_id": [], "neutral_item_id": 0}
        for t, ids in held_by_time]}


def interval(meta, purchase=100, duration=1000, **extra):
    return find_inventory_interval(meta, item_key="blade", item_id=ITEM, purchase_time=purchase,
                                   duration=duration, items_by_id=ITEMS, **extra)


def test_held_to_the_end_is_censored_at_the_last_snapshot():
    out = interval(player((59, []), (119, [ITEM]), (179, [ITEM])))
    assert out["accepted"] and out["end_reason"] == "terminal_censored"
    assert (out["inventory_first_seen_time"], out["inventory_last_seen_time"]) == (119, 179)


def test_upgrade_is_told_apart_from_an_unknown_exit():
    upgraded = interval(player((59, []), (119, [ITEM]), (179, [UPGRADE])))
    assert upgraded["end_reason"] == "upgraded"
    sold = interval(player((59, []), (119, [ITEM]), (179, [])))
    assert sold["end_reason"] == "inventory_exit_unknown" and "unknown_exit" in sold["action_quality"]


def test_rejections():
    assert interval({})["reason"] == "missing_inventory_snapshots"
    assert interval(player((59, [ITEM]), (119, [ITEM])))["reason"] == "item_already_held_before_purchase"
    assert interval(player((59, []), (119, [])))["reason"] == "item_not_seen_after_purchase"
    assert interval(player((59, []), (1000, [ITEM])))["reason"] == "item_first_seen_at_or_after_match_end"


def test_slow_inventory_is_flagged():
    out = interval(player((59, []), (239, [ITEM])))
    assert out["inventory_lag_seconds"] == 139 and "inventory_lag_gt_60" in out["action_quality"]


def test_built_into_a_bigger_item_before_any_snapshot_still_counts():
    out = interval(player((59, []), (119, []), (179, [UPGRADE]), (239, [UPGRADE])))
    assert out["accepted"] and out["end_reason"] == "upgraded" and "seen_as_upgrade" in out["action_quality"]
    assert (out["inventory_first_seen_time"], out["inventory_last_seen_time"]) == (179, 179)
    # a bigger item held since before the buy is not this one, and one first seen at the end is too late
    assert not interval(player((59, [UPGRADE]), (119, [UPGRADE])))["accepted"]
    assert not interval(player((59, []), (1000, [UPGRADE])))["accepted"]


def test_a_sighting_after_the_next_buy_belongs_to_that_buy():
    held = player((59, []), (119, []), (179, [ITEM]))
    assert interval(held)["accepted"]
    assert interval(held, next_purchase=150)["reason"] == "item_not_seen_after_purchase"
    assert interval(held, purchase=150)["inventory_first_seen_time"] == 179
    assert next_same_purchase([(100, "blade"), (120, "axe"), (150, "blade")], 0) == 150
    assert next_same_purchase([(100, "blade"), (120, "axe"), (150, "blade")], 1) is None


def test_blessing_is_used_up_at_once_and_lasts_to_the_end():
    held = player((59, []), (119, []), (179, []), (1000, []))
    out = find_inventory_interval(held, item_key="ultimate_scepter_2", item_id=9, purchase_time=100, duration=1000,
                                  items_by_id=ITEMS)
    assert (out["inventory_first_seen_time"], out["inventory_last_seen_time"]) == (119, 179)
    assert out["end_reason"] == "terminal_censored" and "consumed_on_purchase" in out["action_quality"]


def test_parts_are_followed_through_every_step(tmp_path):
    path = tmp_path / "items.json"
    path.write_text(json.dumps({"blade": {"id": 1}, "sword": {"id": 2, "components": ["blade", "recipe_sword"]},
                                "greatsword": {"id": 3, "components": ["sword"]}, "axe": {"id": 4, "components": None}}))
    by_key, _ = load_item_constants(path)
    assert by_key["greatsword"]["all_parts"] == {"sword", "blade", "recipe_sword"} and by_key["axe"]["all_parts"] == set()
