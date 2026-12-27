"""When to buy panel: verdict lines, card ids, ordering, overflow, fallback, and a sweep over the mock."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

from herobuild import data, timing  # noqa: E402


def bucket(a, b, dw, lo, hi, n=300, tier="solid"):
    return {"from": a, "to": b, "n": n, "wr": 55.0, "wr_lo": 52.0, "wr_hi": 58.0, "w0": 54.0,
            "dw5": dw, "lo": lo, "hi": hi, "tier": tier}


CTX = [{"state": "behind", "n": 300, "dw5": 3.0, "lo": 1.0, "hi": 5.0},
       {"state": "even", "n": 300, "dw5": 0.1, "lo": -1.0, "hi": 1.0},
       {"state": "ahead", "n": 300, "dw5": -2.0, "lo": -3.0, "hi": -1.0}]


def row(key, n=500, timing=None, window=None, **kw):
    return {"key": key, "n": n, "dw5": 1.0, "lo": 0.2, "hi": 1.8, "median_min": 14.0, "timing": timing,
            "good_window": window, "context": CTX, **kw}


class FakeStats:
    def __init__(self, files=None):
        self.files = files or {}
        self.const = {"heroes": {"1": {"name": "Anti-Mage", "slug": "antimage"}}, "items": {}}

    def hero(self, hid):
        return self.h

    def item_file(self, key):
        return self.files.get(key)

    def item(self, key):
        return {"name": key.replace("_", " ").title(), "img": ""}

    def item_name(self, key):
        return self.item(key)["name"]

    def hero_meta(self, hid):
        return self.const["heroes"].get(hid, {})


def stats_for(items, path=None, files=None):
    s = FakeStats(files)
    s.h = {"positions": {"all": {"items": items, "core_builds": (
        [{"path": path, "n": 500, "dw5": [1] * len(path)}] if path else [])}}}
    return s


def test_good_up_to():
    it = row("a", timing=[bucket(10, 13, 2, 1, 3), bucket(13, 16, 1, 0.2, 2), bucket(16, 19, 0, -1, 1)],
             window={"from": 10, "to": 16})
    assert timing.verdict_text(it) == "It clearly helps if bought by 16 min."


def test_best_between_and_costs():
    it = row("a", timing=[bucket(8, 11, 0, -1, 1), bucket(11, 14, 2, 1, 3), bucket(14, 17, -2, -3, -1)],
             window={"from": 11, "to": 14})
    assert timing.verdict_text(it) == ("It clearly helps when bought between 11 and 14 min. "
                                       "When it is bought after 14 min, your win chance tends to drop.")


def test_unsure_everywhere():
    it = row("a", timing=[bucket(8, 11, 0.1, -1, 1), bucket(11, 14, 0, -1, 1)])
    assert timing.verdict_text(it) == "Timing doesn't change much."


def test_strongest_is_the_biggest_clear_gain_on_the_page():
    st = stats_for([row("a", timing=[bucket(10, 13, 2, 1, 3), bucket(13, 16, 9, -1, 19)]),
                    row("b", timing=[bucket(10, 13, 3, 2, 4), bucket(13, 16, 8, 7, 9, n=50, tier="thin")])])
    top = timing.strongest(st, "1", "all")
    assert top == {"item": "B", "when": "10 to 13 min", "dw": 3, "n": 300, "all_roles": False}


def test_strongest_goes_by_the_low_end_so_a_noisy_bin_cannot_win():
    st = stats_for([row("a", timing=[bucket(10, 13, 2, 1.5, 2.5, n=4000), bucket(40, 43, 6, 0.5, 11.5, n=120)])])
    assert timing.strongest(st, "1", "all")["when"] == "10 to 13 min"


def test_no_strongest_line_without_a_clear_gain_or_from_all_heroes():
    assert timing.strongest(stats_for([row("a", timing=[bucket(10, 13, 2, -1, 3)])]), "1", "all") is None
    files = {"c": {"timing": [bucket(10, 13, 4, 2, 6)]}}
    assert timing.strongest(stats_for([row("c")], path=["c"], files=files), "1", "all") is None


def test_too_few():
    it = row("a", timing=[bucket(8, 11, 2, 1, 3), bucket(11, 14, 0, -1, 1, n=10, tier="too_few")])
    assert timing.verdict_text(it) == "There are too few games to read timing."


def test_card_has_id_chart_table_context():
    it = row("bfury", timing=[bucket(10, 13, 2, 1, 3), bucket(13, 16, 1, 0.2, 2, n=50)], window={"from": 10, "to": 16})
    html = timing.render(stats_for([it]), "1", "all")
    assert 'id="timing-bfury"' in html and 'id="timing"' in html
    assert 'viewBox="' in html and 'role="img"' in html and 'aria-label="' in html
    assert html.count("See the numbers") == html.count("<svg")
    assert "Behind" in html and "Ahead" in html
    assert 'class="dot thin"' in html  # n < 100 is hollow
    assert "yellow line is ΔW" in html


def test_path_items_first_then_by_n():
    bs = [bucket(10, 13, 2, 1, 3), bucket(13, 16, 1, 0.2, 2)]
    items = [row("big", n=900, timing=bs), row("mid", n=500, timing=bs), row("p1", n=100, timing=bs),
             row("p2", n=50, timing=bs), row("notime", n=9999)]
    html = timing.render(stats_for(items, path=["p1", "p2"]), "1", "all")
    ids = re.findall(r'id="timing-(\w+)"', html)
    assert ids == ["p1", "p2", "big", "mid"]


def test_more_than_eight_goes_in_details():
    bs = [bucket(10, 13, 2, 1, 3), bucket(13, 16, 1, 0.2, 2)]
    items = [row(f"i{k}", n=1000 - k, timing=bs) for k in range(11)]
    html = timing.render(stats_for(items), "1", "all")
    assert "More items (3)" in html
    head, tail = html.split("<details class=\"tmore\">")
    assert head.count('class="tcard"') == 8 and tail.count('class="tcard"') == 3


def test_fallback_to_all_heroes():
    bs = [bucket(10, 13, 2, 1, 3), bucket(13, 16, 1, 0.2, 2)]
    files = {"p1": {"buys": 800, "dw5": 1.0, "lo": 0.5, "hi": 1.5, "median_min": 12, "timing": bs,
                    "good_window": {"from": 10, "to": 16}, "context": CTX}}
    html = timing.render(stats_for([row("p1")], path=["p1"], files=files), "1", "all")
    assert "Not enough Anti-Mage games to read timing yet" in html and "<b>all heroes</b>" in html
    assert 'id="timing-p1"' in html


def test_nothing_at_all():
    html = timing.render(stats_for([row("p1")], path=["p1"]), "1", "all")
    assert "Not enough games to read timing yet." in html
    assert timing.render(stats_for([]), "1", "none").count("Not enough games") == 1


def test_escapes_text():
    it = row("x<i>", timing=[bucket(10, 13, 2, 1, 3), bucket(13, 16, 1, 0.2, 2)])
    html = timing.render(stats_for([it]), "1", "all")
    assert "<i>" not in html and "X&lt;I&gt;" in html


def test_mock_sweep_never_raises():
    stats = data.load()
    if not stats or not stats.mock:
        pytest.skip("mock stats not generated")
    for hid in stats.const["heroes"]:
        hero = stats.hero(hid)
        if not hero:
            continue
        for pos in hero["positions"]:
            out = timing.render(stats, hid, pos)
            assert out.startswith('<section class="hbpanel hbblock" id="timing">')


def test_good_window_ignores_bins_under_100_buys_and_edges_never_round_to_zero():
    from herobuild import data
    b = {"n": 300, "lo": 0.2, "hi": 1.0}
    timing_bins = [{**b, "from": 10, "to": 15}, {**b, "from": 15, "to": 20, "n": 40}, {**b, "from": 20, "to": 25}]
    assert data.good_window({"timing": timing_bins, "good_window": {"from": 10, "to": 25}}) == {"from": 10, "to": 15}
    assert data.good_window({"timing": [{**b, "from": 1, "to": 2, "n": 5}], "good_window": {"from": 1, "to": 2}}) == {}
    assert data.edge(0.04) == "+0.04" and data.edge(-0.04) == "−0.04" and data.edge(1.0) == "+1.0" and data.edge(1.25) == "+1.2"


def test_hero_curve_when_the_role_has_no_timing():
    # site.json build.curves.hero_item points: [minute, ΔW, low, high, buys]
    pts = [[12.0, 2.0, 1.0, 3.0, 400], [16.0, 1.0, 0.2, 1.8, 300], [20.0, -1.5, -2.5, -0.5, 200]]
    it = row("yasha", dw5=1.9, lo=1.2, hi=2.6, n=900)
    stats = stats_for([it, row("notime")])
    stats.h["positions"]["1"] = stats.h["positions"]["all"]
    every = timing.render(stats, "1", "all", curves={"1:yasha": pts})
    assert 'class="tsrc"' not in every and "Some charts" not in every  # all-roles page: the curve is its own scope
    html = timing.render(stats, "1", "1", curves={"1:yasha": pts})
    assert re.findall(r'id="timing-(\w+)"', html) == ["yasha"]
    assert "Chart: Anti-Mage, all roles, 900 buys as a core item." in html
    assert '<p class="tverdict">All roles: it clearly helps' in html  # the borrowed verdict names its games
    assert "Position 1 has no per-minute numbers of its own" in html
    assert "+1.9%" in html  # the headline chip is this role's ΔW, as on the Build tab
    assert "Win rate" not in html and "grey line" not in html  # curves have no win rate
    assert "around 12 min" in html and "Behind" in html
    assert html.index("Behind") < html.index("<svg")  # verdict, then behind/even/ahead, then the chart


def test_from_curve_edges_and_tiers():
    bs = timing.from_curve([[10.0, 1, 0, 2, 150], [14.0, 1, 0, 2, 50], [20.0, 1, 0, 2, 10]])
    assert [(b["from"], b["to"]) for b in bs] == [(8.0, 12.0), (12.0, 17.0), (17.0, 23.0)]
    assert [b["tier"] for b in bs] == ["solid", "thin", "too_few"] and bs[0]["at"] == 10.0


def test_own_timing_beats_curve_and_all_heroes_is_labelled_per_card():
    bs = [bucket(10, 13, 2, 1, 3), bucket(13, 16, 1, 0.2, 2)]
    files = {"p1": {"buys": 800, "dw5": -0.7, "lo": -1, "hi": -0.4, "timing": bs, "context": CTX}}
    items = [row("own", n=700, timing=bs), row("p1", n=600)]
    html = timing.render(stats_for(items, path=["p1"], files=files), "1", "all",
                         curves={"1:own": [[12.0, 5, 4, 6, 999]]})
    assert re.findall(r'id="timing-(\w+)"', html) == ["p1", "own"]
    assert "Chart: <b>all heroes</b>" in html and "those charts use more games" in html
    assert '<p class="tverdict">All heroes: ' in html and '<p class="tverdict">All roles' not in html
    assert "−0.7%" not in html.split('id="timing-p1"')[1].split("</header>")[0]  # chip is the role's +1.0%, not all heroes


def test_thin_bin_ranges_do_not_set_the_scale():
    # a thin tail bin with a huge range must not squash the real signal: the scale fits the sure bins and every dot
    item = {"timing": [
        {"from": 10, "to": 20, "dw5": 1.0, "lo": 0.5, "hi": 1.5, "n": 5000},
        {"from": 20, "to": 30, "dw5": 2.0, "lo": 1.5, "hi": 2.5, "n": 5000},
        {"from": 30, "to": 40, "dw5": -3.0, "lo": -12.0, "hi": 6.0, "n": 40},
    ]}
    svg = timing.svg_chart(item, "x")
    ticks = re.findall(r'class="tick"[^>]*text-anchor="end">([^<]+)</text>', svg)
    assert "-12%" not in "".join(ticks) and "−12%" not in "".join(ticks)
    assert any(t in ("-4%", "−4%") for t in ticks) and any(t in ("+3%", "+4%") for t in ticks)


def test_hero_curve_names_the_bin_when_the_edges_match():
    pts = [[12.0, 2.0, 1.0, 3.0, 400], [21.0, 1.0, 0.2, 1.8, 300], [55.0, -1.5, -2.5, -0.5, 200]]
    stats = stats_for([row("yasha", dw5=1.9, lo=1.2, hi=2.6, n=900)])
    html = timing.render(stats, "1", "all", curves={"1:yasha": pts}, edges={"1:yasha": [[12, 14], [20, 23], [50, None]]})
    assert "20-23 min" in html and "50+ min" in html and "around" not in html
    plain = timing.render(stats, "1", "all", curves={"1:yasha": pts})
    assert plain == timing.render(stats, "1", "all", curves={"1:yasha": pts}, edges={"1:yasha": [[12, 14]]})
    assert "around 21 min" in plain
