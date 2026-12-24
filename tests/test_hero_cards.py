"""Hero Build tab: "Most bought vs best ΔW" first-core-item card and the best/worst 3 matchups peek."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

import build_site as bs  # noqa: E402
from herobuild import card  # noqa: E402
from test_herobuild_card import FakeStats  # noqa: E402


def row(key, n, dw, lo, hi):
    return {"key": key, "by_order": [{"order": 1, "n": n, "dw5": dw, "lo": lo, "hi": hi}]}


def cmp(items):
    st = FakeStats({})
    return card.first_core_compare(st, {"items": items})


def test_best_clearly_ahead_of_most_bought():
    c = cmp([row("bf", 5000, 1.0, 0.6, 1.4), row("manta", 1500, 3.0, 2.2, 3.8)])
    assert c["most"]["key"] == "bf" and c["best"]["key"] == "manta" and c["clear"]


def test_overlapping_ranges_are_soft():
    c = cmp([row("bf", 5000, 1.0, 0.2, 1.8), row("manta", 1500, 2.0, 0.9, 3.1)])
    assert c and not c["clear"]


def test_same_item_hides():
    assert cmp([row("bf", 5000, 3.0, 2.5, 3.5), row("manta", 1500, 1.0, 0.5, 1.5)]) is None


def test_thin_best_never_wins():
    # a rarely bought item with a huge ΔW is under the share floor and under SOLID
    assert cmp([row("bf", 5000, 1.0, 0.6, 1.4), row("manta", 40, 9.0, 3.0, 15.0)]) is None


def test_thin_most_bought_hides():
    assert cmp([row("bf", 60, 1.0, 0.0, 2.0), row("manta", 50, 3.0, 0, 6)]) is None


def test_missing_fields_do_not_crash_or_nan():
    items = [{"key": "bf"}, {"key": "manta", "by_order": []}, {"key": "bkb", "by_order": [{"order": 1, "n": 500}]}]
    assert cmp(items) is None
    assert card.first_core_compare(FakeStats({}), {}) is None


def test_card_html_words_and_no_nan():
    st = FakeStats({})
    html = card._firstcore(st, {"items": [row("bf", 5000, 1.0, 0.6, 1.4), row("manta", 1500, 2.1, 1.6, 2.6)]})
    assert "Most players buy <b>Bf</b> first" in html and "adds more win chance" in html and "+2.1%" in html
    assert "1,500 buys" in html and "nan" not in html.lower()
    assert card._firstcore(st, {"items": [row("bf", 5000, 1.0, 0.6, 1.4)]}) == ""


def enemy(i):
    return {"id": str(i), "name": f"E{i}", "slug": f"e{i}", "img": f"/h/{i}.png"}


def mrow(i, edge, n=500, v=None):
    v = v or ("helps" if edge > 1 else "hurts" if edge < -1 else "unsure")
    return {"enemy": enemy(i), "n": n, "wr": 50 + edge, "lo": 48 + edge, "hi": 52 + edge, "edge": edge, "v": v, "base": 50}


def test_peek_splits_best_and_worst_three():
    rows = [mrow(i, e) for i, e in enumerate([5, 4, 3, 2, 1, -1, -2, -3, -4, -5])]
    good, bad = bs.matchup_peek(rows)
    assert [r["edge"] for r in good] == [5, 4, 3]
    assert [r["edge"] for r in bad] == [-5, -4, -3]


def test_peek_never_lists_a_good_row_as_bad_and_handles_few_rows():
    good, bad = bs.matchup_peek([mrow(1, 2.0)])
    assert len(good) == 1 and bad == []
    assert bs.matchup_peek([]) == ([], [])


def test_matchup_rows_missing_hero_or_fields(monkeypatch):
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {"1": {}, "2": {"all": [100, None], "vs": {}}, "3": {"all": [900, 50.0]}}})
    for hid in ("1", "2", "3", "999"):
        assert bs.matchup_rows(hid) == []


def test_peek_html_signed_ranges_link_and_no_nan(monkeypatch):
    heroes = bs.S["heroes"][:4]
    me, others = heroes[0], heroes[1:]
    vs = {o["id"]: [bs.MIN + 100, 60.0 - 8 * i, 55.0 - 8 * i, 65.0 - 8 * i] for i, o in enumerate(others)}
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {me["id"]: {"all": [5000, 50.0], "vs": vs}}})
    html = bs.matchup_peek_html(me, "/heroes/x/matchups/")
    assert 'href="/heroes/x/matchups/"' in html and "Best against" in html and "Worst against" in html
    assert "+" in html and "−" in html and "nan" not in html.lower()
    monkeypatch.setattr(bs, "MATCHUPS", {})
    assert bs.matchup_peek_html(me, "/x/") == ""


def matchup(i, edge, v):
    return {"enemy": enemy(i), "edge": edge, "v": v}


def test_matchup_card_takes_the_clear_rows_the_page_shows():
    rows = [matchup(1, 9.0, "unsure"), matchup(2, 4.0, "helps"), matchup(3, 5.0, "helps"), matchup(4, 3.0, "helps"),
            matchup(5, 2.0, "helps"), matchup(6, -2.0, "hurts"), matchup(7, -6.0, "hurts"), matchup(8, -1.0, "unsure")]
    worst, best = bs.matchup_card_rows(rows)
    assert [r["edge"] for r in worst] == [-6.0, -2.0]
    assert [r["edge"] for r in best] == [5.0, 4.0, 3.0]


def test_matchup_card_needs_a_clear_row_on_both_sides():
    assert bs.matchup_card_rows([matchup(1, 5.0, "helps"), matchup(2, -5.0, "unsure")]) == ([], [])
    assert bs.matchup_card_rows([]) == ([], [])


def test_peek_leaves_out_unsure_rows():
    good, bad = bs.matchup_peek([mrow(1, 9.0, v="unsure"), mrow(2, 2.0), mrow(3, -9.0, v="unsure")])
    assert [r["edge"] for r in good] == [2.0] and bad == []


def test_peek_html_says_so_when_nothing_is_clear(monkeypatch):
    me, other = bs.S["heroes"][:2]
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {me["id"]: {"all": [5000, 50.0], "vs": {other["id"]: [bs.MIN, 51.0, 45.0, 57.0]}}}})
    html = bs.matchup_peek_html(me, "/x/")
    assert "No matchup is clearly good or bad yet." in html and "mpeek" not in html
