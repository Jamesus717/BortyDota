"""Position tier lists: ranked by the low end of the range, a minimum share of the hero's games, unsure heroes apart."""

import pytest

import build_site as bs


class Stats:
    """Fake position stats: {hero_id: {position: (games, win rate, low, high, share)}}."""
    mock = False
    const = {"heroes": {}, "items": {}}
    meta = {"patch": "7.99", "rank_floor": "Ancient 2+", "matches": 1000, "window": {"from": "2026-01-01", "to": "2026-02-03T04:05:06Z"}}

    def __init__(self, entries):
        self.entries = entries
        self.index = {"heroes": [{"id": i, "positions": {p: v[0] for p, v in e.items()}} for i, e in entries.items()]}

    def item_name(self, key):
        return key

    def hero(self, hero_id):
        entry = self.entries.get(str(hero_id))
        keys = ("games", "wr", "lo", "hi", "share")
        return {"positions": {p: dict(zip(keys, v)) for p, v in entry.items()}} if entry else None

    def hero_meta(self, hero_id):
        return next((h for h in bs.S["heroes"] if h["id"] == str(hero_id)), {})


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    # every page asks for /proof/, which would read the fake stats here (cached, so only when run alone)
    monkeypatch.setattr(bs, "proof_body", lambda path: "")
    return tmp_path


@pytest.fixture
def ids(monkeypatch):
    a, b, c, d, e, f = [h["id"] for h in bs.S["heroes"]][:6]
    monkeypatch.setattr(bs, "HB", Stats({
        a: {"1": (200, 62.0, 55.0, 68.0, 80.0)},
        b: {"1": (9000, 57.0, 56.0, 58.0, 90.0)},   # lower win rate than a, higher low end
        c: {"1": (150, 56.0, 48.0, 64.0, 50.0)},
        d: {"1": (5000, 45.0, 44.0, 46.0, 70.0)},
        e: {"1": (800, 70.0, 66.0, 73.0, 9.9)},     # plays here too rarely
        f: {"1": (40, 75.0, 60.0, 86.0, 30.0)},     # too few games
    }))
    return a, b, c, d, e, f


def test_ranked_by_low_end_with_share_limit_and_unsure_apart(ids):
    a, b, c, d, e, f = ids
    rows = bs.pos_tier_rows("1")
    tiers = {r["hero"]["id"]: r["tier"] for r in rows}
    assert tiers == {a: "above", b: "above", c: "unsure", d: "below", f: "thin"}   # e is under the share limit
    assert [r["hero"]["id"] for r in rows if r["tier"] == "above"] == [b, a]


def test_pages_say_what_they_show_and_link_up(out, ids):
    a, b, c, d, e, f = ids
    paths = bs.build_pos_tiers()
    assert paths == [f"/tiers/{s}/" for s in ("carry", "mid", "offlane", "support", "hard-support")]
    page = (out / "tiers" / "carry" / "index.html").read_text(encoding="utf-8")
    above, rest = page.split('id="unsure"')
    name = {h["id"]: bs.e(h["name"]) for h in bs.S["heroes"]}
    assert name[c] not in above.split('id="above"')[1] and name[c] in rest.split('id="below"')[0]
    for text in ("not win chance added", "patch 7.99", "2026-02-03", "10% or more", "90% of its games", "BreadcrumbList", "/tiers/mid/"):
        assert text in page
    assert ">75.0%<" not in page          # a 40-game win rate is never shown
    assert "/tiers/carry/" in bs.pos_tier_nav() and "/tiers/carry/" in bs.role_tag_note("Carry")
    assert "/tiers/mid/" not in bs.role_tag_note("Carry")


def test_position_lists_are_in_the_site_search(ids, monkeypatch):
    monkeypatch.setattr(bs, "home_pages", lambda: set())
    found = {r[1]: r[0] for r in bs.search_index([])}
    assert found["/tiers/support/"] == "Soft support tier list" and found["/tiers/carry/"] == "Carry tier list"
    monkeypatch.setattr(bs, "HB", None)
    assert "/tiers/carry/" not in {r[1] for r in bs.search_index([])}


def test_no_position_stats_no_pages(out, monkeypatch):
    monkeypatch.setattr(bs, "HB", None)
    assert bs.build_pos_tiers() == [] and bs.pos_tier_nav() == ""


def test_tier_titles_say_best(out, ids):
    bs.build_pos_tiers()
    for slug, label in (("offlane", "offlane"), ("hard-support", "hard support")):
        page = (out / "tiers" / slug / "index.html").read_text(encoding="utf-8")
        assert f"<title>Best {label} heroes, Dota 2 patch 7.99: tier list" in page


def test_share_card_highest_and_lowest_are_by_win_rate(out, ids, monkeypatch):
    a, b, c, d, e, f = ids
    monkeypatch.setattr(bs, "HB", Stats({
        a: {"1": (200, 62.0, 55.0, 68.0, 80.0)},
        b: {"1": (9000, 57.0, 56.0, 58.0, 90.0)},   # lower win rate than a, higher low end
        c: {"1": (200, 40.0, 33.0, 47.0, 70.0)},
        d: {"1": (5000, 45.0, 44.0, 46.0, 70.0)},   # higher win rate than c, higher low end
    }))
    seen = {}
    monkeypatch.setattr(bs, "SHARE_IMAGES", True)
    monkeypatch.setattr(bs.share_card, "available", lambda fonts: True)
    monkeypatch.setattr(bs.share_card, "cached", lambda kind, facts, *x: seen.update({facts["title"]: facts}))
    bs.build_pos_tiers()
    facts = next(v for v in seen.values() if v["top"])
    assert [wr for _, wr in facts["top"]] == [62.0, 57.0]
    assert [wr for _, wr in facts["bottom"]] == [40.0, 45.0]
