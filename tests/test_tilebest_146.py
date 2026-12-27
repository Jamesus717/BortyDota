"""The "Best item +X%" on a /heroes/ tile is the number on the page the tile opens (the hero's default position)."""

import re

import pytest

import build_site as bs
from herobuild import data as hb, tables
from test_herobuild_indexpage import FakeStats, ix

CHIP = r'class="dwchip v-helps".*?<b class="num">([^<]+)</b>'


def landing_best(hero_id, pos):
    """(item key, ΔW) of the top clear 500+ buy row in the items table of that page, None when no row is one."""
    html = tables.parts(bs.HB, hero_id, pos).get("items", ("", ""))[1]
    for key, row in re.findall(r'<tr id="row-([^"]+)">(.*?)</tr>', html, re.S):  # already best first
        chip = re.search(CHIP, row, re.S)
        if chip and int(re.search(r'class="num">([\d,]+)</span></td>', row)[1].replace(",", "")) >= hb.HEADLINE_BUYS:
            return key, chip[1]
    return None


def test_every_tile_shows_the_landing_pages_best_item(tmp_path, monkeypatch):
    if not bs.HB or not bs.hb_has_positions():
        pytest.skip("no 7.42a data")
    monkeypatch.setattr(bs, "OUT", tmp_path)
    bs.build_heroes_pos(bs.hb_mod("indexpage"))
    bs.build_heroes_index([h for h in bs.S["heroes"] if bs.HB.hero(h["id"])])
    page = (tmp_path / "heroes" / "index.html").read_text(encoding="utf-8")
    tiles = dict(re.findall(r'class="hbtile" href="/heroes/([^/"]+)/">(.*?)</a>', page, re.S))
    heroes = [str(h["id"]) for h in bs.HB.index["heroes"] if bs.HB.hero(str(h["id"]))]
    assert heroes and tiles
    for hid in heroes:
        slug = bs.HB.hero_meta(hid)["slug"]
        tile = tiles[slug]
        item = re.search(r'items/([a-z0-9_]+)\.\w+"[^>]*title=.*?' + CHIP, tile, re.S)
        want = landing_best(hid, hb.default_position(bs.HB.hero(hid)))
        assert (item and (item[1], item[2])) == want, slug


class TwoRoles(FakeStats):
    """Hero 1 is mostly pos 1, and pos 1's best item is not the all-roles one."""

    def hero(self, hero_id):
        def block(key, dw):
            return {"wr": 50.0, "items": [{"key": key, "n": 900, "dw5": dw, "lo": 1.0, "hi": 9.0}]}
        if str(hero_id) != "1":
            return None
        return {"positions": {"all": block("bf", 5.0), "1": {**block("bkb", 2.0), "share": 70},
                              "2": {**block("mkb", 3.0), "share": 30}}}


def test_tile_takes_the_default_position_and_names_it():
    tile = ix.hero_grid(TwoRoles(), "all").split("</a>")[0]
    assert "Bkb" in tile and "+2.0%" in tile and "Bf" not in tile
    assert '<span class="sub hbas">as Carry</span>' in tile
    assert "1,000 games · 52.0% win rate" in tile  # games and win rate stay all roles
    assert "hbas" not in ix.hero_grid(TwoRoles(), "1")  # the position lists already say which position


def test_every_tiles_item_and_number_are_on_the_page_it_opens(tmp_path, monkeypatch):
    if not bs.HB or not bs.hb_has_positions():
        pytest.skip("no 7.42a data")
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    mods = bs.hb_modules()
    for h in bs.HB.index["heroes"]:
        hid = str(h["id"])
        if bs.HB.hero(hid):
            meta = {"img": "", **bs.HB.hero_meta(hid), "id": hid}
            bs.build_hero_v2(meta, [meta], mods)
    ix_ = bs.hb_mod("indexpage")
    checked = 0
    for pos in ix_.POS_ORDER:
        for href, tile in re.findall(r'class="hbtile" href="([^"]+)">(.*?)</a>', ix_.hero_grid(bs.HB, pos), re.S):
            item = re.search(r'class="hbitem">(.*?)<span class="hbiname">([^<]+)</span></span>.*?' + CHIP, tile, re.S)
            if not item:
                continue
            page = (tmp_path / href.strip("/") / "index.html").read_text(encoding="utf-8")
            line = re.search(r'<p class="hbtopitem">(.*?)</p>', page, re.S)
            assert line and f"{item[2]}</a>" in line[1] and re.search(CHIP, line[1], re.S)[1] == item[3], href
            assert "counting every buy" in line[1] and "can be higher" in line[1], href
            checked += 1
    assert checked
