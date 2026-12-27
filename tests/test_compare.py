"""Hero compare: Wilson ranges, no verdict on thin heroes, head-to-head only with enough games, works without JS."""

import json
import re
from pathlib import Path

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def hero_list(n):
    return [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])][:n]


def fake(monkeypatch, heroes, all_rows, vs):
    """all_rows: [games, win rate] per hero; vs: {(i, j): [games, wr, lo, hi]} meaning hero i against hero j."""
    m = {h["id"]: {"all": all_rows[i], "vs": {}} for i, h in enumerate(heroes)}
    for (i, j), row in vs.items():
        m[heroes[i]["id"]]["vs"][heroes[j]["id"]] = row
    monkeypatch.setattr(bs, "HB", None)  # hero numbers from these matchup rows, not the export
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": m})


def test_facts_have_wilson_range_and_thin_hero_has_none(monkeypatch):
    a, b = hero_list(2)
    fake(monkeypatch, [a, b], [[5000, 55.0], [60, 90.0]], {})
    fa, fb = bs.compare_facts(a), bs.compare_facts(b)
    assert fa["lo"] < 55.0 < fa["hi"] and fa["hi"] - fa["lo"] < 3
    assert fb["wr"] is None and fb["lo"] is None          # under the minimum: no rate, no range
    assert len(fa["items"]) <= bs.COMPARE_ITEMS


def test_head_to_head_needs_enough_games(monkeypatch):
    a, b, c = hero_list(3)
    fake(monkeypatch, [a, b, c], [[5000, 50.0]] * 3, {(0, 1): [300, 54.0, 48.0, 60.0], (0, 2): [40, 80.0, 60.0, 95.0]})
    assert bs.compare_h2h(a, b)["n"] == 300
    assert bs.compare_h2h(a, c) is None
    assert bs.compare_h2h(b, a) is None                   # b has no row of its own


def test_verdict_only_when_ranges_separate(monkeypatch):
    a, b, c = hero_list(3)
    fake(monkeypatch, [a, b, c], [[20000, 55.0], [20000, 45.0], [150, 53.0]], {})
    fa, fb, fc = (bs.compare_facts(x) for x in (a, b, c))
    assert "real difference" in bs.compare_verdict(fa, fb)
    assert "overlap" in bs.compare_verdict(fa, fc)


def test_pairs_are_unique_and_capped(monkeypatch):
    hs = hero_list(6)
    vs = {(i, j): [200 + i + j, 50.0, 45.0, 55.0] for i in range(6) for j in range(6) if i != j}
    fake(monkeypatch, hs, [[5000, 50.0]] * 6, vs)
    monkeypatch.setattr(bs, "COMPARE_PAIRS", 5)
    pairs = bs.compare_pairs(hs)
    assert len(pairs) == 5 and len({(a["id"], b["id"]) for a, b, _ in pairs}) == 5
    assert all(a["slug"] < b["slug"] for a, b, _ in pairs)


def test_pages_work_without_js_and_ship_aggregates_only(out, monkeypatch):
    hs = hero_list(4)
    vs = {(0, 1): [300, 54.0, 48.0, 60.0], (1, 0): [300, 46.0, 40.0, 52.0], (2, 3): [200, 50.0, 43.0, 57.0]}
    fake(monkeypatch, hs, [[5000, 52.0], [5000, 48.0], [5000, 50.0], [50, 70.0]], vs)
    paths = bs.build_compare(hs)
    assert paths[0] == "/compare/" and len(paths) == 3
    hub = (out / "compare" / "index.html").read_text(encoding="utf-8")
    assert "plain-list" not in hub and '<ul class="hrows names">' in hub
    for p in paths[1:]:
        assert f'href="{p}"' in hub                        # plain links, no JS needed
        assert (out / p.strip("/") / "index.html").exists()
    for h in hs:
        assert f'href="/heroes/{h["slug"]}/"' in hub       # plain list of every hero
    assert hub.count('<details class="cfold" data-wide-open><summary><h2>') == 2   # long lists fold on phones, links stay
    pair = (out / paths[1].strip("/") / "index.html").read_text(encoding="utf-8")
    assert "95% range" in pair and "Games" in pair and "Most-bought core items" in pair and "Head to head" in pair
    data = json.loads((out / "assets" / "compare-data.json").read_text(encoding="utf-8"))
    assert set(data) == {"min", "heroes", "h2h"} and not re.search(r"match_id|steam|account", json.dumps(data))
    assert data["heroes"][hs[3]["id"]][3] is None          # thin hero: no win rate shipped
    pick = json.loads((out / "assets" / "compare-pick-data.json").read_text(encoding="utf-8"))   # the picker draws the pair page from this
    assert pick["heroes"][hs[3]["id"]][1] is None and "<img " in pick["heroes"][hs[3]["id"]][0]
    assert not re.search(r"match_id|account_id|steam_?id", json.dumps(pick))


def test_nav_search_sitemap_and_a11y_sample_include_compare(full_site):
    sitemap = (full_site / "sitemap.xml").read_text(encoding="utf-8")
    assert f"{bs.BASE}/compare/</loc>" in sitemap and len(re.findall(r"/compare/[a-z0-9_-]+-vs-[a-z0-9_-]+/</loc>", sitemap)) >= 1
    assert '["Compare heroes","/compare/","Page"]' in (full_site / "assets" / "search-index.json").read_text(encoding="utf-8")
    assert 'href="/compare/">Compare heroes</a>' in (full_site / "index.html").read_text(encoding="utf-8")  # footer (main nav has 4 tabs)
    js = (bs.ROOT / "web" / "scripts" / "check-a11y-mobile.mjs").read_text(encoding="utf-8")
    assert '"/compare/"' in js


def test_article_before_names():
    assert [bs.article(w) for w in ("offlane", "Axe", "Aghanim's", "Invoker", "mid", "Pudge")] == ["an", "an", "an", "an", "a", "a"]


def test_matchups_link_only_built_compare_pages(out, monkeypatch):
    a, b, c = hero_list(3)
    fake(monkeypatch, [a, b, c], [[5000, 55.0], [5000, 45.0], [5000, 50.0]], {(0, 1): [900, 52.0, 48.7, 55.3], (1, 0): [900, 48.0, 44.7, 51.3]})
    monkeypatch.setattr(bs, "COMPARE_LINKS", {})
    paths = bs.build_compare([a, b, c])
    for h, other in ((a, b), (b, a)):
        links = re.findall(r'href="(/compare/[^"]+)"', bs.matchups_body(h))
        assert links and set(links) <= set(paths) and all((out / p.strip("/") / "index.html").exists() for p in links)
        assert f'>{bs.e(other["name"])}</a>' in bs.compare_links(h)
    assert bs.compare_links(c) == ""          # no pair page: no empty box


def test_hero_page_links_hardest_enemies_pages_that_exist(monkeypatch):
    a, b, c, d = hero_list(4)
    fake(monkeypatch, [a, b, c, d], [[5000, 50.0]] * 4,
         {(0, 1): [900, 55.0, 51.7, 58.3], (0, 2): [900, 40.0, 36.8, 43.2], (0, 3): [900, 45.0, 41.8, 48.2]})
    monkeypatch.setattr(bs, "COMPARE_LINKS", {a["id"]: [(b["name"], "/compare/a-vs-b/")]})
    monkeypatch.setattr(bs, "hero_matchups_href", lambda h: f"/heroes/{h['slug']}/matchups/")
    html = bs.hero_versus(a)
    # its own matchups page, the pair page, then the worst enemies' matchups pages, hardest first
    assert re.findall(r'href="([^"]+)"', html) == [f"/heroes/{a['slug']}/matchups/", "/compare/a-vs-b/", f"/heroes/{c['slug']}/matchups/", f"/heroes/{d['slug']}/matchups/"]
    monkeypatch.setattr(bs, "hero_matchups_href", lambda h: f"/heroes/{h['slug']}/#matchups")   # no matchups pages
    assert re.findall(r'href="([^"]+)"', bs.hero_versus(a)) == ["/compare/a-vs-b/"]
    assert bs.hero_versus(b) == ""


def test_hidden_picker_only_takes_space_when_scripts_run():
    """The picker needs JavaScript, so CSS may only override [hidden] inside a scripting query."""
    css = (Path(__file__).resolve().parents[1] / "site/static/site.css").read_text(encoding="utf-8")
    rules = [line for line in css.splitlines() if "form[data-compare][hidden]" in line]
    assert rules
    assert all("(scripting: enabled)" in line for line in rules)


def test_head_to_head_and_overall_lines_say_which_is_which(monkeypatch):
    a, b = hero_list(2)
    fake(monkeypatch, [a, b], [[20000, 55.0], [20000, 45.0]], {(0, 1): [115, 47.0, 38.1, 56.0]})
    html = bs.compare_answer(bs.compare_facts(a), bs.compare_facts(b))
    assert '<p class="qa-vs">Head to head: ' in html and "Not sure yet" in html
    assert "<strong>Overall, against all opponents: " in html
    assert 'vs.prepend("Head to head: ")' in (bs.SITE / "static" / "compare.js").read_text()   # the picker says the same


def test_picker_is_a_versus_screen_starting_on_the_most_played_pair(out, monkeypatch):
    a, b, c = hero_list(3)
    fake(monkeypatch, [a, b, c], [[5000, 50.0]] * 3,
         {(1, 2): [900, 52.0, 48.7, 55.3], (2, 1): [900, 48.0, 44.7, 51.3], (0, 1): [200, 50.0, 43.1, 56.9]})
    bs.build_compare([a, b, c])
    html = (out / "compare" / "index.html").read_text(encoding="utf-8")
    first, second = sorted((b, c), key=lambda h: h["slug"])
    assert re.findall(r'<option value="(\w+)"[^>]* selected>', html) == [first["id"], second["id"]]
    assert re.findall(r'<p class="vs-name" aria-hidden="true">([^<]*)</p>', html) == [bs.e(first["name"]), bs.e(second["name"])]
    assert html.count(f'data-img="{bs.e(a["img"])}"') == 2 and html.count('width="256" height="144"') == 2
    assert '<span class="hpair">' in html.split('class="qa-list">')[1].split("</ol>")[0]
    assert "With JavaScript on" not in html and "Game counts are head to head." in html
