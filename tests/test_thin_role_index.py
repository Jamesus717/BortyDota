"""Role pages with too few games for their own build are noindex and left out of the sitemap."""

import copy
import re

import pytest

import build_site as bs


def build_axe_like(tmp_path, monkeypatch, has_block: bool, games: int):
    """One hero's pages with role 5 either exported (has a block) or only counted in the index.
    Returns (role page HTML, sitemap paths)."""
    h = next(x for x in bs.S["heroes"] if bs.HB.hero(x["id"]))
    hero = copy.deepcopy(bs.HB.hero(h["id"]))
    positions = hero["positions"]
    positions.pop("5", None)
    if has_block:
        positions["5"] = {**copy.deepcopy(positions["all"]), "games": games, "share": 1.0}
    row = {**bs.index_hero(h["id"]), "id": h["id"], "positions": {"5": games}}
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr(bs.HB, "hero", lambda _id: hero)
    monkeypatch.setitem(bs.HB.index, "heroes", [row])
    paths = bs.build_hero_v2(h, [h], bs.hb_modules())
    path = f"/heroes/{h['slug']}/pos-5/"
    return (tmp_path / path.strip("/") / "index.html").read_text(encoding="utf-8"), path, paths


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
@pytest.mark.parametrize("has_block,games,indexed", [
    (False, 1, False),    # thin
    (True, 5000, True),   # enough
    (True, 1, True),      # border: the export gave the role a block, however small
])
def test_only_roles_with_their_own_build_are_indexed(tmp_path, monkeypatch, has_block, games, indexed):
    page, path, sitemap = build_axe_like(tmp_path, monkeypatch, has_block, games)
    assert ("few games so far" in page) is not indexed
    assert ('<meta name="robots" content="noindex,follow">' in page) is not indexed
    assert (path in sitemap) is indexed
    assert re.search(rf'<link rel="canonical" href="[^"]*{path}">', page)


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
def test_a_role_that_gets_enough_games_is_indexed_again_on_the_next_build(tmp_path, monkeypatch):
    before, path, sitemap = build_axe_like(tmp_path, monkeypatch, False, 40)
    assert "noindex" in before and path not in sitemap
    after, path, sitemap = build_axe_like(tmp_path, monkeypatch, True, 5000)  # same folder
    assert "noindex" not in after and path in sitemap


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
@pytest.mark.parametrize("has_block", [False, True])
def test_a_role_page_links_once_to_playing_now_with_its_role(tmp_path, monkeypatch, has_block):
    page, path, _ = build_axe_like(tmp_path, monkeypatch, has_block, 5000)
    slug = path.split("/")[2]
    assert page.count(f'href="/draft/?hero={slug}') == 1
    button = f'href="/draft/?hero={slug}&amp;pos=5">Facing 5 enemies? Build against them</a>'
    assert page.index(button) < re.search(r'<h2 id="[^"]*-q">', page).start()  # before the build details
