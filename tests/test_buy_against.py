"""Matchups page "What to buy against": only clear item-vs-enemy numbers show."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

import build_site as bs  # noqa: E402

HERO = {"id": 1, "name": "Axe", "slug": "axe"}


@pytest.fixture
def draft(monkeypatch):
    def use(vs: dict):
        # enemy 2 balances each item, so its usual is zero
        full = {k: {"1": [a, n], "2": [-a, n]} for k, (a, n) in vs.items()}
        monkeypatch.setattr(bs, "DRAFT_VS", {"method": {"k_enemy": 250}, "vs": full,
                                             "items": {k: [k.title(), "", 100] for k in full}})
        bs.buy_against_offsets.cache_clear()
    yield use
    bs.buy_against_offsets.cache_clear()


def test_only_big_clear_pairs_show(draft):
    draft({"good": (20, 2000), "bad": (-20, 2000), "thin": (40, 299), "small": (4, 100000), "noisy": (8, 400)})
    better, worse = bs.buy_against(1)
    assert [r[0] for r in better] == ["good"] and [r[0] for r in worse] == ["bad"]


def test_caps_at_six_and_four(draft):
    draft({**{f"g{i}": (20 + i, 2000) for i in range(8)}, **{f"b{i}": (-20 - i, 2000) for i in range(8)}})
    better, worse = bs.buy_against(1)
    assert len(better) == 6 and len(worse) == 4 and better[0][0] == "g7"
    html = bs.buy_against_body(HERO)
    assert "Did better than usual" in html and 'href="/draft/?vs=axe"' in html


def test_nothing_clear_is_one_line_without_empty_boxes(draft):
    draft({"small": (1, 2000)})
    html = bs.buy_against_body(HERO)
    assert "No item has done clearly" in html and "mcol" not in html


def test_no_vs_no_section(monkeypatch):
    monkeypatch.setattr(bs, "DRAFT_VS", {})
    assert bs.buy_against_body(HERO) == ""
