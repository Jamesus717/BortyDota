"""Hero tier list: tiers come from the 95% range against 50%, thin heroes get no verdict, the attribute filter is plain links."""

import re

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def fake(monkeypatch, entries):
    """entries: {hero_id: [games, win rate]} for the first heroes with data."""
    monkeypatch.setattr(bs, "HB", None)  # hero numbers from these matchup rows, not the export
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {i: {"all": a, "vs": {}} for i, a in entries.items()}})


def hero_ids(n):
    return [h["id"] for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])][:n]


def test_wilson_range_is_sane():
    lo, hi = bs.wilson_pct(500, 1000)
    assert lo < 50 < hi and hi - lo < 7
    assert bs.wilson_pct(0, 0) == (0.0, 100.0)
    lo, hi = bs.wilson_pct(1, 1)
    assert 0 <= lo <= hi <= 100


def test_tiers_follow_the_range_not_the_rank(monkeypatch):
    a, b, c, d, e = hero_ids(5)
    fake(monkeypatch, {a: [5000, 55.0], b: [5000, 45.0], c: [150, 53.0], d: [99, 70.0]})  # e has no data
    tiers = {r["hero"]["id"]: r["tier"] for r in bs.tier_rows()}
    assert tiers[a] == "above" and tiers[b] == "below"
    assert tiers[c] == "avg"            # 53% on 150 games: range still crosses 50
    assert tiers[d] == "thin"           # under the minimum, however high the rate
    assert tiers[e] == "thin"
    row = next(r for r in bs.tier_rows() if r["hero"]["id"] == d)
    assert row["lo"] is None and row["hi"] is None


def test_tier_page_groups_ranges_and_shows_no_verdict_for_thin(out, monkeypatch):
    a, b, c, d = hero_ids(4)
    fake(monkeypatch, {a: [5000, 55.0], b: [5000, 45.0], c: [150, 53.0], d: [60, 80.0]})
    bs.build_tiers()
    page = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    assert "overall win rate (all roles)" in page
    for anchor in ('id="above"', 'id="avg"', 'id="below"', 'id="thin"'):
        assert anchor in page
    assert "Clearly above average" in page and "About average" in page and "Not enough games" in page
    assert "80.0%" not in page          # a 60-game win rate is never shown
    assert re.search(r"5[34]\.\d% to 5[56]\.\d%", page)   # a Wilson range is shown with each win rate
    assert "5,000" in page
    assert 'og:image" content="' in page and (out / "tiers" / "share-card.png").exists()


def test_attribute_filter_is_plain_links_to_static_pages(out, monkeypatch):
    fake(monkeypatch, {i: [500, 51.0] for i in hero_ids(30)})
    bs.build_tiers()
    page = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    for attr, _ in bs.ATTR_PAGES:
        assert f'href="/tiers/{attr}/"' in page
        sub = (out / "tiers" / attr / "index.html").read_text(encoding="utf-8")
        assert 'aria-current="page"' in sub and f'<link rel="canonical" href="{bs.BASE}/tiers/{attr}/">' in sub
    names = {r["hero"]["name"] for r in bs.tier_rows() if bs.ATTR.get(r["hero"]["attr"]) == "strength"}
    sub = (out / "tiers" / "strength" / "index.html").read_text(encoding="utf-8")
    other = next(r["hero"]["name"] for r in bs.tier_rows() if bs.ATTR.get(r["hero"]["attr"]) == "agility")
    assert all(bs.e(n) in sub for n in names if n in page) and f">{bs.e(other)}<" not in sub.split("<main")[1].split("</nav>")[1]


def test_no_raw_data_in_the_page(out, monkeypatch):
    fake(monkeypatch, {i: [500, 51.0] for i in hero_ids(10)})
    bs.build_tiers()
    page = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    assert "match_id" not in page and "<script type=\"application/json\"" not in page


def test_nav_search_sitemap_and_methodology_link_to_tiers(out):
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    assert ["Hero win rates", "/tiers/", "Page", ["tier", "tierlist"]] in bs.search_index(heroes)
    bs.page("/x/", "t", "d", "<p>x</p>")
    assert 'href="/tiers/">Hero win rates</a>' in (out / "x" / "index.html").read_text(encoding="utf-8")
    bs.build_method()
    assert 'href="/tiers/"' in (out / "how-dw-works" / "index.html").read_text(encoding="utf-8")


def test_full_build_has_tiers_pages_in_sitemap_and_a11y_sample(full_site):
    sitemap = (full_site / "sitemap.xml").read_text(encoding="utf-8")
    for path in ("/tiers/", "/tiers/strength/", "/tiers/universal/"):
        assert f"{bs.BASE}{path}</loc>" in sitemap and (full_site / path.strip("/") / "index.html").exists()
    assert '["Hero win rates","/tiers/","Page",["tier","tierlist"]]' in (full_site / "assets" / "search-index.json").read_text(encoding="utf-8")
    js = (bs.ROOT / "web" / "scripts" / "check-a11y-mobile.mjs").read_text(encoding="utf-8")
    assert '"/tiers/"' in js


def test_filter_page_summary_counts_match_its_listed_heroes(out, monkeypatch):
    rates = [[5000, 55.0], [5000, 45.0], [150, 53.0], [60, 80.0]]
    fake(monkeypatch, {i: rates[n % 4] for n, i in enumerate(hero_ids(40))})
    bs.build_tiers()
    for attr, label in bs.ATTR_PAGES:
        page = (out / "tiers" / attr / "index.html").read_text(encoding="utf-8")
        listed = {k: len(re.findall(rf'<tr class="{v}"[ >]', page)) for k, v in (("above", "helps"), ("avg", "unsure"), ("below", "hurts"))}
        thin = int(re.search(r'id="thin"><h2>Not enough games <span class="faint">\((\d+)\)', page).group(1)) if 'id="thin"' in page else 0
        m = re.search(rf"{label} heroes: (\d+) clearly above, (\d+) clearly below, (\d+) about average and (\d+) without", page)
        assert m and "Across all heroes" not in page
        assert tuple(map(int, m.groups())) == (listed["above"], listed["below"], listed["avg"], thin)
    main = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    assert "Across all heroes:" in main


def test_tier_rows_keep_range_and_games_and_jump_links_count(out, monkeypatch):
    a, b, c = hero_ids(3)
    fake(monkeypatch, {a: [5000, 55.0], b: [5000, 45.0], c: [5000, 50.0]})
    bs.build_tiers()
    page = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    assert page.count("table-wrap games tiers-list") == 3
    assert page.count('class="range"') >= 3 and page.count('class="r col-n">5,000<') == 3   # hidden on phones by CSS only
    for anchor, title in (("above", "Clearly above average"), ("avg", "About average"), ("below", "Clearly below average")):
        assert f'<a href="#{anchor}">{title} (1)</a>' in page


def test_name_filter_is_hidden_without_js_and_rows_carry_nicknames(out, monkeypatch):
    fake(monkeypatch, {h: [60, 40] for h in hero_ids(3)})
    bs.build_tiers()
    html = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    assert '<div class="tools" data-tier-search hidden>' in html
    for h in bs.S["heroes"][:3]:
        assert bs.name_attrs(h["name"]) in html


def test_tier_and_matchup_rows_ask_for_the_small_hero_picture(out, monkeypatch):
    a, b = hero_ids(2)
    fake(monkeypatch, {a: [5000, 55.0], b: [5000, 45.0]})
    bs.build_tiers()
    page = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    hero, enemy = (next(h for h in bs.S["heroes"] if h["id"] == i) for i in (a, b))
    assert f'src="{hero["img"]}?sm" alt="" width="44" height="25"' in page

    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {a: {"all": [5000, 50.0], "vs": {b: [500, 70.0, 66.0, 74.0]}}}})
    for part in (bs.matchup_peek_html(hero, "#matchups"), bs.matchup_table(bs.matchup_rows(a), 30)):
        assert f'src="{enemy["img"]}?sm"' in part


def test_tier_page_leads_with_search_filter_and_list(out, monkeypatch):
    a, b = hero_ids(2)
    fake(monkeypatch, {a: [5000, 55.0], b: [5000, 45.0]})
    bs.build_tiers()
    page = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    order = ['class="page-title"', "Each win rate has a 95% likely range.", "data-tier-search",
             'aria-label="Filter by attribute"', 'class="qa"', 'id="above"', "Across all heroes:"]
    assert [page.index(x) for x in order] == sorted(page.index(x) for x in order)
    assert page.index('id="below"') < page.index("How this list works")
    # Both folds shut below 1200px, where they would push the list down.
    assert '<details class="myth-fold tiers-fold" data-wide-open="1200">' in page
    assert '<details class="myth-fold tiers-picks" data-wide-open="1200">' in page
    assert f'</details>{bs.OPEN_WIDE.replace("601px", "1200px")}' in page
    assert "${fold.dataset.wideOpen || 601}px" in (bs.SITE / "static" / "site.js").read_text(encoding="utf-8")


def test_role_tier_page_keeps_the_roles_fold_shut_below_1200px(out, monkeypatch):
    a, b = hero_ids(2)
    fake(monkeypatch, {a: [5000, 55.0], b: [5000, 45.0]})
    bs.build_tiers()
    pages = list((out / "tiers" / "role").glob("*/index.html"))
    assert pages
    for p in pages:
        page = p.read_text(encoding="utf-8")
        # Open in the page (seen without JavaScript), shut by the script right after it on narrower screens.
        assert '<details class="myth-fold tiers-fold" data-wide-open="1200" open>' in page
        assert f"</details>{bs.SHUT_NARROW}" in page
