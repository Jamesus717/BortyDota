"""Numbers check 2: one test or two per misleading number that was fixed on the hero pages."""
import re
from pathlib import Path
from types import SimpleNamespace

import build_site as bs
from herobuild import card, data, sixslot, tables, timing
from test_herobuild_card import FakeStats as CardStats
from test_herobuild_sixslot import FakeStats as SixStats, build as six_build, row as six_row
from test_herobuild_tables import FakeStats as TableStats, build as table_build

ROOT = Path(__file__).resolve().parents[1]


def bucket(a, b, dw, lo, hi, n=300):
    return {"from": a, "to": b, "n": n, "dw5": dw, "lo": lo, "hi": hi, "tier": "solid" if n >= 100 else "thin"}


HELPS, HURTS, UNSURE = (2.0, 1.0, 3.0), (-2.0, -3.0, -1.0), (0.1, -1.0, 1.0)


def test_new_item_shows_no_rate_made_from_all_games(monkeypatch):
    stats = TableStats(table_build())
    stats.new = {"x"}
    row = {"key": "x", "n": 151, "buy_rate": 0.5, "share": 0.5, "avg_min": 9.0, "wr": 50.0, "dw5": 1.0, "lo": 0.2, "hi": 1.8}
    for html in (tables._all_items(stats, {"items": [row]}), tables._early(stats, {"early": [row]})):
        assert data.NEW_SMALL in html and "0.5%" not in html
    li = card._then_li(stats, {"items": [row]}, row)
    assert f"{data.NEW_SMALL}, 151 buys" in li and "0.5%" not in li

    monkeypatch.setattr(bs, "HB", SimpleNamespace(const={"items": {}}, item=lambda k: {"name": "X", "img": ""},
                                                  item_name=lambda k: "X",
                                                  is_new=lambda k: k == "x"))
    assert f"{data.NEW_SMALL}, 151 buys" in bs.tier_tile({"key": "x", "buys": 151, "dw5": 1.0, "lo": 0.2, "hi": 1.8}, set())


def test_after_n_min_only_when_every_later_window_hurts():
    def said(*windows):
        return timing.verdict_text({"timing": [bucket(*w) for w in windows]})

    good = (10, 13, *HELPS)
    assert said(good, (13, 16, *HURTS), (16, 19, *UNSURE)) == (
        "It clearly helps if bought by 13 min. Your win chance tends to drop when it is bought between 13 and 16 min.")
    assert said(good, (13, 16, *HURTS), (16, 19, *HURTS), (19, 22, *UNSURE, 50)).endswith("after 13 min, your win chance tends to drop.")
    # windows that touch read as one span; separate ones are both named
    assert said(good, (13, 16, *HURTS), (16, 19, *HURTS), (19, 22, *UNSURE), (22, 25, *HURTS), (25, 28, *UNSURE)).endswith(
        "Your win chance tends to drop when it is bought between 13 and 19 min and between 22 and 25 min.")


def test_costs_you_around_on_a_hero_curve():
    pts = [[8, 0.1, -1, 1, 300], [12, -2, -3, -1, 300], [16, 0.1, -1, 1, 300], [20, -2, -3, -1, 300],
           [24, -2, -3, -1, 300], [28, 0.1, -1, 1, 300]]
    assert timing.verdict_text({"timing": timing.from_curve(pts)}) == "Your win chance tends to drop when it is bought around 12 min and between 20 and 24 min."


def test_six_slot_says_the_real_count(monkeypatch):
    monkeypatch.setattr(sixslot.data, "item_icon", lambda *a, **k: "")
    short = {"games": 2000, "items": [six_row(k, 1.0) for k in ("bfury", "manta", "skadi")], "boots": []}
    _, what = sixslot.render(SixStats(), short, "Axe", None)
    assert what.startswith("3 of the 6 slots") and "full" not in what
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {})
    assert sixslot.render(SixStats(), six_build(), "Axe", None)[1].startswith("A full 6-slot inventory")


def test_no_win_rate_under_30_games():
    assert tables._talent_wr({"wr": 100.0, "n": 1}) == data.FEW
    assert "55.0%" in tables._talent_wr({"wr": 55.0, "n": data.SHOWN})
    opt = {"ability": "t1", "share": 100.0, "wr": 100.0, "n": 1}
    quick = card._talents(CardStats({}), {"skill_builds": {"talents": [{"level": 10, "options": [opt]}]}})
    assert "few games" in quick and "100%" in quick  # the option stays listed


def test_neutral_rows_under_30_games():
    stats = TableStats(table_build())
    thin = {"key": "x", "n": 1, "share": 1.0, "wr": 0.0}
    solid = {"key": "y", "n": 200, "share": 90.0, "wr": 51.0}
    html = tables._neutrals(stats, {"neutrals": [{"tier": 1, "picks": [solid, thin]}]})
    assert "/i/y.png" in html and "/i/x.png" not in html
    only_thin = tables._neutrals(stats, {"neutrals": [{"tier": 1, "picks": [thin]}]})
    assert "/i/x.png" in only_thin and "few games" in only_thin and "0.0%" not in only_thin


def test_shadowraze_is_one_row_in_the_level_grid():
    picks = [{"ability": f"nevermore_shadowraze{i}", "share": s} for i, s in ((1, 97.0), (2, 2.0), (3, 0.5))]
    html = tables._grid(TableStats(table_build()), {"by_level": [{"level": 1, "picks": picks}]})
    assert html.count('<th scope="row"') == 1 and '<span class="num">100</span>' in html


def test_one_game_is_singular():
    assert ">Carry · 1 game<" in card._thin_tab("/h/", "1", 1, False).replace(data.POS_NAME["1"], "Carry")
    assert "1,200 games<" in card._thin_tab("/h/", "1", 1200, False)


def test_chart_label_names_win_rate_only_when_drawn():
    curve = timing.from_curve([[8, 0.1, -1, 1, 300], [12, 1, 0.5, 1.5, 300]])
    with_wr = [{**bucket(10, 13, *HELPS), "wr": 50.0, "w0": 50.0}, {**bucket(13, 16, *HELPS), "wr": 51.0, "w0": 50.0}]
    stats = CardStats({})
    assert "win rate below" not in timing.card(stats, "bkb", {"timing": curve})
    assert "with win rate below." in timing.card(stats, "bkb", {"timing": with_wr})


def test_zero_has_no_sign():
    import proof_page
    import share_card
    assert [bs.signed(-0.04), proof_page.signed(0), share_card.signed(-0.0)] == ["0.0", "0.0%", "0.0"]
    assert bs.span(-0.0, 2.5).startswith("0.0% to")
    js = (ROOT / "site" / "static" / "site.js").read_text(encoding="utf-8")
    assert re.search(r"const signedNum = .*\+s === 0 \? \"\"", js) and ">= 0 ? \"+\"" not in js
    assert js.index('"use strict";') < js.index("const signedNum")
