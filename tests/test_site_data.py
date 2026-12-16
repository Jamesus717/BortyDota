"""Checks on the stats the site ships: site.json and draft.json as tracked in git."""

import json
from pathlib import Path

import pytest

STATS = Path(__file__).resolve().parent.parent / "web" / "public" / "stats"


@pytest.fixture(scope="module")
def site():
    return json.loads((STATS / "site.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def draft():
    return json.loads((STATS / "draft.json").read_text(encoding="utf-8"))


def all_rows(site):
    yield from site["overall"]
    for rows in site["by_hero"].values():
        yield from rows


def test_every_row_has_a_sane_range(site):
    for r in all_rows(site):
        assert r["n"] > 0 and 0 <= r["wr"] <= 100 and 0 <= r["w0"] <= 100
        if r["lo"] is not None:
            assert r["lo"] <= r["dw"] <= r["hi"], r


def test_rows_point_at_known_items_and_heroes(site):
    assert {r["key"] for r in all_rows(site)} <= set(site["items"])
    assert {h["id"] for h in site["heroes"]} >= set(site["by_hero"])
    assert len({h["slug"] for h in site["heroes"]}) == len(site["heroes"])


def test_overall_buys_add_up_to_the_total(site):
    assert sum(r["n"] for r in site["overall"]) == site["totals"]["buys"]


def test_model_block(site):
    m = site["model"]
    assert 50 < m["accuracy"] < 100 and 0 <= m["ece"] < 10
    assert all(0 <= c["p"] <= 100 and 0 <= c["won"] <= 100 for c in m["calibration"])
    assert sum(c["n"] for c in m["calibration"]) == site["totals"]["buys"]


def test_no_match_or_player_ids_ship(site, draft):
    for blob in (site, draft):
        text = json.dumps(blob)
        assert "match_id" not in text and "account_id" not in text


def test_draft_and_site_agree_on_heroes_and_patch(site, draft):
    assert {h[2] for h in draft["heroes"]} == {h["slug"] for h in site["heroes"]}
    assert draft["scope"]["patch"] == site["scope"]["patch"]


def test_draft_row_shape(draft):
    ids = {str(h[0]) for h in draft["heroes"]}
    assert set(draft["hero"]) <= ids
    for rows in draft["hero"].values():
        for key, row in rows.items():
            assert key in draft["items"] and len(row) == 6 and row[1] >= 15
    for rows in draft["vs"].values():
        assert set(rows) <= ids
        assert all(n >= 20 for _, n in rows.values())


def build_rows(site):
    for part in site["build"]["order"].values():
        yield from part["overall"]
        for rows in part["by_hero"].values():
            yield from rows


def test_build_block_has_three_orders_on_the_5_minute_window(site):
    b = site["build"]
    assert b["window"] == "5m" and b["orders"] == [1, 2, 3] and set(b["order"]) == {"1", "2", "3"}
    first = sum(r["n"] for r in b["order"]["1"]["overall"])
    assert 0 < first <= site["totals"]["buys"]              # 5-min dW is missing when the game ends sooner
    assert set(b["order"]["2"]["by_hero"]) and set(b["order"]["3"]["by_hero"])


def test_build_rows_are_sane_and_known(site):
    for r in build_rows(site):
        assert r["key"] in site["items"] and r["n"] > 0 and 0 <= r["wr"] <= 100 and 0 <= r["w0"] <= 100
        if r["lo"] is not None:
            assert r["lo"] <= r["dw"] <= r["hi"], r
    heroes = {h["id"] for h in site["heroes"]}
    for part in site["build"]["order"].values():
        assert set(part["by_hero"]) <= heroes
        assert all(r["n"] >= 15 for rows in part["by_hero"].values() for r in rows)


def test_timing_curves_run_left_to_right_with_enough_buys(site):
    curves = site["build"]["curves"]
    assert curves["item"] and curves["hero_item"]
    heroes = {h["id"] for h in site["heroes"]}
    for key, points in [*curves["item"].items(), *curves["hero_item"].items()]:
        assert key.split(":")[-1] in site["items"]
        if ":" in key:
            assert key.split(":")[0] in heroes
        assert len(points) >= 3
        assert [p[0] for p in points] == sorted(p[0] for p in points)
        for minute, dw, lo, hi, n in points:
            assert 0 <= minute <= 120 and lo <= dw <= hi and n >= 50
