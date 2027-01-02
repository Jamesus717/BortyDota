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
    # one row per hero and item page, then the pages this data builds: no more, no fewer
    pages = [bs.TIERS_PATH, bs.COMPARE_PATH, bs.ICOMPARE_PATH, bs.COUNTER_PATH, bs.GLOSSARY_PATH, "/daily/", "/quiz/"]
    if not bs.new_hero_full():  # else the full hero page is among the heroes
        pages.append(bs.NEW_HERO_PATH)
    if bs.neutral_rows()[0]:
        pages.append(bs.NEUTRAL_PATH)
    if bs.hb_has_positions():
        pages += [bs.pos_tier_path(pos) for pos, _, _ in bs.POS_TIERS]
    if bs.new_items() and bs.hb_mod("itempage"):
        pages.append(bs.NEW_ITEMS_PATH)
    pages += [row[1] for row in bs.item_stats.search_rows(bs.stat_rankings())]
    pages += [bs.icompare_path(a, b) for a, b in bs.NAMED_BUILT]  # named pair pages, when the compare pages were built
    expected = [f"/heroes/{h['slug']}/" for h in heroes] + [bs.item_url(k) for k in bs.home_pages()] + pages
    assert sorted(row[1] for row in idx) == sorted(expected)
    for row in idx:
        assert len(row) in (3, 4) and all(isinstance(x, str) for x in row[:3])
        assert all(isinstance(a, str) for extra in row[3:] for a in extra)
        assert row[1].startswith(("/heroes/", "/items/", "/tiers/", "/compare/", "/compare-items/", "/counter/", "/glossary/", "/daily/", "/quiz/")) and row[1].endswith("/")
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


def test_search_page_says_it_needs_js_above_the_list(built):
    out, _ = built
    page = (out / "search" / "index.html").read_text(encoding="utf-8")
    note = "<noscript><p>Search needs JavaScript."
    assert note in page and page.index(note) < page.index("<div data-search-page>")
    # JS on reads as before; with JS off the hint that promises filtering is hidden, from inside the noscript
    assert '<span id="search-how">Type a name below to jump to it, or press Search to filter this list.</span>' in page
    assert "<style>#search-how { display: none; }</style></noscript>" in page and page.count("#search-how") == 1


def test_header_box_is_a_labelled_get_form_that_works_without_js(built):
    out, _ = built
    page = (out / "search" / "index.html").read_text(encoding="utf-8")
    assert 'role="search"' in page and 'action="/search/"' in page and 'method="get"' in page
    assert '<label for="hq">' in page and 'name="q"' in page and 'type="submit"' in page
    # the submit button is clipped from view, so it stays out of the Tab order (Enter still submits)
    assert '<button type="submit" tabindex="-1">Search</button>' in page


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


def test_aliases_ride_along_and_one_alias_can_mean_two_things(built):
    out, _ = built
    idx = json.loads((out / "assets" / "search-index.json").read_text(encoding="utf-8"))
    aliases = {row[0]: row[3] for row in idx if len(row) == 4}
    assert aliases["Anti-Mage"] == ["am"]
    assert [n for n, a in aliases.items() if "ss" in a] == ["Shadow Shaman", "Storm Spirit"]
    page = (out / "search" / "index.html").read_text(encoding="utf-8")
    assert 'data-name="anti-mage" data-alias="am"' in page


def test_an_alias_with_no_target_fails_the_build(tmp_path, monkeypatch):
    (tmp_path / "search_aliases.json").write_text('{"Black King Bra": ["bkb"]}', encoding="utf-8")
    (tmp_path / "static").mkdir()
    (tmp_path / "static" / "item-tips.json").write_bytes((bs.SITE / "static" / "item-tips.json").read_bytes())
    monkeypatch.setattr(bs, "SITE", tmp_path)
    with pytest.raises(ValueError, match="Black King Bra"):
        bs.search_aliases()


def test_consumables_are_searchable_only_when_they_have_a_page(tmp_path, monkeypatch):
    # the real data has no TP or ward page, so a search row for them would be a dead link
    heroes = bs.S["heroes"]
    pages = bs.home_pages() - {"tpscroll", "ward_observer"}
    monkeypatch.setattr(bs, "home_pages", lambda: pages)
    names = {r[0] for r in bs.search_index(heroes)}
    assert not {"Town Portal Scroll", "Observer Ward"} & names
    monkeypatch.setattr(bs, "home_pages", lambda: pages | {"tpscroll", "ward_observer"})
    rows = {r[0]: r for r in bs.search_index(heroes)}
    assert rows["Town Portal Scroll"][3] == ["tp"] and rows["Observer Ward"][3] == ["obs"]


def test_every_built_stat_page_is_searchable_by_name_and_short_name(full_site):
    idx = json.loads((full_site / "assets" / "search-index.json").read_text(encoding="utf-8"))
    rows = {r[1]: r for r in idx if r[1].startswith(bs.item_stats.PATH)}
    built = {f"/{p.parent.relative_to(full_site).as_posix()}/" for p in (full_site / "items" / "by-stat").rglob("index.html")}
    assert built and set(rows) == built  # every stat page is listed, and no link is dead
    page = (full_site / "search" / "index.html").read_text(encoding="utf-8")
    for slug, s in bs.stat_rankings().items():
        url = f"{bs.item_stats.PATH}{slug}/"
        assert rows[url][:3] == [f"Items by {s['label'].lower()}", url, "Page"]
        assert rows[url][3] == [slug, *bs.item_stats.SHORT.get(slug, [])]
        assert f'href="{url}"' in page
    assert set(bs.item_stats.SHORT) <= {label.lower().replace(" ", "-") for label, _, _ in bs.item_stats.STATS}
    # hero pickers read their own list: heroes only
    home = (full_site / "heroes" / "index.html").read_text(encoding="utf-8")
    picker = home.split('id="hero-index">')[1].split("</script>")[0]
    assert "by-stat" not in picker and "Items by" not in picker


def test_table_rows_carry_the_same_nicknames_as_search():
    stats = {"dw": 1.0, "wr": 50.0, "n": 100}
    assert 'data-alias="bkb"' in bs.row_attrs("Black King Bar", stats, "helps")
    assert 'data-alias="am"' in bs.row_attrs("Anti-Mage", stats, "helps")
    assert "data-alias" not in bs.row_attrs("No Such Item", stats, "helps")


def test_daily_quiz_and_pairs_in_either_order_are_searchable(monkeypatch):
    pair = ({"name": "Black King Bar", "key": "black_king_bar"}, {"name": "Blade Mail", "key": "blade_mail"})
    monkeypatch.setattr(bs, "NAMED_BUILT", [pair])
    rows = {r[0]: r for r in bs.search_index(bs.S["heroes"])}
    assert rows["Daily item question"][1] == "/daily/" and "questionoftheday" in rows["Daily item question"][3]
    assert rows["Dota 2 item quiz"][1] == "/quiz/" and "dota2quiz" in rows["Dota 2 item quiz"][3]
    # either order and short names are site.js's work (tests/search.test.mjs): the pair row carries no aliases
    assert len(rows["Black King Bar vs Blade Mail"]) == 3
