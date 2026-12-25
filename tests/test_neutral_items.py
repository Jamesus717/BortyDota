"""Neutral item page: the win rate gap inside one hero, position and tier, the unsure rule, and the cut lists."""

import re
from pathlib import Path

import pytest

import build_site as bs


def test_gap_is_weighted_by_both_sides():
    # cell 1: 60% of 100 vs 50% of 100 (weight 50); cell 2: 40% of 300 vs 50% of 100 (weight 75)
    games, gap, lo, hi = bs.neutral_gap([(100, 60, 100, 50), (300, 120, 100, 50)])
    assert games == 400 and gap == pytest.approx((50 * 10 + 75 * -10) / 125)
    var = 50 * .55 * .45 + 75 * .425 * .575
    assert hi - gap == pytest.approx(gap - lo) == pytest.approx(1.96 * var ** 0.5 / 125 * 100)
    assert bs.neutral_gap([]) == (0, None, None, None)


class Stats:
    mock = False
    const = {"heroes": {}, "items": {}}
    meta = {"patch": "7.99", "rank_floor": "Ancient 2+", "matches": 1000, "window": {"to": "2026-02-03T04:05:06Z"}}
    index = {"items": []}

    def __init__(self, heroes):
        self.heroes = heroes

    def hero(self, hero_id):
        return self.heroes.get(str(hero_id))

    def item(self, key):
        return {}

    def item_name(self, key):
        return key.title()

    def is_new(self, key):
        return False

    def item_file(self, key):
        return None


def block(*picks, total):
    return {"neutrals": [{"tier": 1, "picks": [{"key": k, "n": n, "wr": wr, "share": n / total * 100} for k, n, wr in picks]}]}


@pytest.fixture
def stats(tmp_path, monkeypatch):
    h = bs.S["heroes"][0]
    cut = block(("good", 1000, 60.0), ("bad", 1000, 40.0), ("few", 20, 90.0), total=4040)   # half the picks are cut
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr(bs, "HB", Stats({h["id"]: {"positions": {"all": cut, "1": cut}}}))
    return h, tmp_path


def test_groups_cut_share_and_page(stats):
    h, out = stats
    tiers, cover = bs.neutral_rows()
    assert {r["key"]: r["group"] for r in tiers[1]} == {"good": "above", "bad": "below", "few": "unsure"}
    assert cover[1] == pytest.approx(50, abs=.1) and next(r for r in tiers[1] if r["key"] == "good")["share"] == pytest.approx(1000 / 4040 * 100)
    assert bs.build_neutral_items() == ["/items/neutral/"]
    page = (out / "items" / "neutral" / "index.html").read_text(encoding="utf-8")
    for text in ("not win chance added", "patch 7.99", "2026-02-03", "sixth or lower are missing", "hold 50% of all tier 1",
                 f'/heroes/{h["slug"]}/items/#neutrals', "Too few games (20)", "no tier 5", "BreadcrumbList"):
        assert text in page
    assert '<a href="/items/neutral/">Neutral items</a>' in page.split("<footer>")[1]
    assert "+70" not in page and "+40" not in page.split("Not sure yet")[1]   # a 20-game gap is never shown


def test_page_names_the_tier_minutes_the_export_uses(stats):
    source = (Path(__file__).parents[1] / "src" / "export_v2.py").read_text(encoding="utf-8")
    two, three, four = re.search(r"NEUTRAL_TIER_MINUTES = \((\d+), (\d+), (\d+)", source).groups()
    bs.build_neutral_items()
    page = (stats[1] / "items" / "neutral" / "index.html").read_text(encoding="utf-8")
    assert f"tier 1 before {two}:00, tier 2 from {two}:00, tier 3 from {three}:00, tier 4 from {four}:00" in page


def test_regalia_is_never_ranked(stats, monkeypatch):
    h, _ = stats
    cut = block(("divine_regalia", 1000, 60.0), ("divine_regalia_broken", 1000, 40.0), total=2000)
    monkeypatch.setattr(bs, "HB", Stats({h["id"]: {"positions": {"all": cut, "1": cut}}}))
    assert {r["group"] for r in bs.neutral_rows()[0][1]} == {"unsure"}


def test_no_stats_no_page(monkeypatch):
    monkeypatch.setattr(bs, "HB", None)
    assert bs.build_neutral_items() == []
