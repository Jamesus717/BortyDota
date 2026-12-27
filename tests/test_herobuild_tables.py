"""In-depth Build tables: fixture tests (no mock needed) plus a loop over every mock hero x position."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

from herobuild import data, tables  # noqa: E402


class FakeStats:
    """Just enough of data.Stats for the renderer."""

    def __init__(self, build, neutrals=None):
        self._hero = {"positions": {"1": build}}
        self.items = {k: {"name": k.title(), "img": f"/i/{k}.png", "is_core": core} for k, core in
                      [("a", True), ("b", True), ("c", True), ("d", True), ("x", True), ("y", True), ("tango", False),
                       ("branches", False), ("bt", False)]}

    def hero(self, hid):
        return self._hero

    new: set = set()

    def is_new(self, key):
        return key in self.new

    def item(self, key):
        return self.items.get(key) or {"name": key, "img": "", "is_core": False}

    def item_name(self, key):
        return self.item(key)["name"]

    def ability(self, key):
        if key == "talent":
            return {"name": "Talent", "img": "", "is_talent": True}
        return {"name": key.upper(), "img": "", "is_talent": key.startswith("special_bonus")}

    def hero_meta(self, hid):
        return {"name": "Enemy <b>", "img": "/h/e.png"}


def ctx(a, b, c, n=300):
    return [{"state": s, "n": n, "dw5": v, "lo": v - 0.5, "hi": v + 0.5} for s, v in zip(("behind", "even", "ahead"), (a, b, c))]


def item(key, n=300, dw=1.0, timing=False, vs=False):
    r = {"key": key, "n": n, "buy_rate": 20.0, "median_min": 20.0, "avg_min": 20.0, "wr": 52.0, "dw5": dw, "lo": dw - 0.5,
         "hi": dw + 0.5, "dw_end": 0.4, "context": ctx(2.0, -1.0, 0.0),
         "by_order": [{"order": 1, "n": n, "dw5": dw, "lo": 0, "hi": 1, "avg_min": 12}]}
    if timing:
        r["timing"] = [{"from": 10, "to": 13, "n": 200, "dw5": 1}]
    if vs:
        r["vs"] = {"best": [{"hero": "5", "adj": 1.0, "n": 100}], "worst": []}
    return r


def build(**kw):
    b = {
        "games": 2000,
        "core_builds": [
            {"path": ["a", "b", "c"], "n": 900, "wr": 50.0, "avg_min": [10, 20, 30], "dw5": [0.5, 0.5, 0.5],
             "dw5_lo": [0, 0, 0], "dw5_hi": [1, 1, 1]},
            {"path": ["a", "d", "c"], "n": 150, "wr": 55.0, "avg_min": [10, 20, 30], "dw5": [2.0, 1.0, 1.0],
             "dw5_lo": [1, 0, 0], "dw5_hi": [3, 2, 2]},
            {"path": ["x", "y", "c"], "n": 40, "wr": 55.0, "avg_min": [10, 20, 30], "dw5": [0.1, 0.1, 0.1],
             "dw5_lo": [0, 0, 0], "dw5_hi": [1, 1, 1]},
            {"path": ["a", "b"], "n": 1000, "wr": 50.0, "avg_min": [10, 20], "dw5": [1.0, 1.0], "dw5_lo": [0, 0], "dw5_hi": [2, 2]},
        ],
        "items": [item("a", dw=3.0), item("b", dw=2.0, timing=True), item("c", dw=1.0), item("x", dw=1.5, vs=True),
                  item("y", n=60, dw=2.5), item("tango", n=10)],
        "starting_items": {"sets": [{"items": ["tango", "branches", "branches"], "n": 500, "share": 40.0, "wr": 50.0, "lane_dw": 1.2},
                                    {"items": ["tango"], "n": 10, "share": 1.0, "wr": 50.0, "lane_dw": 0.1}]},
        "early": [{"key": "bt", "n": 100, "share": 50.0, "avg_min": 5.0, "wr": 50.0, "dw5": 1.0, "lo": 0.5, "hi": 1.5}],
        "boots": [],
        "skill_builds": {
            "orders": [{"levels": ["q", "w", "q"], "n": 100, "share": 50.0, "wr": 50.0}],
            "by_level": [{"level": 1, "picks": [{"ability": "q", "share": 72.0}]},
                         {"level": 10, "picks": [{"ability": "talent", "share": 100.0}]}],
            "talents": [{"level": 10, "options": [
                {"ability": "special_bonus_1", "share": 60.0, "wr": 51.0, "n": 100, "dw5": None, "lo": None, "hi": None},
                {"ability": "special_bonus_2", "share": 40.0, "wr": 52.0, "n": 100, "dw5": 1.1, "lo": 0.2, "hi": 2.0}]}],
            "max_order": [{"order": ["q", "w", "e"], "n": 10, "share": 58.0, "wr": 50.0}],
        },
        "neutrals": [],
    }
    b.update(kw)
    return b


def html(**kw):
    b = build(**kw)
    return tables.render(FakeStats(b), "1", "1")


def section(h, sid):
    m = re.search(rf'<(section|details) class="hbt-sec hbblock[^"]*" id="{sid}".*?</\1>', h, re.S)
    return m.group(0) if m else ""


def test_wrapper_and_ids():
    h = html()
    assert h.startswith('<section class="hbpanel')
    for sid in ("paths", "situational", "starting", "early", "skills", "slots", "items"):
        assert f'id="{sid}"' in h and f'id="{sid}-h"' in h


def test_long_lists_fold_on_phones_core_builds_do_not():
    h = html()
    assert section(h, "paths").startswith("<section")
    for sid in ("situational", "early"):
        assert section(h, sid).startswith("<details") and f"{section(h, sid)}{data.OPEN_WIDE}" in h
        assert "data-wide-open><summary>" in section(h, sid)


def test_paths_most_played_first_never_summed_with_badges():
    s = section(html(), "paths")
    assert "Total ΔW" not in s and 'class="total' not in s  # step ΔWs are never added into one score
    three = s.split("First two items")[0]
    order = [m for m in re.findall(r'<tr class="path[^"]*">.*?</tr>', three, re.S)]
    assert len(order) == 3
    games = [int(re.search(r'col-n[^>]*><span class="num">([\d,]+)<', r).group(1).replace(",", "")) for r in order]
    assert games == sorted(games, reverse=True)
    assert "Most played" in order[0]
    assert sum("Best-supported" in r for r in order) == 1


def test_thin_rows_greyed_and_labelled():
    s = section(html(), "situational")
    assert '<tr class="thin">' in s and s.count('class="sub toofew"') == 1  # only y (n=60)
    assert "Enemy &lt;b&gt;" in s  # hero names are escaped


def test_neutrals_omitted_when_empty():
    assert 'id="neutrals"' not in html()
    h = html(neutrals=[{"tier": 1, "picks": [{"key": "a", "n": 5, "share": 30.0, "wr": 50.0}]}])
    assert 'id="neutrals"' in h


def test_talent_without_dw5_shows_no_placeholder():
    s = section(html(), "skills")
    assert "ΔW soon" not in s
    assert "Level" in s and "58%" in s


def test_talent_percentages_are_labelled():
    s = section(html(), "skills")
    assert "60% pick it" in s and "51.0%</span> win rate" in s


def test_timing_links_only_for_rows_with_timing():
    s = section(html(), "items")
    assert s.count('href="#timing-') == 1 and 'href="#timing-b"' in s
    assert 'id="row-a"' in s and 'id="row-tango"' not in s  # n < 30 hidden


def _headers(tbl):
    return re.findall(r"<th scope=\"col\"[^>]*>(.*?)</th>", tbl)


@pytest.mark.parametrize("sid", ["situational", "starting", "early", "items", "slots"])
def test_dw_column_before_win_rate(sid):
    s = section(html(), sid)
    for tbl in re.findall(r"<table.*?</table>", s, re.S):
        heads = _headers(tbl)
        dw = [i for i, h in enumerate(heads) if "ΔW" in h and "end" not in h]
        win = [i for i, h in enumerate(heads) if h == "Win %"]
        if win:
            assert dw and dw[0] < win[0], heads


def test_starting_collapses_duplicates():
    s = section(html(), "starting")
    assert "×2" in s and "10:00" in s


def test_missing_blocks_do_not_crash():
    h = tables.render(FakeStats({"games": 1}), "1", "1")
    assert h.startswith('<section class="hbpanel"') or "hbpanel" in h
    assert tables.render(FakeStats(build()), "1", "9") == ""


def test_every_mock_hero_and_position_renders():
    folder = data.MOCK
    if not (folder / "meta.json").exists():
        pytest.skip("no mock stats")
    stats = data.Stats(folder)
    n = 0
    for hid in stats.const["heroes"]:
        hero = stats.hero(hid)
        if not hero:
            continue
        for pos in hero["positions"]:
            out = tables.render(stats, hid, pos)
            assert 'id="build"' in out
            n += 1
    assert n > 0


# --- v1.2 ---------------------------------------------------------------------------
def _v12():
    lv = ["q", "w", "q", "w", "q", "w", "q", "w", "q", "w", "q", "w", "q", "w", "special_bonus_1", "special_bonus_attributes"]
    by = [{"level": 10, "picks": [{"ability": "w", "kind": "ability", "n": 6, "share": 58.0},
                                  {"ability": "special_bonus_1", "kind": "talent", "n": 3, "share": 30.0},
                                  {"ability": "special_bonus_2", "kind": "talent", "n": 1, "share": 8.0},
                                  {"ability": "special_bonus_attributes", "kind": "attributes", "n": 1, "share": 4.0}]}]
    sb = build()["skill_builds"]
    sb.update({"orders": [{"levels": lv, "n": 100, "share": 50.0, "wr": 50.0}], "by_level": by,
               "talent_levels": [{"level": 10, "talent": 38.0, "ability": 58.0, "attributes": 4.0, "n": 500}]})
    return html(skill_builds=sb)


def test_grid_has_talent_and_stats_rows_summing_100():
    s = section(_v12(), "skills")
    grid = s.split('class="hbt-lvgrid"')[1].split("</table>")[0]
    assert ">Any talent</span>" in grid and ">Stats (+2 all)</span>" in grid
    rows = re.findall(r'<tr><th scope="row" class="gl">.*?</tr>', grid, re.S)
    levels = [int(x) for x in re.findall(r'<th scope="col" class="num[^"]*">(\d+)</th>', grid)]
    i10 = levels.index(10)
    col10 = 0
    for r in rows:
        cells = re.findall(r'<td class="g[^>]*>(.*?)</td>', r, re.S)
        m = re.search(r">(\d+)</span>", cells[i10])
        col10 += int(m.group(1)) if m else 0
    assert 98 <= col10 <= 102
    talent_row = next(r for r in rows if ">Any talent</span>" in r)
    assert ">38</span>" in talent_row


def test_orders_16_levels_with_markers_and_talent_levels_table():
    s = section(_v12(), "skills")
    assert "Levels 1–16" in s
    assert ">+Stats</span>" in s and ">SPECIAL_BONUS_1</span>" in s and ">skill instead</span>" in s and "Gold boxes are talent levels" in s
    tl = s.split('class="hbt tlevels"')[1].split("</table>")[0]
    assert "Level 10" in tl and '<b class="num">58%</b>' in tl and "38%" in tl and "500" in tl
    assert ">Players</th>" in tl


def test_no_talent_levels_no_table():
    assert "tlevels" not in section(html(), "skills")


def test_grid_shows_only_levels_with_data():
    s = section(_v12(), "skills")
    grid = s.split('class="hbt-lvgrid"')[1].split("</table>")[0]
    levels = [int(x) for x in re.findall(r'<th scope="col" class="num[^"]*">(\d+)</th>', grid)]
    assert levels == [10]  # fixture only has level 10; no empty columns for levels without data


def test_all_items_default_order_puts_too_few_games_last():
    rows = [item("bt", n=31, dw=4.5), item("br", n=31, dw=4.4), item("bm", n=228, dw=4.5), item("aa", n=500, dw=0.5),
            item("zz", n=500, dw=-2.0)]
    s = section(html(items=rows), "items")
    order = re.findall(r'<tr id="row-(\w+)"', s)
    assert order == ["bm", "aa", "zz", "bt", "br"]  # verdict rows by ΔW, then thin rows by ΔW
    assert "too few games last" in s


def test_vs_cell_mutes_low_sample_enemies_and_reasons_skip_them():
    from herobuild import card
    stats = FakeStats(build())
    row = item("x", vs=True)
    row["context"] = ctx(0.0, 0.0, 0.0)                                  # no "best when behind" reason first
    row["vs"]["best"] = [{"hero": "5", "adj": 1.2, "n": 300, "tier": "solid"},
                         {"hero": "6", "adj": 0.9, "n": 45, "tier": "thin"}]
    cell = tables._vs_cell(stats, row)
    assert cell.count('class="hicon"') == 1 and cell.count('class="hicon thin"') == 1
    assert "few games (45 buys), rough" in cell and "<b>" not in cell     # names escaped
    assert card._reason(stats, row) == "best against Enemy <b>"           # the solid entry only (escaped later)
    row["vs"]["best"] = row["vs"]["best"][1:]                            # only a thin entry: no "best against"
    assert "best against" not in card._reason(stats, row)
    assert tables._vs_cell(stats, {"key": "y"}) == '<span class="sub">–</span>'


def test_situational_caption_says_the_real_order():
    intro = section(html(), "situational")
    assert "best ΔW first" not in intro
    assert "clearly helps first, then not sure yet, clearly hurts and too few games, each by ΔW" in intro
