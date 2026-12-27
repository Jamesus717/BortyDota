"""The /insights/ stories (site/insights.py): rows come from the stats, overlapping ranges and small samples are left out."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "site"))

import insights  # noqa: E402
import share_card  # noqa: E402

ITEMS = {"kaya": {"cost": 2000, "components": []}, "wand": {"cost": 450, "components": []},
         "boots": {"cost": 500, "components": []}, "treads": {"cost": 2000, "components": ["boots"]}}


def row(key, dw, n=1000, half=0.3):
    return {"key": key, "dw5": dw, "lo": dw - half, "hi": dw + half, "n": n}


def block(games, wr, items=()):
    return {"games": games, "wr": wr, "lo": wr - 1, "hi": wr + 1, "items": list(items)}


def heroes(n, first, second):
    return {str(i): {"name": f"Hero {i}", "slug": f"hero-{i}", "img": f"/h{i}.png", "positions": {"1": first, "2": second}}
            for i in range(n)}


def found(hs):
    return {s["slug"]: s for s in insights.stories(hs, ITEMS, str.title)}


def test_rows_carry_the_numbers_from_the_stats():
    got = found(heroes(5, block(4000, 44.0, [row("kaya", 2.0, 900)]), block(1500, 51.0, [row("kaya", -1.5, 700)])))
    assert set(got) == {"best-position", "item-by-position"}
    first = got["best-position"]["rows"][0]
    assert first["marks"] == [("Position 1", 44.0, 43.0, 45.0, 4000), ("Position 2", 51.0, 50.0, 52.0, 1500)]
    assert first["slug"] == "hero-0"
    assert got["item-by-position"]["rows"][0]["marks"] == [("Position 1", 2.0, 1.7, 2.3, 900), ("Position 2", -1.5, -1.8, -1.2, 700)]
    body = insights.body(got["best-position"], "Updated today.", "/grade/")
    assert "4,000 games" in body and 'href="/heroes/hero-0/pos-2/"' in body


@pytest.mark.parametrize("share, pos2", [(30, "/heroes/hero-0/pos-2/"), (70, "/heroes/hero-0/")])
def test_rows_link_to_the_praised_position_and_the_item(share, pos2):
    # pos2 is the base page when position 2 holds 60%+ of games (it is then the hero's default page).
    first = {**block(4000, 44.0, [row("kaya", -1.5)]), "share": 100 - share}
    second = {**block(1500, 51.0, [row("kaya", 2.0)]), "share": share}
    hs = heroes(5, first, second)
    got = {s["slug"]: s["rows"][0] for s in insights.stories(hs, ITEMS, str.title, {"kaya"})}
    assert got["best-position"]["href"] == pos2
    assert got["item-by-position"]["href"] == pos2
    assert got["most-bought-item"]["item_href"] == "/items/kaya/"
    for story in insights.stories(hs, ITEMS, str.title, {"kaya"}):
        body = insights.body(story, "Updated today.", "/grade/")
        assert f'href="{story["rows"][0]["href"]}"' in body and 'href="/heroes/">Find your hero' in body
        assert ('<a class="ins-item" href="/items/kaya/">Kaya</a>' in body) == bool(story["rows"][0]["item"])
    assert "ins-item\" href" not in insights.row_list(insights.stories(hs, ITEMS, str.title)[-1])   # no page, no link


def test_every_row_link_is_a_built_page(monkeypatch, tmp_path):
    """On the tracked stats: each hero link is a page the hero build writes, for the row's position."""
    import build_site as bs
    found = bs.stories()
    if not found:
        pytest.skip("no 7.42a stats, or too few rows for a story")
    monkeypatch.setattr(bs, "page", lambda *a, **k: None)
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    listed = [h for h in bs.S["heroes"] if bs.HB.hero(h["id"])]
    mods = bs.hb_modules()
    built = {}
    items = {bs.item_url(k) for k in bs.home_pages()}
    for story in found:
        for r in story["rows"]:
            if r["id"] not in built:
                h = next(h for h in listed if h["id"] == r["id"])
                built[r["id"]] = set(bs.build_hero_v2(h, listed[:8], mods))
            pos = r["marks"][story["slug"] == "best-position"][0].split()[-1]
            default = bs.hb.default_position(bs.HB.hero(r["id"]))
            want = f"/heroes/{r['slug']}/" + ("" if pos == default else f"pos-{pos}/")
            assert r["href"] == want and want in built[r["id"]]
            if r["item_href"]:
                assert r["item_href"] in items


def test_overlapping_ranges_are_left_out():
    assert insights.position_rows(heroes(6, block(4000, 48.0), block(1500, 49.5))) == []
    assert insights.split_rows(heroes(6, block(4000, 48, [row("kaya", 0.5, half=1)]), block(900, 48, [row("kaya", -0.1, half=1)]))) == []


def test_minimum_sample():
    assert insights.position_rows(heroes(6, block(4000, 44.0), block(499, 55.0))) == []
    hs = heroes(6, block(4000, 48, [row("kaya", 2.0)]), block(900, 48, [row("kaya", -1.5, n=499)]))
    assert insights.split_rows(hs) == []


def test_most_bought_is_a_big_item_and_clearly_below_zero():
    items = [row("wand", -5, 9000), row("treads", -5, 8000), row("kaya", -1.0, 800)]
    rows, up, seen = insights.bought_rows(heroes(6, block(4000, 48, items), block(100, 48)), ITEMS)
    assert [r["item"] for r in rows] == ["kaya"] * 6 and (up, seen) == (0, 6)
    rows, _, _ = insights.bought_rows(heroes(6, block(4000, 48, [row("kaya", -0.2)]), block(100, 48)), ITEMS)
    assert rows == []   # range crosses zero


def test_too_few_rows_means_no_page_and_no_link():
    got = insights.stories(heroes(insights.MIN_ROWS - 1, block(4000, 44.0), block(1500, 51.0)), ITEMS, str.title)
    assert got == [] and insights.home_row(got) == "" and insights.hero_line(got, "0") == ""


def test_hero_line_only_for_listed_heroes():
    got = insights.stories(heroes(5, block(4000, 44.0), block(1500, 51.0)), ITEMS, str.title)
    assert "/insights/best-position/" in insights.hero_line(got, "0")
    assert insights.hero_line(got, "99") == ""


def test_hub_and_home_show_the_same_short_answer():
    got = insights.stories(heroes(5, block(4000, 44.0, [row("kaya", 2.0)]), block(1500, 51.0, [row("kaya", -1.5)])),
                           {**ITEMS, "kaya": {**ITEMS["kaya"], "img": "/kaya.png"}}, str.title)
    hub, home = insights.index_body(got), insights.home_row(got)
    for story in got:
        assert story["answer"].startswith(story["short"])
        assert story["short"] in hub and story["short"] in home and story["big"] in hub
    assert 'src="/h0.png"' in hub and 'src="/kaya.png"' in hub
    assert 'href="/grade/">Grade your game</a>' in insights.body(got[0], "Updated today.", "/grade/")


def test_story_card_file(tmp_path):
    fonts = Path(__file__).resolve().parent.parent / "web" / "node_modules"
    if not share_card.available(fonts):
        pytest.skip("needs Pillow and the site fonts")
    out = share_card.cached("story", {"question": "A long question " * 8, "big": "+7.0 points", "caption": "Some hero " * 20},
                            "Patch 7.42a", "BortyDota", fonts, tmp_path / "c.png", tmp_path / "cache")
    assert share_card.Image.open(out).size == (share_card.W, share_card.H)
