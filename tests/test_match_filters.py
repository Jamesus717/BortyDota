import pytest

import match_filters as mf


def match(*tiers):
    return {"players": [{"rank_tier": t} for t in tiers]}


def test_average_skips_hidden_and_bad_ranks():
    assert mf.average_rank_tier(match(60, 70, None, 0, True, "80")) == 65


def test_average_is_none_without_ranks():
    assert mf.average_rank_tier(match(None, 0)) is None
    assert mf.average_rank_tier({}) is None


def test_check_rank_keeps_a_match_that_rounds_up_to_the_floor():
    floor = mf.min_avg_rank_tier()
    mf.check_rank(match(floor - 0.4))
    with pytest.raises(ValueError, match="below the rank floor"):
        mf.check_rank(match(floor - 1))
    with pytest.raises(ValueError, match="no player ranks"):
        mf.check_rank(match(None))


@pytest.mark.parametrize("key,item,expected", [
    ("bfury", {"created": True, "cost": 4100, "qual": "artifact"}, True),
    ("blink", {"created": False, "cost": 2250}, True),           # include list: bought outright
    ("mekansm", {"created": True, "cost": 1775}, True),          # include list: under the cost line
    ("bracer", {"created": True, "cost": 505}, False),           # too cheap
    ("reaver", {"created": False, "cost": 2800}, False),         # a component, not assembled
    ("recipe_bfury", {"created": True, "cost": 2000}, False),
    ("cheese", {"created": True, "cost": 2000, "qual": "consumable"}, False),
    ("no_cost", {"created": True}, False),
])
def test_core_item_rule(key, item, expected):
    assert mf.is_core_item(key, item) is expected
