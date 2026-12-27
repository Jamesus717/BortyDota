"""Build to Dota 2: /data/builds/<hero id>.json (site/guide_data.py). The guide text itself: tests/profiles/guide.test.ts."""

import json

import pytest

import guide_data as gd
from herobuild import data as hb

ITEMS = {k: {"id": i, "is_core": k in ("bfury", "manta", "skadi", "basher")} for i, k in enumerate(
    ["branches", "tango", "quelling_blade", "magic_wand", "null_talisman", "wraith_band", "phase_boots",
     "power_treads", "bfury", "yasha", "manta", "skadi", "basher", "abyssal_blade"])}
CONST = {"heroes": {"68": {"slug": "ancient_apparition", "name": "Ancient Apparition"},
                    "8": {"slug": "juggernaut", "name": "Juggernaut"}}, "items": ITEMS}


def block(games=1000, paths=None):
    return {
        "games": games,
        "starting_items": {"sets": [
            {"items": ["branches", "tango"], "n": 99, "lane_dw": 9.0},          # under 100 games
            {"items": ["branches", "quelling_blade", "tango"], "n": 400, "lane_dw": 1.4},
            {"items": ["tango", "not_an_item"], "n": 900, "lane_dw": 0.3}]},
        "early": [{"key": "null_talisman", "dw5": -0.9, "tier": "solid"},       # linked to losing: left out
                  {"key": "magic_wand", "dw5": 0.6, "tier": "solid", "n": 900, "avg_min": 3.7},
                  {"key": "wraith_band", "dw5": 2.0, "tier": "thin"}],
        "boots": [{"key": "power_treads", "dw5": 0.4, "tier": "solid", "n": 500},
                  {"key": "phase_boots", "dw5": 0.9, "tier": "solid", "n": 400}],
        "core_builds": paths if paths is not None else [
            {"path": ["bfury", "yasha", "manta"], "n": 3913, "dw5": [0.25, -0.98, 0.42], "avg_min": [14, 18, 22], "tier": "solid"},
            {"path": ["bfury", "manta"], "n": 1305, "dw5": [2.7, 0.9], "avg_min": [14, 21], "tier": "solid"},
            {"path": ["skadi", "manta"], "n": 299, "dw5": [9.0, 9.0], "avg_min": [14, 21], "tier": "solid"}],  # under 300
        "items": [{"key": "skadi", "dw5": 3.0, "tier": "solid", "n": 500, "buy_rate": 10},
                  {"key": "basher", "dw5": 1.0, "tier": "solid", "n": 500, "buy_rate": 10},
                  {"key": "magic_wand", "dw5": 0.6, "tier": "solid", "n": 900, "avg_min": 3.7, "buy_rate": 60}],
        "situational": ["abyssal_blade", "manta", "not_an_item"],
    }


def test_position_guide_holds_the_pages_build():
    g = gd.position_guide(block(), ITEMS)
    assert g["start"] == ["branches", "tango"]                        # the page's: the first (most common) set
    assert g["early"] == ["magic_wand"]                               # solid, ΔW >= 0
    path = hb.page_path(block(), "all")
    assert (g["core"], g["core_from"], g["core_n"]) == (path["path"], "path", path["n"])
    assert g["boots"] == "phase_boots"
    assert g["situational"] == ["abyssal_blade"]                      # core items and unknown keys dropped
    assert g["tips"]["bfury"] == [0.2, 14, 3913, 1]                   # the path's own numbers, an average


def test_a_thin_role_has_no_page_path_and_keeps_the_guide_rule():
    g = gd.position_guide(block(games=200), ITEMS, "5")
    assert (g["core"], g["core_n"]) == (["bfury", "manta"], 1305)     # best mean ΔW, 300+ games


def test_without_a_300_game_path_core_falls_back_to_the_best_items():
    g = gd.position_guide(block(paths=[]), ITEMS)
    assert (g["core"], g["core_from"]) == (["skadi", "basher"], "items")


def test_guide_data_uses_the_internal_hero_name_and_drops_thin_draft_rows():
    draft = {"hero": {"68": {"bfury": [10, 500, 0, 0, 0, 14], "skadi": [5, 29, 0, 0, 0, 20]}},
             "vs": {"bfury": {"1": [3, 900]}, "skadi": {"1": [1, 50]}}}
    d = gd.guide_data("68", {"positions": {"all": block(), "5": block(games=200)}}, CONST, draft,
                      {"patch": "7.42a", "rank_floor": "Ancient 2+"})
    assert d["hero"] == "ancient_apparition"          # not the site slug ancient-apparition
    assert set(d["positions"]) == {"all", "5"}
    assert d["draft"] == {"bfury": [10, 500, 0, 0, 0, 14]}
    assert d["vs"] == {"bfury": {"1": [3, 900]}}
    assert d["heroes"]["8"] == "Juggernaut"
    assert gd.guide_data("8", {"positions": {}}, CONST, draft, {}) is None


def test_button_links_the_role_and_escapes():
    html = gd.button_html("8", "Juggernaut", "1")
    assert 'href="/api/build?hero=8&amp;pos=1"' in html and "download" in html
    assert "BortyDota Juggernaut pos 1" in html and "How to install" in html


REAL = hb.load()


@pytest.mark.skipif(REAL is None or REAL.mock, reason="needs the real 7.42a export")
def test_every_item_in_every_real_guide_is_a_game_item():
    raw = json.loads((REAL.folder / "constants.json").read_text(encoding="utf-8"))
    draft = json.loads((REAL.folder.parents[1] / "draft.json").read_text(encoding="utf-8"))
    made = 0
    for hid in raw["heroes"]:
        hero = REAL.hero(hid)
        d = gd.guide_data(hid, hero, raw, draft, REAL.meta) if hero else None
        if not d:
            continue
        made += 1
        assert "-" not in d["hero"] and d["hero"] == d["hero"].lower()
        for g in d["positions"].values():
            for k in g["start"] + g["early"] + g["core"] + g["situational"] + ([g["boots"]] if g["boots"] else []):
                assert k in raw["items"], (hid, k)
        assert all(k in raw["items"] for k in d["draft"])
    assert made > 100


def test_guide_data_carries_the_rows_the_counter_build_page_reads():
    draft = {"hero": {"68": {"bfury": [10, 30, 0, 0, 0, 14], "skadi": [5, 29, 0, 0, 0, 20]}}, "vs": {}}
    hero = {"positions": {"all": block(), "1": block(games=400)}}
    for b in hero["positions"].values():
        b["items"].append({"key": "bfury", "dw5": 1.2, "n": 200})
    d = gd.guide_data("68", hero, CONST, draft, {})
    assert d["draft"] == {"bfury": [10, 30, 0, 0, 0, 14]}                  # 30+ buys, the whole row
    assert d["roles"] == {"1": {"g": 400, "i": {"bfury": [12, 200]}}}
    assert d["all"] == {"g": 1000, "i": {"bfury": 200}}


def test_tooltip_minute_is_the_one_the_hero_page_shows():
    b = block()
    b["items"].append({"key": "abyssal_blade", "dw5": 3.0, "tier": "solid", "n": 500,
                       "median_min": 20.0, "avg_min": 23.0})                    # the page shows the median
    b["early"][1].update(n=800)                                                  # not the item row's buys: average
    b["items"] = [r for r in b["items"] if r["key"] != "magic_wand"]
    tips = gd.position_guide(b, CONST["items"])["tips"]
    assert tips["abyssal_blade"] == [3.0, 20, 500]
    assert tips["magic_wand"] == [0.6, 4, 800, 1]
    assert tips["bfury"] == [0.2, 14, 3913, 1]                                   # core path: average
