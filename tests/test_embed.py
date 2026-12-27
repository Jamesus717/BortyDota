"""Embed cards: tiny, noindex, no raw match data, link back safely, not in the sitemap, iframe code on hero pages."""

import re

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def heroes(n):
    return [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])][:n]


def fake(monkeypatch, hs, rows):
    monkeypatch.setattr(bs, "HB", None)  # hero numbers from these matchup rows, not the export
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {h["id"]: {"all": rows[i], "vs": {}} for i, h in enumerate(hs)}})


def test_facts_have_range_games_item_patch(monkeypatch):
    (h,) = heroes(1)
    fake(monkeypatch, [h], [[5000, 55.0]])
    f = bs.embed_facts(h)
    assert f["lo"] < 55.0 < f["hi"] and f["n"] == 5000 and f["patch"] == bs.S["scope"]["patch"]


def test_thin_hero_shows_no_rate(monkeypatch):
    (h,) = heroes(1)
    fake(monkeypatch, [h], [[10, 90.0]])
    doc = bs.embed_html(bs.embed_facts(h))
    assert "Too few games" in doc and "90.0%" not in doc


def test_no_matchup_row_means_no_card(monkeypatch):
    (h,) = heroes(1)
    monkeypatch.setattr(bs, "HB", None)
    monkeypatch.setattr(bs, "MATCHUPS", {})
    assert bs.embed_facts(h) is None and bs.embed_block(h) == ""


def test_page_is_noindex_small_and_links_back_safely(monkeypatch):
    (h,) = heroes(1)
    fake(monkeypatch, [h], [[5000, 55.0]])
    doc = bs.embed_html(bs.embed_facts(h))
    assert 'name="robots" content="noindex"' in doc
    assert len(doc.encode()) < bs.EMBED_MAX_BYTES
    assert "<script" not in doc and "<link" not in doc
    m = re.search(r'<a href="([^"]+)" target="_blank" rel="noopener">via ', doc)
    assert m and m.group(1) == f"{bs.BASE}/heroes/{h['slug']}/"


def test_iframe_code_is_escaped_in_pre(monkeypatch):
    (h,) = heroes(1)
    fake(monkeypatch, [h], [[5000, 55.0]])
    import html
    block = bs.embed_block(h)
    code = html.unescape(block)
    assert "<pre" in block and "&lt;iframe" in block and "<iframe" not in block
    assert f"{bs.BASE}/embed/hero/{h['slug']}/" in code and 'width="320"' in code and 'height="180"' in code


def test_build_writes_pages_and_skips_sitemap(out, monkeypatch):
    hs = heroes(3)
    fake(monkeypatch, hs, [[5000, 55.0]] * 3)
    assert bs.build_embeds(hs) == 3
    for h in hs:
        assert (out / "embed" / "hero" / h["slug"] / "index.html").exists()
    bs.build_extras(["/"])
    assert "/embed/" not in (out / "sitemap.xml").read_text(encoding="utf-8")
    assert "X-Robots-Tag: noindex" in (out / "_headers").read_text(encoding="utf-8")


def test_stratz_credit_on_embed_and_site_footer(monkeypatch, out):
    (h,) = heroes(1)
    fake(monkeypatch, [h], [[5000, 55.0]])
    assert "Powered by STRATZ" in bs.embed_html(bs.embed_facts(h))
    bs.page("/credit-test/", "t", "d", "<p>x</p>")
    footer = (out / "credit-test" / "index.html").read_text(encoding="utf-8").split("<footer")[1]
    assert 'Powered by <a href="https://stratz.com/"' in footer and "https://www.opendota.com/" in footer


def test_snippet_has_brand_credit_link_and_escapes_names(monkeypatch):
    (h,) = heroes(1)
    fake(monkeypatch, [h], [[5000, 55.0]])
    code = bs.embed_code({**bs.embed_facts(h), "name": 'A"<b'})
    assert f'<p>Stats from <a href="{bs.BASE}/heroes/{h["slug"]}/">{bs.NAME}</a></p>' in code
    assert "max-width:100%" in code and 'title="A&quot;&lt;b win rate' in code


def test_card_names_the_item_as_most_bought(monkeypatch):
    (h,) = heroes(1)
    fake(monkeypatch, [h], [[5000, 55.0]])
    doc = bs.embed_html({**bs.embed_facts(h), "item": "Blink Dagger"})
    assert "Most-bought core item: Blink Dagger" in doc and "Top core item" not in doc
