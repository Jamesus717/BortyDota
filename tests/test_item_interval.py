"""Pins how a purchase becomes a holding window (the original extract_item_actions)."""

from extract_item_actions import find_inventory_interval

ITEM = 1
UPGRADE = 2
ITEMS = {UPGRADE: {"components": ["blade"]}}


def player(*held_by_time):
    return {"inventory_snapshot": [
        {"game_time": t, "item_id": ids, "backpack_item_id": [], "neutral_item_id": 0}
        for t, ids in held_by_time]}


def interval(meta, purchase=100, duration=1000):
    return find_inventory_interval(meta, item_key="blade", item_id=ITEM, purchase_time=purchase,
                                   duration=duration, items_by_id=ITEMS)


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
