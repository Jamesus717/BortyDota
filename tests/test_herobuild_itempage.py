"""Item page section: mock sweep, empty timing, hero links, chip-before-buys order, missing file."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

from herobuild import data, itempage  # noqa: E402

MOCK = Path(__file__).resolve().parents[1] / "site" / "mock" / "out" / "742a" / "all"


def bucket(a, b, dw=1.0, lo=0.2, hi=1.8):
    return {"from": a, "to": b, "n": 300, "wr": 55.0, "wr_lo": 52.0, "wr_hi": 58.0, "w0": 54.0,
            "dw5": dw, "lo": lo, "hi": hi, "tier": "solid"}


class FakeStats:
    def __init__(self, files):
        self.files = files

    def item_file(self, key):
        return self.files.get(key)

    def item_heroes(self, key):
        return []

    def item_name(self, key):
        return key.replace("_", " ").title() + " <b>"

    def item(self, key):
        return {"name": self.item_name(key), "img": ""}

    def hero_meta(self, hid):
        return {"1": {"name": "Anti-Mage", "slug": "antimage", "img": ""}}.get(hid, {})


def item(**kw):
    base = {"key": "blink", "buys": 900, "dw5": 1.0, "lo": 0.2, "hi": 1.8, "median_min": 14.0,
            "timing": [bucket(10, 15), bucket(15, 20, 0.5, -0.2, 1.2)], "good_window": {"from": 10, "to": 15},
            "context": [], "by_order": [{"order": 1, "n": 50, "dw5": 1.2}, {"order": 2, "n": 40, "dw5": -0.4}],
            "heroes": {"best": [{"hero": "1", "n": 120, "dw5": 2.0, "lo": 1.0, "hi": 3.0}], "worst": []}}
    base.update(kw)
    return base


def test_missing_item_file():
    assert itempage.render(FakeStats({}), "nope") == ""


def test_empty_timing_sentence():
    html = itempage.render(FakeStats({"blink": item(timing=[], good_window=None)}), "blink")
    assert "Not enough games to read timing yet." in html
    assert 'id="when"' in html


def test_hero_links_and_chip_before_buys():
    html = itempage.render(FakeStats({"blink": item()}), "blink")
    assert 'href="/heroes/antimage/"' in html
    row = re.search(r"<tr><th scope=\"row\"><a class=\"hcell\".*?</tr>", html).group(0)
    assert row.index("dwchip") < row.index('class="num"')
    assert "1st core item" in html and "−0.4%" in html


def test_wide_layout_puts_chart_and_slots_beside_numbers():
    html = itempage.render(FakeStats({"blink": item()}), "blink")
    a = html.index('class="iwhen"')
    assert a < html.index('class="tchart"') < html.index('class="iorder"') < html.index('class="tnums"') < html.index('class="iheroes"')
    assert html.count("ΔW (win chance added)") == 1
    empty = itempage.render(FakeStats({"blink": item(timing=[], good_window=None)}), "blink")
    assert 'class="iwhen"' not in empty and 'class="iorder"' in empty


def test_escapes_name_and_unknown_hero_no_crash():
    f = item(heroes={"best": [{"hero": "999", "n": 5, "dw5": None}], "worst": None}, by_order=None, timing=None)
    html = itempage.render(FakeStats({"blink": f}), "blink")
    assert "<b>" not in html.split("<h2>")[1].split("</h2>")[0]
    assert "Hero 999" in html


def test_head_assets():
    assert itempage.head_assets() == ["hb-base.css", "hb-timing.css", "hb-item.css"]


def test_mock_sweep():
    if not (MOCK / "meta.json").exists():
        pytest.skip("mock missing")
    st = data.Stats(MOCK)
    keys = [p.stem for p in (MOCK / "items").glob("*.json")]
    assert keys
    pages = [itempage.render(st, k) for k in keys]
    assert any(pages)
    assert all(html == "" or 'id="when"' in html for html in pages)


class TopStats(FakeStats):
    def __init__(self, f, rows=()):
        super().__init__({"blink": f})
        self.rows = list(rows)

    def item_heroes(self, key):
        return self.rows


def row(hero="1", n=400, dw=2.0, lo=1.0, hi=3.0):
    return {"hero": hero, "n": n, "dw5": dw, "lo": lo, "hi": hi}


@pytest.mark.parametrize("kw, word", [
    ({}, "Clearly helps"),
    ({"dw5": -1.0, "lo": -1.8, "hi": -0.2}, "Clearly hurts"),
    ({"dw5": 0.1, "lo": -0.5, "hi": 0.7}, "Not sure yet"),
    ({"buys": 40}, "Too few games"),
])
def test_top_block_verdict_states(kw, word):
    html = itempage.top_block(TopStats(item(w0=50.0, **kw)), "blink")
    assert f">{word}</span>" in html.split("</p>")[0]
    assert ("likely" in html.split('class="ians"')[0]) == (word != "Too few games")
    assert html.count('href="/how-dw-works/"') == 1


def test_top_block_only_shows_what_the_data_supports():
    thin_ctx = [{"state": "behind", "n": 20, "dw5": 3.0, "lo": 1.0, "hi": 5.0}]
    f = item(timing=[bucket(10, 15, 0.1, -0.5, 0.7)], context=thin_ctx)
    unsure = [row(dw=2.0, lo=-1.0, hi=5.0), row(n=50, dw=4.0)]
    html = itempage.top_block(TopStats(f, unsure), "blink")
    assert "No hero clearly stands out yet." in html and "Anti-Mage" not in html
    assert "When it has helped" not in html
    assert "Behind, even or ahead" not in html


def test_top_block_heroes_timing_and_split_with_buys():
    ctx = [{"state": "behind", "n": 500, "dw5": 1.7, "lo": 0.4, "hi": 3.0}]
    html = itempage.top_block(TopStats(item(context=ctx), [row()]), "blink")
    assert "Anti-Mage" in html and "likely +1.0% to +3.0%, 400 buys" in html
    assert "between <b class=\"num\">10 and 15 min</b>" in html and "300 buys</span> in that window" in html
    assert "Behind, even or ahead" in html
    assert '<a href="#by-hero">All heroes</a>' in html
    many = itempage.top_block(TopStats(item(), [row()]), "blink", total=119)
    assert 'href="#by-hero" data-find="item-table">Not your hero? Search all 119</a>' in many and "All heroes</a>" not in many
    assert '<a href="#by-hero">All heroes</a>' in itempage.top_block(TopStats(item(), [row()]), "blink", total=8)
    new = itempage.top_block(TopStats(item(), [row()]), "blink", heroes_anchor="#when")
    assert '<a href="#when">Best and worst heroes</a>' in new
    assert "Behind, even or ahead" not in itempage.render(FakeStats({"blink": item(context=ctx)}), "blink", split=False)
    unsure = [{"state": "even", "n": 500, "dw5": 0.2, "lo": -0.4, "hi": 0.8}]
    assert "Behind, even or ahead" not in itempage.top_block(TopStats(item(context=unsure)), "blink")
    assert "Behind, even or ahead" in itempage.render(FakeStats({"blink": item(context=unsure)}), "blink", split=False)


def test_pays_off_late_badge_only_with_contract_v13_field():
    """Contract v1.3 adds pays_off_late + dw_end_adj; the item page shows a badge and a sentence only when set."""
    f = {"buys": 900, "dw5": 0.4, "lo": -0.2, "hi": 1.0}
    assert "Pays off late" not in itempage.top_block(TopStats(f), "blink")
    f = dict(f, pays_off_late=True, dw_end_adj=2.1, end_lo=1.2, end_hi=3.0)
    html = itempage.top_block(TopStats(f), "blink")
    assert 'class="latebadge">Pays off late</span> Counted until the game ends it adds +2.1% (likely +1.2% to +3.0%)' in html
    assert itempage.top_block(TopStats(None), "blink") == ""


def test_behind_even_ahead_split_and_open_numbers():
    ctx = [{"state": "behind", "n": 500, "dw5": 1.7, "lo": 0.4, "hi": 3.0},
           {"state": "ahead", "n": 40, "dw5": -1.0, "lo": -3.0, "hi": 1.0}]
    html = itempage.render(FakeStats({"blink": item(context=ctx)}), "blink")
    assert "Bought while behind</span> <b class=\"num\">+1.7%</b> win chance" in html and "Clearly helps, likely +0.4% to +3.0%" in html
    assert "Bought while ahead" in html and "Too few buys to say</span>" in html and "Bought while even" not in html
    assert '<details class="tnums" open>' in html


def test_top_block_marks_a_verdict_on_few_buys_as_a_smaller_sample():
    def top(n):
        return itempage.top_block(TopStats(item(buys=n)), "blink")
    assert "smaller sample" in top(301)
    assert "smaller sample" not in top(500)
    assert "smaller sample" not in top(40)   # already says too few games


def rated(hero, rate, dw=2.0, n=600):
    return {"hero": hero, "n": n, "dw5": dw, "lo": dw - 0.5, "hi": dw + 0.5, "buy_rate": rate}


def test_common_rows_drop_rare_buyers_and_thin_rows():
    rows = [rated("1", 2.4, 9.0), rated("2", 10.0), rated("3", 40.0, n=50)]
    assert data.common_rows(rows) == ([rows[1]], False)


def test_common_rows_niche_item_keeps_old_rows_and_new_item_is_not_filtered():
    niche = [rated("1", 2.4), rated("2", 9.9)]
    assert data.common_rows(niche) == (niche, True)
    new = [rated("1", None)]
    assert data.common_rows(new) == (new, False)


def stats_folder(tmp_path, rates):
    for sub in ("heroes", "items"):
        (tmp_path / sub).mkdir()
    for name, body in {"meta": {}, "constants": {"items": {}, "heroes": {}, "abilities": {}}, "index": {}, "items/blink": {"key": "blink"}}.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(body))
    for hid, rate in rates.items():
        row = rated(hid, rate) | {"key": "blink"}
        (tmp_path / "heroes" / f"{hid}.json").write_text(json.dumps({"positions": {"all": {"items": [row]}}}))
    return data.Stats(tmp_path)


def test_item_file_lists_only_common_buyers(tmp_path):
    f = stats_folder(tmp_path, {"1": 30.0, "2": 2.0}).item_file("blink")
    assert [r["hero"] for r in f["heroes"]["best"]] == ["1"] and f["heroes"]["worst"] == []
    assert f["heroes_rare"] is False


def test_item_file_fallback_keeps_rows_and_says_so(tmp_path):
    st = stats_folder(tmp_path, {"1": 3.0, "2": 2.0})
    f = st.item_file("blink")
    assert len(f["heroes"]["best"]) == 2 and f["heroes_rare"] is True
    assert "include heroes who rarely buy it" in itempage.render(st, "blink")


def test_item_without_share_data_says_its_lists_are_not_filtered(tmp_path):
    st = stats_folder(tmp_path, {"1": None, "2": None})
    page = itempage.render(st, "blink")
    assert data.NO_RATE in page and "include heroes who rarely buy it" not in page
    assert "Only heroes who buy it" not in page


def test_best_worst_heroes_show_clear_rows_and_group_the_rest():
    def hero(h, dw, lo, hi):
        return {"hero": h, "n": 500, "dw5": dw, "lo": lo, "hi": hi}
    best = [hero("1", 3.0, 1.0, 5.0), hero("2", 2.0, -1.0, 5.0)]
    worst = [hero("3", -0.5, -2.0, 1.0)]
    html = itempage.render(FakeStats({"blink": item(heroes={"best": best, "worst": worst})}), "blink")
    shown, grouped = html.split("Too close to call (2)")
    assert "Anti-Mage" in shown and "Hero 2" not in shown and "Hero 3" not in shown
    assert "No other hero has a clear result yet." in shown
    assert grouped.index("Hero 2") < grouped.index("Hero 3") and "Anti-Mage" not in grouped
