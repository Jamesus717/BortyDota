"""Matchups titles name items only when the page shows one that did better; the founder link sits above the menu."""

import html
import re

import pytest

import build_site as bs

pytestmark = pytest.mark.skipif(not (bs.HB and bs.MATCHUPS), reason="no 7.42a stats or matchups")


@pytest.mark.parametrize("better", [False, True])
def test_matchups_title_names_items_only_with_a_better_item(tmp_path, monkeypatch, better):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr(bs, "DRAFT_VS", {"vs": {"x": {}}, "items": {"x": ["X Item", "", 100]}})
    rows = [("x", 30 if better else -30, 2000)]
    monkeypatch.setattr(bs, "buy_against", lambda hero_id: (rows, []) if better else ([], rows))
    h = max((x for x in bs.S["heroes"] if bs.HB.hero(x["id"]) and bs.matchups_body(x)), key=lambda x: len(x["name"]))
    bs.build_hero_v2(h, [h], bs.hb_modules())
    page = (tmp_path / "heroes" / h["slug"] / "matchups" / "index.html").read_text(encoding="utf-8")
    title = html.unescape(re.search(r"<title>(.*?)</title>", page)[1])
    desc = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', page)[1])
    assert len(title) <= 60 and len(desc) <= 155
    if better:
        assert title.startswith(f"{h['name']} Dota 2 counters and items to buy") and "items to buy" in desc
    else:
        assert title.startswith(f"{h['name']} Dota 2 counters") and "item" not in title + desc
    # the founder link: once above the menu links (desktop), once in the foot (phones)
    first, nav, foot = page.index("data-nav-prem"), page.index('<nav aria-label="Main">'), page.index('class="side-foot"')
    assert first < nav and page.rindex("data-nav-prem") > foot and page.count("data-nav-prem") == 2
    css = (bs.SITE / "static" / "site.css").read_text(encoding="utf-8")
    assert "@media (min-width: 1024px) { .side-foot .prem { display: none; } }" in css
    assert "@media (max-width: 1023px) { .side-panel > .prem { display: none; } }" in css
