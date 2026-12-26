"""Item and matchups pages answer first, with the same numbers as the tables on the same page."""

import html
import re

import pytest

import build_site as bs


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    out = tmp_path_factory.mktemp("dist")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(bs, "OUT", out)
        m.setattr(bs, "SHARE_IMAGES", False)
        bs.main()
    return out


def text(s):
    return html.unescape(re.sub(r"<[^>]*>", "", s))


def split_names(s):
    return re.split(r", | and ", s)


def test_item_line_sits_before_the_first_h2_and_matches_the_tables(dist):
    seen = dict.fromkeys(("minute", "most"), 0)
    for f in (dist / "items").glob("*/index.html"):
        page = f.read_text(encoding="utf-8")
        m = re.search(r'<p class="ifirst">(.*?)</p>', page)
        if not m:
            continue
        assert page.index("</h1>") < m.start() < page.index("<h2"), f
        line = text(m.group(1))
        if said := re.search(r"bought at (\d+) min\.", line):
            seen["minute"] += 1
            assert f"median buy {said[1]}m<" in page, f
        assert "helps when bought" not in line, f  # said once, in "When it has helped" below
        if said := re.search(r"Most buys( of the heroes below)?: (.*?)\.$", line):
            seen["most"] += 1
            names = split_names(said[2])
            assert 1 <= len(names) <= 3, f
            body = page[:m.start()] + page[m.end():]
            assert all(re.search(rf'href="/heroes/[^"]*">(?:<img[^>]*>)?(?:<span>)?{re.escape(html.escape(n))}<', body) for n in names), (f, names)
            if 'id="by-hero"' not in page:  # new item pages have no full hero table
                continue
            assert not said[1], f
            table = page[page.index('id="by-hero"'):]
            rows = {text(n): int(b) for b, n in
                    re.findall(r'data-n="(\d+)".*?<a class="name" href="/heroes/[^"]*">([^<]*)</a>', table, re.S)}
            assert [rows[n] for n in names] == sorted(rows.values(), reverse=True)[:len(names)], f
    if bs.HB:
        assert all(seen.values()), seen


def test_item_without_data_has_no_line():
    class Empty:
        def item_file(self, key):
            return None

    assert bs.hb_mod("itempage").first_line(Empty(), "blink") == ""


def test_matchups_first_line_names_the_worst_table_rows(dist):
    clear = none = 0
    for f in (dist / "heroes").glob("*/matchups/index.html"):
        page = f.read_text(encoding="utf-8")
        h1 = re.search(r"<h1>(.*?)</h1>(.*?)</p>", page, re.S)
        assert h1[1].endswith(" counters and matchups"), f
        line = text(h1[2].split("<a ")[0]).strip()
        worst = re.search(r"<h3>Worst against</h3>\s*<div.*?</table>", page, re.S)
        rows = [text(n) for n in re.findall(r'<a class="name"[^>]*>([^<]*)</a>', worst[0])] if worst else []
        if line.startswith("No hero clearly counters"):
            none += 1
            assert not rows, f
        else:
            clear += 1
            names = split_names(re.match(r"(.*?) counters? ", line)[1])
            assert names == rows[:3], f
    if bs.HB and bs.MATCHUPS:
        assert clear


def test_matchups_link_and_description_promise_items_only_with_a_better_one(dist):
    heroes = {h["slug"]: h for h in bs.S["heroes"]}
    for f in (dist / "heroes").glob("*/matchups/index.html"):
        page = f.read_text(encoding="utf-8")
        better = bool(bs.buy_against(heroes[f.parent.parent.name]["id"])[0]) if bs.DRAFT_VS.get("vs") else False
        desc = re.search(r'name="description" content="([^"]*)"', page)[1]
        assert ("items to buy against" in desc) == better, f
        assert ('<a href="#buy-against" class="mu-jump">What to buy against' in page) == better, f
        if better:
            assert page.index('id="buy-against"') < page.index('id="matchups"'), f


def test_sign_in_line_sits_once_under_the_main_answer(dist):
    """Hero, matchup and tier pages say once what free sign-in gives, after the answer and never above it."""
    hero = next(p for p in sorted((dist / "heroes").glob("*/matchups/index.html"))).parent.parent
    pages = {hero / "index.html": 'class="ans', hero / "matchups" / "index.html": 'class="mu-answer"',
             dist / "tiers" / "index.html": 'class="qa"', dist / "tiers" / "role" / "carry" / "index.html": 'class="qa"'}
    # A position page's main answer is its "Clearly above average" group: a table, or the words saying it is empty.
    pages.update({dist / "tiers" / slug / "index.html":
                  "<table" if any(r["tier"] == "above" for r in bs.pos_tier_rows(pos)) else "No hero is here yet"
                  for pos, slug, _label in bs.POS_TIERS if (dist / "tiers" / slug / "index.html").exists()})
    for path, answer in pages.items():
        page = path.read_text(encoding="utf-8")
        assert page.count('class="faint wayon"') == 1, path
        assert '<a href="/me/">Sign in with Steam</a>: your latest analysed ranked game graded A to F, free.' in page
        assert page.index(answer) < page.index('class="faint wayon"'), path
        line = page[page.index('class="faint wayon"'):].split("</p>")[0]
        founders = '<a class="wayon-fnd" href="/premium/">Founders: up to 20 games</a>'
        assert (founders in line) == (path == hero / "index.html" and bs.founders_cfg()["enabled"]), path


def test_no_sign_in_line_while_the_games_report_is_off(monkeypatch):
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", False)
    assert bs.way_on() == ""


@pytest.mark.parametrize("lo,hi,helps", [(0.5, 2.0, True), (-2.0, -0.5, False), (-1.0, 1.0, False), (None, None, False)])
def test_item_window_is_said_once_for_every_verdict(lo, hi, helps):
    """Clearly helps, clearly hurts, not sure yet and too few buys: only the first gets a timing sentence,
    in "When it has helped" and not also in the line under the heading."""
    item = {"timing": [{"from": 18, "to": 60, "n": 1000, "lo": lo, "hi": hi}]}

    class One:
        def item_file(self, key):
            return item

        def item_heroes(self, key):
            return []

    ip = bs.hb_mod("itempage")
    assert ip.first_line(One(), "black_king_bar") == ""
    assert ('Clearly helps when bought between <b class="num">18 and 60 min</b>.' in ip._best_when(item)) == helps


def test_item_heading_has_the_cost_only_when_the_data_does(monkeypatch):
    monkeypatch.setattr(bs, "HB", None)
    monkeypatch.setitem(bs.S["items"], "x_item", {"cost": 4050})
    assert "4,050 gold" in bs.cost_tag("x_item")
    monkeypatch.setitem(bs.S["items"], "x_item", {"cost": 0})
    assert bs.cost_tag("x_item") == ""
    assert bs.cost_tag("no_such_item") == ""
