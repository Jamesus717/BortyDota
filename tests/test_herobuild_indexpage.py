"""Heroes index + glance: fixture tests plus a loop over the mock when it exists."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

from herobuild import data, indexpage as ix  # noqa: E402


class FakeStats(data.Stats):
    def __init__(self, mock=False):
        self.meta = {"patch": "7.42a"}
        if mock:
            self.meta["mock"] = True
        self.const = {
            "items": {k: {"name": k.title(), "img": f"/i/{k}.png", "is_core": True} for k in ["bf", "manta", "abyss", "bkb", "mkb", "x"]},
            "abilities": {},
            "heroes": {"1": {"name": "Jug <b>", "slug": "juggernaut", "img": "/h/1.png"},
                       "2": {"name": "Axe", "slug": "axe", "img": ""},
                       "3": {"name": "Pudge", "slug": "pudge", "img": ""}},
        }
        self.index = {
            "heroes": [
                {"id": "1", "games": 1000, "wr": 52.0, "best_item": {"key": "bf", "dw5": 2.0}, "positions": {"1": 700, "2": 300}},
                {"id": "2", "games": 500, "wr": 49.0, "best_item": {"key": "manta", "dw5": 1.0}, "positions": {"2": 450, "3": 50}},
                {"id": "3", "games": 400, "wr": 50.0, "best_item": None, "positions": {"1": 400}},
            ],
            "items": [
                {"key": "bf", "n": 500, "dw5": 3.0, "lo": 1.0, "hi": 5.0, "wr": 55.0, "w0": 50.0, "tier": "solid"},
                {"key": "manta", "n": 500, "dw5": 4.0, "lo": -1.0, "hi": 9.0, "wr": 55.0, "w0": 50.0, "tier": "solid"},  # not clear
                {"key": "abyss", "n": 50, "dw5": 6.0, "lo": 2.0, "hi": 9.0, "wr": 55.0, "w0": 50.0, "tier": "thin"},      # not solid
                {"key": "bkb", "n": 500, "dw5": 2.0, "lo": 0.5, "hi": 3.0, "wr": 54.0, "w0": 50.0, "tier": "solid"},
                {"key": "mkb", "n": 500, "dw5": -1.0, "lo": -2.0, "hi": -0.1, "wr": 56.0, "w0": 40.0, "tier": "solid"},
            ],
            "overrated": ["mkb", "ghost"],
            "underrated": [],
        }


def test_positions_nav_marks_current():
    html = ix.positions_nav("3")
    assert html.count('aria-current="page"') == 1
    assert 'href="/heroes/pos-3/" aria-current="page"' in html
    assert 'href="/heroes/"' in html and "Carry" in html and "Hard support" in html


def test_hero_link_60_rule():
    s = FakeStats()
    assert ix.hero_link(s, "1", "all") == "/heroes/juggernaut/"
    assert ix.hero_link(s, "1", "1") == "/heroes/juggernaut/"          # 70% -> default page
    assert ix.hero_link(s, "1", "2") == "/heroes/juggernaut/pos-2/"    # 30%
    assert ix.hero_link(s, "2", "2") == "/heroes/axe/"                 # 90%
    assert ix.hero_link(s, "2", "3") == "/heroes/axe/pos-3/"


def test_hero_grid_filters_and_sorts():
    s = FakeStats()
    html = ix.hero_grid(s, "1")
    assert "Axe" not in html and html.index("Jug &lt;b&gt;") < html.index("Pudge")
    assert "Jug <b>" not in html
    allh = ix.hero_grid(s, "all")
    assert allh.index("Jug") < allh.index("Axe") < allh.index("Pudge")
    assert "No clear top single buy yet" in allh  # fixtures have no hero file, so nothing clearly helps
    assert "Too few games here" in html and "win rate" not in html  # and no data for any position


def test_glance_solid_positive_and_dw_first():
    s = FakeStats(mock=True)
    html = ix.glance(s)
    left = html.split("Helps most")[1].split("Overrated")[0]
    assert "Bf" in left and "Bkb" in left and "Manta" not in left and "Abyss" not in left and "Mkb" not in left
    assert left.index("Bf") < left.index("Bkb")
    right = html.split("Overrated: win rate flatters it")[1]
    assert right.index("dwchip") < right.index("win rate 56%") and "bought at 40%" in right
    assert 'href="/items/mkb/"' in right
    assert "Mock data while 7.42a games come in." in html and "Patch 7.42a at a glance" in html


def test_assets():
    assert ix.head_assets() == ["hb-base.css", "hb-index.css"]


def test_missing_data_safe():
    s = FakeStats()
    s.index = {}
    assert "No heroes" in ix.hero_grid(s, "all")
    assert "No clear item here yet" in ix.glance(s)


@pytest.mark.skipif(not (data.MOCK / "meta.json").exists(), reason="mock missing")
def test_mock_renders():
    st = data.Stats(data.MOCK)
    for p in ix.POS_ORDER:
        assert ix.positions_nav(p) and ix.hero_grid(st, p)
    assert "hbglance" in ix.glance(st)


def test_glance_does_not_link_items_without_a_page():
    html = ix.glance(FakeStats(mock=True), item_pages={"bf"})
    assert 'href="/items/bf/"' in html and 'href="/items/bkb/"' not in html and "hbnolink" in html


def _row(key, n, dw):
    return {"key": key, "hero": key, "n": n, "dw5": dw, "lo": dw - 1, "hi": dw + 1}


def test_best_picks_need_500_buys():
    rows = [_row("1", 166, 4.2), _row("2", 870, 3.0), _row("3", 9000, 1.5)]
    assert ix.clear_best(FakeStats(), {"items": rows})["key"] == "2"
    assert ix.clear_best(FakeStats(), {"items": rows[:1]}) is None  # the tile then says "No clear top single buy yet"


def test_item_page_heroes_prefer_500_buys():
    from herobuild import itempage

    class S:
        def __init__(self, rows):
            self.rows = rows

        def item_heroes(self, key):
            return self.rows
    rows = [_row("1", 166, 4.2), _row("2", 870, 3.0), _row("3", 9000, 1.5)]
    assert [r["hero"] for r in itempage.clear_heroes(S(rows), {}, "x")] == ["2", "3"]
    assert [r["hero"] for r in itempage.clear_heroes(S(rows[:1]), {}, "x")] == ["1"]  # a small sample beats no answer; its buys are shown
