"""Hero, role and matchups pages say how old the data is and lead on to a next click."""

import re

import pytest

import build_site as bs

pytestmark = pytest.mark.skipif(not (bs.HB and bs.MATCHUPS), reason="no 7.42a stats or matchups")


@pytest.fixture
def built(tmp_path, monkeypatch):
    """(hero, {path: html}) for one hero with a matchups page and an in-game guide."""
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr(bs, "age_notice", lambda w: '<div class="stale-note">old</div>')
    h = next(x for x in bs.S["heroes"] if bs.HB.hero(x["id"]) and bs.matchups_body(x))
    monkeypatch.setitem(bs.GUIDES, str(h["id"]), {pos for pos, _ in bs.hb.positions(bs.HB.hero(h["id"]))})
    paths = bs.build_hero_v2(h, [h], bs.hb_modules())
    return h, {p: (tmp_path / p.strip("/") / "index.html").read_text(encoding="utf-8") for p in paths}


def test_hero_role_and_matchups_pages_carry_the_data_age_banner(built):
    h, pages = built
    assert f"/heroes/{h['slug']}/matchups/" in pages and any("/pos-" in p for p in pages)
    assert [p for p, page in pages.items() if page.count('class="stale-note"') != 1] == []


def test_matchups_page_has_no_win_rate_explainer_and_ends_back_at_the_build(built):
    h, pages = built
    page = pages[f"/heroes/{h['slug']}/matchups/"]
    assert "Why not win rate?" not in page and "Counter build with" not in page
    assert f'<p class="more"><a href="/heroes/{h["slug"]}/">{bs.e(h["name"])} build and items</a></p>' in page


def test_hero_page_ends_with_its_own_matchups_first(built):
    h, pages = built
    versus = re.search(r'<section[^>]*id="versus">(.*?)</section>', pages[f"/heroes/{h['slug']}/"], re.S)[1]
    assert versus.startswith("<h2>Matchups and compare</h2>")
    links = re.findall(r'<a href="([^"]+)">([^<]*)</a>', versus)
    assert links[0] == (f"/heroes/{h['slug']}/matchups/", f"All {bs.e(h['name'])} matchups")


def test_no_own_matchups_link_when_that_page_is_not_built(monkeypatch):
    h = next(x for x in bs.S["heroes"] if bs.HB.hero(x["id"]) and bs.matchups_body(x))
    monkeypatch.setattr(bs, "MATCHUPS", {})
    assert f"All {bs.e(h['name'])} matchups" not in bs.hero_versus(h)


def test_get_this_build_sits_right_under_the_answer_once(built):
    h, pages = built
    page = pages[f"/heroes/{h['slug']}/"]
    assert page.count('class="btn hbg-get"') == 1
    button = page.index('class="btn hbg-get"')
    assert page.index('<ol class="rail') < button < re.search(r'<h2 id="[^"]*-q">', page).start()  # before the build details
