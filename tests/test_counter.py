"""Counter picks (B50): the combining rule, thin data, no-JS list, sitemap, search, no raw data."""

import json
import re

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def fake(vs, overall=None):
    """vs: {hero: {enemy: [games, wr, lo, hi]}}; overall win rate 50 with 5000 games unless given."""
    ids = set(vs) | {e for v in vs.values() for e in v}
    return {"hero": {h: {"all": (overall or {}).get(h, [5000, 50.0]), "vs": vs.get(h, {})} for h in ids}}


def test_edges_are_averaged_and_range_is_averaged(monkeypatch):
    m = fake({"a": {"x": [300, 56.0, 52.0, 60.0], "y": [200, 54.0, 50.0, 58.0]}})
    r = bs.counter_scores(["x", "y"], m, 100)[0]
    assert r["id"] == "a" and r["edge"] == 5.0 and r["lo"] == 1.0 and r["hi"] == 9.0 and r["k"] == 2
    assert r["v"] == "helps"


def test_range_across_zero_is_not_sure_yet():
    m = fake({"a": {"x": [300, 53.0, 47.0, 59.0]}})
    assert bs.counter_scores(["x"], m, 100)[0]["v"] == "unsure"


def test_thin_pairs_are_ignored_and_half_the_picks_are_needed():
    m = fake({"a": {"x": [99, 70.0, 60.0, 80.0]}, "b": {"x": [300, 55.0, 51.0, 59.0]}, "c": {"x": [300, 55.0, 51.0, 59.0], "y": [300, 55.0, 51.0, 59.0]}})
    assert [r["id"] for r in bs.counter_scores(["x"], m, 100)] == ["b", "c"]       # a: 99 games, no data
    assert [r["id"] for r in bs.counter_scores(["x", "y", "z", "w", "v"], m, 100)] == []  # best covers 2 of 5, under half
    assert [r["id"] for r in bs.counter_scores(["x", "y"], m, 100)] == ["b", "c"]  # 1 of 2 is half


def test_picked_enemies_are_never_suggested_and_duplicates_and_extras_are_capped():
    m = fake({"a": {"x": [300, 55.0, 51.0, 59.0]}, "x": {"a": [300, 60.0, 56.0, 64.0]}})
    assert [r["id"] for r in bs.counter_scores(["x", "x"], m, 100)] == ["a"]
    assert bs.counter_scores([], m, 100) == []


def test_thin_overall_hero_is_skipped():
    m = fake({"a": {"x": [300, 55.0, 51.0, 59.0]}}, {"a": [50, 50.0]})
    assert bs.counter_scores(["x"], m, 100) == []


def test_page_without_js_lists_every_hero_with_matchup_links(out):
    hs = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    assert bs.build_counter(hs) == ["/counter/"]
    html = (out / "counter" / "index.html").read_text(encoding="utf-8")
    assert 'id="q-enemy"' in html and f"0 of {bs.COUNTER_MAX}<" in html and "data-counter hidden" in html
    assert f'href="{bs.hero_matchups_href(hs[0])}"' in html
    rows = html.split('<ul class="hrows names" data-hero-list>')[1].split("</ul>")[0]
    assert rows.count('alt="" width="44" height="25" loading="lazy"') == rows.count("<li>") == len(hs)
    for slug in ("wilson-range", "win-rate", "sample-size", "not-sure-yet"):
        assert f'href="/glossary/#{slug}"' in html
    assert "average" in html and f"{bs.MIN}+" in html


def test_skipped_without_matchups(out, monkeypatch):
    monkeypatch.setattr(bs, "MATCHUPS", {})
    assert bs.build_counter([]) == []


def test_full_build_has_sitemap_search_a11y_and_no_new_data_file(full_site):
    assert f"{bs.BASE}/counter/</loc>" in (full_site / "sitemap.xml").read_text(encoding="utf-8")
    assert '["Counter heroes","/counter/","Page"]' in (full_site / "assets" / "search-index.json").read_text(encoding="utf-8")
    assert not (full_site / "assets" / "counter-data.json").exists()   # reuses compare-data.json
    assert "match_id" not in (full_site / "assets" / "compare-data.json").read_text(encoding="utf-8")
    assert '"/counter/"' in (bs.ROOT / "web" / "scripts" / "check-a11y-mobile.mjs").read_text(encoding="utf-8")
    assert "data-counter" in (bs.ROOT / "site" / "static" / "counter.js").read_text(encoding="utf-8")
    json.loads((full_site / "assets" / "compare-data.json").read_text(encoding="utf-8"))


def test_compare_and_counter_scripts_load_only_on_their_pages(full_site):
    seen = set()
    for f in full_site.rglob("*.html"):
        html = f.read_text(encoding="utf-8")
        for name in ("compare", "counter"):
            has = bool(re.search(rf"<form\b[^>]*\sdata-{name}[\s>]", html))
            assert (f"/assets/{name}.js" in html) == has, (f, name)
            if has:
                assert html.index("/assets/site.js") < html.index(f"/assets/{name}.js")
                assert (full_site / "assets" / f"{name}.js").exists()
                seen.add(name)
    assert seen == {"compare", "counter"}
