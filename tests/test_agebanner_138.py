"""Every page with stats says once, in one size, that the data is old."""

import re

import pytest

import build_site as bs

pytestmark = pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")


def test_every_stats_page_type_carries_the_banner_once(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr(bs, "age_notice", lambda w, today=None, threshold=None: '<div class="stale-note">old</div>')
    heroes = [h for h in bs.S["heroes"] if bs.HB.hero(h["id"])]
    bs.build_timings(heroes)
    bs.build_heroes_pos(bs.hb_mod("indexpage"))
    bs.build_pos_tiers()
    bs.build_new_items()
    bs.build_neutral_items()
    bs.build_item_stats()
    bs.build_item_tier_list()
    bs.build_tier_maker()
    bs.build_hero_v2(heroes[0], heroes[1:3], bs.hb_modules())
    row = bs.S["overall"][0]
    bs.build_item(row["key"], bs.item_pages(heroes, "1").get(row["key"], []), row)
    pages = {str(p.relative_to(tmp_path)): p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.html")}
    assert "tier-list/index.html" in pages and any(p.startswith("items/") for p in pages)
    assert [p for p, page in pages.items() if page.count('class="stale-note"') != 1] == []


def test_one_css_rule_sets_the_banner_size():
    css = "".join(f.read_text(encoding="utf-8") for f in (bs.SITE / "static").glob("*.css"))
    sized = [body for sel, body in re.findall(r"([^{}]*\.stale-note[^{}]*)\{([^}]*)\}", css) if "font-size" in body]
    assert len(sized) == 1 and "0.875rem" in sized[0]
