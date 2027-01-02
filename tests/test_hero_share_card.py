"""Link-preview cards for hero build pages: the card says what the page's quick build says."""

import copy
import html
import re

import pytest

import build_site as bs
import share_card
from herobuild import card

pytestmark = pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")

RAIL = re.compile(r'<b>Core \d</b>(?: · ~(\d+) min)?.*?<span class="r-n">(.*?)</span>', re.S)
GAMES = re.compile(r"<dt>Games, [^<]*order</dt><dd[^>]*>([\d,]+) of")


@pytest.fixture
def built(tmp_path, monkeypatch):
    """Cards on but drawn by a stub (no Pillow or fonts needed); pages and card facts are recorded, not written."""
    pages, facts, drawn = {}, {}, []

    def draw(card_facts, scope, site, fonts, target):
        drawn.append(target)
        facts[target.parent.relative_to(tmp_path).as_posix()] = card_facts
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"png")
        return target

    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "CARD_CACHE", tmp_path / "cache")
    monkeypatch.setattr(bs, "SHARE_IMAGES", True)
    monkeypatch.setattr(bs.share_card, "available", lambda fonts: True)
    monkeypatch.setattr(bs.share_card, "render_hero", draw)
    monkeypatch.setattr(bs.share_card, "render_matchups", draw)
    monkeypatch.setattr(bs.share_card, "render_timing", draw)
    monkeypatch.setattr(bs, "page", lambda path, title, desc, body, **kw: pages.update({path: (body, kw)}))
    return pages, facts, drawn


def heroes():
    return [h for h in bs.S["heroes"] if bs.HB.hero(h["id"])]


def build(h):
    bs.build_hero_v2(h, [h], bs.hb_modules())


def build_pages(pages, h):
    """(path, body, page kwargs) of the hero's indexable build pages."""
    return [(p, b, kw) for p, (b, kw) in pages.items()
            if p.startswith(f"/heroes/{h['slug']}/") and '<ol class="rail"' in b and "noindex" not in kw["extra_head"]]


def test_card_items_minutes_and_games_match_the_page(built):
    pages, facts, _ = built
    carded = 0
    for h in heroes():
        build(h)
        for path, body, kw in build_pages(pages, h):
            rail = [(html.unescape(name), int(m) if m else None) for m, name in RAIL.findall(body)]
            if not rail:  # "not enough games": the site card, never another position's build
                assert not kw["image"], path
                continue
            carded += 1
            card = facts[path.strip("/")]
            assert kw["image"] == path + "share-card.png" and (bs.OUT / kw["image"].lstrip("/")).exists()
            assert card["items"] == one_per_item(rail), path
            assert f"{card['games']:,}" == GAMES.search(body).group(1), path
            assert card["name"] == h["name"]
            for name, _m in card["items"]:
                assert name in kw["image_alt"]
            assert card["role"].lower() in kw["image_alt"]
    assert carded


def one_per_item(rail):
    """The page's rail with each item once: its first minute, "Dagon" for several levels, a count for repeat buys."""
    groups = {}
    for name, minute in rail:
        groups.setdefault(re.sub(r" \d$", "", name), []).append((name, minute))
    return [(got[0][0] if len(got) == 1 else f"{got[0][0]} ×{len(got)}" if len({n for n, _ in got}) == 1 else base,
             got[0][1]) for base, got in groups.items()]


def test_levels_of_one_item_take_one_row():
    blink = ("Blink Dagger", 20)
    assert card._one_row_per_item([("Dagon 1", 11), ("Dagon 2", 14), ("Dagon 3", 16)]) == [("Dagon", 11)]
    assert card._one_row_per_item([("Dagon 1", 11), blink, ("Dagon 2", 24)]) == [("Dagon", 11), blink]
    assert card._one_row_per_item([("Aghanim's Scepter", 15), ("Aghanim's Scepter", 23)]) == [("Aghanim's Scepter ×2", 15)]
    two = [("Aghanim's Scepter", 15), ("Aghanim's Blessing", 30)]
    assert card._one_row_per_item(two) == two


def test_thin_role_pages_keep_the_site_card(built, monkeypatch):
    pages, facts, _ = built
    h = heroes()[0]
    hero = copy.deepcopy(bs.HB.hero(h["id"]))  # the mock has no thin role, so make one: pos 5 counted, not exported
    hero["positions"].pop("5", None)
    monkeypatch.setattr(bs.HB, "hero", lambda _id: hero)
    monkeypatch.setitem(bs.HB.index, "heroes", [{**bs.index_hero(h["id"]), "id": h["id"], "positions": {"5": 1}}])
    build(h)
    thin = [(p, kw) for p, (_b, kw) in pages.items() if "noindex" in kw.get("extra_head", "")]
    assert thin
    for path, kw in thin:
        assert not kw.get("image") and path.strip("/") not in facts


def test_no_order_no_card(built, monkeypatch):
    pages, _facts, drawn = built
    monkeypatch.setattr(bs.hb, "best_path", lambda build: None)
    h = heroes()[0]
    build(h)
    assert not pages[f"/heroes/{h['slug']}/"][1]["image"]
    assert not (bs.OUT / "heroes" / h["slug"] / "share-card.png").exists()


def test_unchanged_cards_are_not_redrawn_and_changed_ones_are(built, monkeypatch):
    _pages, _facts, drawn = built
    h = heroes()[0]
    build(h)
    first = len(drawn)
    build(h)
    assert len(drawn) == first
    monkeypatch.setitem(bs.HB.meta, "patch", "9.99")
    build(h)
    assert len(drawn) > first


def test_card_hash_follows_facts_and_scope():
    a = share_card.card_hash("hero", {"games": 1}, "s", "n")
    assert a == share_card.card_hash("hero", {"games": 1}, "s", "n")
    assert a != share_card.card_hash("hero", {"games": 2}, "s", "n")
    assert a != share_card.card_hash("item", {"games": 1}, "s", "n")


def test_no_pillow_means_a_plain_preview(built, monkeypatch):
    monkeypatch.setattr(bs.share_card, "available", lambda fonts: False)
    assert bs.hero_share_image("/heroes/x/", "X", {"role": "Mid", "games": 1, "items": [("Blink", 9)]}) == ("", "")


def test_card_renders_a_small_1200x630_png(tmp_path):
    if not share_card.available(bs.FONTS):
        pytest.skip("needs Pillow and web/node_modules fonts")
    facts = {"name": "Keeper of the Light", "role": "Soft support", "games": 12345,
             "items": [("Eul's Scepter of Divinity", 14), ("Aghanim's Scepter", 24), ("Refresher Orb", None)]}
    png = share_card.render_hero(facts, "patch 7.42a", "DotaWPA", bs.FONTS, tmp_path / "c.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) < 100_000
    assert int.from_bytes(png[16:20], "big") == 1200 and int.from_bytes(png[20:24], "big") == 630


def test_card_says_the_games_are_this_orders_and_the_line_clears_the_role(tmp_path, monkeypatch):
    if not share_card.available(bs.FONTS):
        pytest.skip("needs Pillow and web/node_modules fonts")
    from PIL import ImageDraw
    drawn, real = [], ImageDraw.ImageDraw.text

    def text(self, xy, s, *args, **kw):
        drawn.append((s, self.textlength(s, font=kw["font"]), xy))
        return real(self, xy, s, *args, **kw)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", text)
    name = max((h["name"] for h in bs.S["heroes"]), key=len)
    for role in ("All roles", "Hard support", "Soft support"):
        drawn.clear()
        share_card.render_hero({"name": name, "role": role, "games": 999_999, "items": [("Blink Dagger", 14)]},
                               "patch 7.42a", "BortyDota", bs.FONTS, tmp_path / "c.png")
        _, role_width, (left, y) = next(d for d in drawn if d[0] == role)
        line, width, (right, line_y) = next(d for d in drawn if d[0].startswith("999,999 games"))
        assert line == "999,999 games with this order, patch 7.42a" and line_y == y
        assert right - width >= left + role_width + 24
