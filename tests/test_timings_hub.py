"""/timings/: every hero's usual buy minutes, the same as on the hero's own timing page."""

import re

import pytest

import build_site as bs


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("timings")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(bs, "OUT", out)
        mp.setattr(bs, "SHARE_IMAGES", False)
        mp.setattr("sys.argv", ["build_site.py"])
        bs.main()
    return out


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
        for name, minute in re.findall(r'<li>([^<]+) <b class="num">([^<]+)</b></li>', row):
            assert cards.get(name) == minute, (href, name)
            checked += 1
        assert "<li>" in row or "Few games" in row
    assert checked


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


def test_hero_page_links_the_tier_lists_that_list_it(site):
    pages = [read(site, href.removesuffix("timing/")) for href, _ in rows(site)]
    links = {x for p in pages for x in re.findall(r'href="(/tiers/[a-z-]+/)">[A-Za-z ]+ tier list</a>', p)}
    assert links
    for href in links:
        assert (site / href.strip("/") / "index.html").exists(), href


def test_a_mixed_role_hero_shows_under_each_of_its_roles_only(site):
    by_slug = {c["slug"]: hid for hid, c in bs.HB.const["heroes"].items()}
    by_slug.update({h["slug"]: h["id"] for h in bs.S["heroes"]})
    mixed = 0
    for href, row in rows(site):
        hero = bs.HB.hero(by_slug[href.split("/")[2]])
        pos = bs.hb.default_position(hero)
        listed = re.search(r'<tr data-v="([^"]*)"', row)[1].split()
        if pos != "all":
            assert listed == [pos], href
            continue
        mixed += 1
        played = [p for p in "12345" if ((hero["positions"].get(p) or {}).get("share") or 0) >= bs.POS_SHARE]
        assert listed == played, href
    assert mixed
