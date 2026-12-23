"""Header search: the index holds names and page URLs only, and the no-JS /search/ page lists every hero and item."""

import json

import pytest

import build_site as bs


@pytest.fixture
def built(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    (tmp_path / "assets").mkdir()
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    bs.build_search(heroes)
    return tmp_path, heroes


def test_index_is_names_and_urls_only(built):
    out, heroes = built
    raw = (out / "assets" / "search-index.json").read_text(encoding="utf-8")
    idx = json.loads(raw)
    assert len(idx) == len(heroes) + len(bs.home_pages()) + 6  # + the new hero, the tier list, the two compare pages, counter picks and the glossary
    for row in idx:
        assert len(row) == 3 and all(isinstance(x, str) for x in row)
        assert row[1].startswith(("/heroes/", "/items/", "/tiers/", "/compare/", "/compare-items/", "/counter/", "/glossary/")) and row[1].endswith("/")
        assert row[2] in ("Hero", "Item", "Page")
    assert len(raw) < 60_000


def test_search_page_links_every_hero_and_item_without_js(built):
    out, heroes = built
    page = (out / "search" / "index.html").read_text(encoding="utf-8")
    for h in heroes:
        assert f'href="/heroes/{h["slug"]}/"' in page
    for s in bs.S["overall"]:
        assert f'href="{bs.item_url(s["key"])}"' in page
    assert "noindex" in page


def test_header_box_is_a_labelled_get_form_that_works_without_js(built):
    out, _ = built
    page = (out / "search" / "index.html").read_text(encoding="utf-8")
    assert 'role="search"' in page and 'action="/search/"' in page and 'method="get"' in page
    assert '<label for="hq">' in page and 'name="q"' in page and 'type="submit"' in page


def test_js_handles_keyboard():
    js = (bs.SITE / "static" / "site.js").read_text(encoding="utf-8")
    for key in ("ArrowDown", "ArrowUp", "Escape", "Enter", "search-index.json"):
        assert key in js


def test_search_page_has_its_own_box_in_the_page(built):
    # the header box is in the left sidebar on desktop, so the page can't say "the box at the top"
    out, _ = built
    page = (out / "search" / "index.html").read_text(encoding="utf-8")
    assert "box at the top" not in page
    assert page.count("data-site-search") == 2 and '<label for="page-q">' in page and 'id="page-qres"' in page
