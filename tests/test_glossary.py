"""Glossary: every term has an anchor, plain links from hero/item/tier/compare pages hit real anchors,
the page is in the sitemap and site search, and no raw data is shipped."""

import re

import pytest

import build_site as bs

TERMS = ["delta-w", "win-rate", "wilson-range", "sample-size", "core-item", "tier", "not-sure-yet"]


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def heroes():
    return [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]


def read(out, path):
    return (out / path.strip("/") / "index.html").read_text(encoding="utf-8")


def anchors(html):
    return set(re.findall(r'href="/glossary/#([a-z-]+)"', html))


def test_every_term_has_an_anchor_and_a_jump_link(out):
    bs.build_glossary()
    page = read(out, "/glossary/")
    for t in TERMS:
        assert f'id="{t}"' in page and f'href="#{t}"' in page
    assert "Not sure yet" in page and "Wilson range" in page and "ΔW" in page
    assert [a for a, _, _ in bs.glossary_terms()] == TERMS


def test_gl_helper_is_a_plain_link():
    assert bs.gl("tier", "tier") == '<a class="gl" href="/glossary/#tier">tier</a>'


def test_hero_item_tier_and_compare_pages_link_to_real_entries(out):
    hs = heroes()
    bs.build_tiers()
    bs.build_compare(hs)
    bs.build_item_compare(hs)
    hero = hs[0]
    bs.build_hero(hero, {}, hs[1:3])
    key = bs.S["overall"][0]["key"]
    bs.build_item(key, bs.item_pages(hs).get(key, []), bs.S["overall"][0], None)
    pages = [f"/heroes/{hero['slug']}/", bs.item_url(key), "/tiers/", "/compare/", "/compare-items/"]
    pairs = bs.compare_pairs(hs)
    if pairs:
        pages.append(bs.compare_path(pairs[0][0], pairs[0][1]))
    for p in pages:
        html = read(out, p)
        found = anchors(html)
        assert found, p
        assert found <= set(TERMS), (p, found)
    assert {"delta-w", "wilson-range"} <= anchors(read(out, f"/heroes/{hero['slug']}/"))
    assert {"tier", "wilson-range"} <= anchors(read(out, "/tiers/"))


def test_search_index_and_footer_list_glossary(out):
    assert ["Glossary", "/glossary/", "Page"] in bs.search_index(heroes())
    bs.page("/x/", "t", "d", "<p>x</p>")
    assert 'href="/glossary/">Glossary</a>' in read(out, "/x/")


def test_full_build_has_glossary_in_sitemap_search_and_a11y_sample(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    bs.main()
    assert f"{bs.BASE}/glossary/</loc>" in (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    assert '["Glossary","/glossary/","Page"]' in (tmp_path / "assets" / "search-index.json").read_text(encoding="utf-8")
    assert "Glossary" in read(tmp_path, "/search/")
    js = (bs.ROOT / "web" / "scripts" / "check-a11y-mobile.mjs").read_text(encoding="utf-8")
    assert '"/glossary/"' in js
    # every glossary link anywhere on the site points at a real anchor, and the page has no raw data
    ids = set(re.findall(r'id="([a-z-]+)"', read(tmp_path, "/glossary/")))
    for f in tmp_path.rglob("index.html"):
        assert anchors(f.read_text(encoding="utf-8")) <= ids, f
    assert not re.search(r"match_id|account_id", read(tmp_path, "/glossary/"))
