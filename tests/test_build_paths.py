"""Hero pages: "Common core builds" uses aggregate slot tables only, with the min-games rule."""

import pytest

import build_site as bs


def hero_with_builds():
    return next(h for h in bs.S["heroes"] if bs.common_slot_rows(h["id"], "1"))


def test_rows_respect_min_games_and_are_sorted_by_games():
    h = hero_with_builds()
    rows = bs.common_slot_rows(h["id"], "1")
    assert 0 < len(rows) <= bs.BUILD_SLOT_ROWS
    assert all(r["n"] >= bs.MIN and r["wlo"] <= r["wr"] <= r["whi"] for r in rows)
    assert [r["n"] for r in rows] == sorted((r["n"] for r in rows), reverse=True)


def test_unknown_hero_is_not_sure_yet():
    assert bs.common_slot_rows("999999", "1") == []
    html = bs.common_builds({"id": "999999", "name": "Nobody"})
    assert html.count("Not sure yet") == 3 and "<table" not in html


def test_block_shows_games_wilson_and_explains_slots():
    html = bs.common_builds(hero_with_builds())
    assert "Common core builds" in html and "<caption>1st core item" in html
    assert "95% range" in html and "not the order bought" in html


@pytest.mark.parametrize("o", ["1", "2", "3"])
def test_no_build_data_gives_no_block(monkeypatch, o):
    monkeypatch.setattr(bs, "BUILD", None)
    assert bs.common_builds({"id": "1", "name": "X"}) == ""
