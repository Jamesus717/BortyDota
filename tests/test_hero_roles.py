"""Hero roles: the committed OpenDota role file covers every hero in the data, unknown heroes are handled,
and the role filters are plain links to static pages."""

import json

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def data_heroes():
    return [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]


def test_roles_file_has_source_and_date():
    raw = json.loads(bs.ROLES_PATH.read_text(encoding="utf-8"))
    assert "OpenDota" in raw["_source"] and "2026-" in raw["_source"]
    assert set(raw) == {"_source", "roles", "heroes"}   # names and roles only, no match data


def test_every_hero_in_the_data_has_roles_from_the_known_list():
    missing = [h["name"] for h in data_heroes() if not bs.hero_roles(h["id"])]
    assert not missing, f"no roles for {missing}"
    for h in data_heroes():
        assert set(bs.hero_roles(h["id"])) <= set(bs.HERO_ROLES["roles"])


def test_unknown_hero_has_no_roles_and_no_crash():
    assert bs.hero_roles("999999") == []
    assert bs.hero_roles(None) == []
    assert bs.hero_role_links([]) == ""
    assert "<a" not in bs.hero_role_links(["Made Up"])   # an unlisted role is text, not a dead link


def test_role_slug():
    assert bs.role_slug("Carry") == "carry" and bs.role_slug("Dark Seer") == "dark-seer"


def test_hero_page_shows_roles_as_links(out):
    h = data_heroes()[0]
    meta = {}
    bs.build_hero(h, meta, [h])
    page = (out / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")
    first = bs.hero_roles(h["id"])[0]
    assert f'href="/heroes/role/{bs.role_slug(first)}/">{first}</a>' in page


def test_hero_list_role_pages_filter_without_js(out):
    heroes = data_heroes()
    bs.build_heroes_index(heroes)
    roles = bs.site_roles(heroes)
    assert roles
    idx = (out / "heroes" / "index.html").read_text(encoding="utf-8")
    for r in roles:
        assert f'href="/heroes/role/{bs.role_slug(r)}/"' in idx
        page = (out / "heroes" / "role" / bs.role_slug(r) / "index.html").read_text(encoding="utf-8")
        want = [h for h in heroes if r in bs.hero_roles(h["id"])]
        assert page.count('class="tile"') == len(want)
        assert 'aria-current="page">' + r in page


def test_tier_role_pages_only_list_heroes_with_that_role(out, monkeypatch):
    ids = [h["id"] for h in data_heroes()]
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {i: {"all": [500, 51.0], "vs": {}} for i in ids}})
    bs.build_tiers()
    page = (out / "tiers" / "role" / "support" / "index.html").read_text(encoding="utf-8")
    assert "Support Dota 2 hero tier list" in page
    for h in data_heroes():
        has = f'href="/heroes/{h["slug"]}/"' in page
        assert has == ("Support" in bs.hero_roles(h["id"]))
    assert "Heroes tagged Support. Win rates and games cover all their games in any role" in page
    assert 'content="Dota 2 heroes tagged Support, ranked by win rate across all roles, with 95% ranges' in page
    main = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    assert 'href="/tiers/role/support/"' in main and 'aria-label="Filter by role"' in main


def test_role_items_pool_only_role_heroes_and_respect_min_games():
    role = bs.site_roles(data_heroes())[0]
    rows = bs.pool_role_items(role)
    assert rows
    assert all(r["n"] >= bs.MIN and r["lo"] <= r["dw"] <= r["hi"] and r["wlo"] <= r["wr"] <= r["whi"] for r in rows)
    assert rows == sorted(rows, key=lambda r: (-r["dw"], r["key"]))
    assert bs.pool_role_items("Made Up") == []


def test_role_items_pool_rows_thin_is_dropped():
    assert bs.pool_rows([]) is None
    assert bs.pool_rows([{"n": bs.MIN - 1, "dw": 1, "lo": 0, "hi": 2, "wr": 50}]) is None


def test_role_pages_show_items_table_with_ranges(out):
    heroes = data_heroes()
    bs.build_heroes_index(heroes)
    role = bs.site_roles(heroes)[0]
    page = (out / "heroes" / "role" / bs.role_slug(role) / "index.html").read_text(encoding="utf-8")
    assert "Items that suit this role" in page and "Win rate (95% range)" in page and " to " in page
    assert "Items that suit this role" not in (out / "heroes" / "index.html").read_text(encoding="utf-8")


def test_role_items_thin_role_says_not_sure_yet(monkeypatch):
    monkeypatch.setattr(bs, "pool_role_items", lambda role: [])
    assert "Not sure yet" in bs.role_items_section("Carry")


def test_role_items_show_clear_rows_and_group_the_rest(monkeypatch):
    keys = sorted(bs.S["items"])[:3]
    rows = [{"key": k, "n": 900, "dw": dw, "lo": lo, "hi": hi, "wr": 50.0, "wlo": 47.0, "whi": 53.0}
            for k, dw, lo, hi in zip(keys, (3.0, 1.0, -0.5), (1.0, -1.0, -2.0), (5.0, 3.0, 1.0))]
    monkeypatch.setattr(bs, "pool_role_items", lambda role: rows)
    shown, grouped = bs.role_items_section("Carry").split("Too close to call (2)")
    assert bs.item_url(keys[0]) in shown and bs.item_url(keys[1]) not in shown and "Not sure yet" not in shown
    assert bs.item_url(keys[1]) in grouped and bs.item_url(keys[2]) in grouped
    assert "No other item has a clear result yet." in shown
