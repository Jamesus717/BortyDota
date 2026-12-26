"""/timings/: every hero's usual buy minutes, the same as on the hero's own timing page."""

import re

import pytest

import build_site as bs


@pytest.fixture(scope="module")
def site(full_site):
    return full_site


def read(site, path: str) -> str:
    return (site / path.strip("/") / "index.html").read_text(encoding="utf-8")


def rows(site) -> list[tuple[str, str]]:
    """(hero timing page, the row's html)"""
    return [(re.search(r'href="(/heroes/[^"]+/timing/)"', r)[1], r)
            for r in re.findall(r"<tr data-v=.*?</tr>", read(site, "/timings/"), re.S)]


def test_every_minute_is_the_hero_pages_minute(site):
    table = rows(site)
    assert table
    checked = 0
    for href, row in table:
        page = read(site, href)
        cards = {name: minute for name, minute in re.findall(
            r'<h3>([^<]+)</h3>(?:(?!</header>).)*?median buy (\d+m)', page, re.S)}
        for name, minute in re.findall(r'<li>([^<]+) <b class="num">([^<]+)</b>', row):
            assert cards.get(name) == minute, (href, name)
            checked += 1
        assert "<li>" in row or "Few games" in row
    assert checked


def test_show_all_button_follows_the_table(site):
    """site.js looks for .thub-more next to the [data-tools] box; tests/show_all.test.mjs runs that side."""
    hub, n = read(site, "/timings/"), len(rows(site))
    assert 'data-tools="timing-hub"' in hub
    assert n <= 30 or f'</table><button type="button" class="btn line thub-more">Show all {n} heroes</button>' in hub


def test_every_link_resolves_and_the_hub_is_linked(site):
    hub = read(site, "/timings/")
    for href in set(re.findall(r'href="(/[^"#?]*)', hub)):
        file = site / href.strip("/")
        assert (file if file.suffix else file / "index.html").exists(), href
    back = 'href="/timings/"'
    assert back in read(site, "/items/") and back in read(site, "/")   # the latter is the footer
    for href, _ in rows(site):
        assert "Item timings for every hero" in read(site, href)
    assert len(hub.encode()) < 200_000


def test_in_sitemap(site):
    assert f"<loc>{bs.BASE}/timings/</loc>" in (site / "sitemap.xml").read_text(encoding="utf-8")


def test_each_role_filter_holds_exactly_that_tier_lists_heroes(site):
    """Both directions, all five roles. A tier list's "Not enough games" heroes are on the list, so they are in the
    filter too. A hub row that says "Few games" (no minutes) is still filed under its roles."""
    table = rows(site)
    for pos, slug, label in bs.POS_TIERS:
        page = read(site, f"/tiers/{slug}/")
        thin = page.partition('id="thin"')[2].partition("</ul>")[0]
        listed = set(re.findall(r'class="name" href="/heroes/([^/"]+)/', page)) | set(re.findall(r'href="/heroes/([^/"]+)/', thin))
        hub = {href.split("/")[2] for href, row in table if pos in re.search(r'<tr data-v="([^"]*)"', row)[1].split()}
        assert listed and hub == listed, label


def test_hero_page_links_exactly_its_roles(site):
    paths = {pos: f"/tiers/{slug}/" for pos, slug, _ in bs.POS_TIERS}
    for href, row in rows(site):
        page = read(site, href.removesuffix("timing/"))
        links = re.findall(r'href="(/tiers/[a-z-]+/)">[A-Za-z ]+ tier list</a>', page)
        assert links == [paths[p] for p in re.search(r'<tr data-v="([^"]*)"', row)[1].split()], href
