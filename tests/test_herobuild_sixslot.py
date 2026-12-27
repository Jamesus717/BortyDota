"""Best 6-slot build: sample floor, no parts next to their big item, one per family, sensible boots, buy order."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

from herobuild import sixslot  # noqa: E402

CORE = {"bfury", "manta", "yasha", "skadi", "butterfly", "abyssal_blade", "basher", "dagon", "dagon_5", "satanic",
        "ultimate_scepter_2", "rapier"}


class FakeStats:
    const = {"items": {}}

    def item(self, key):
        return {"name": key, "is_core": key in CORE}

    def item_name(self, key):
        return key


def row(key, dw5, n=500, mins=20.0, rate=None, lo=None, hi=None):
    return {"key": key, "dw5": dw5, "n": n, "avg_min": mins, "buy_rate": rate if rate is not None else n / 20,
            "lo": dw5 - 0.5 if lo is None else lo, "hi": dw5 + 0.5 if hi is None else hi}


def build():
    items = [
        row("bfury", 1.0, mins=15), row("manta", 0.8, mins=22), row("yasha", 3.0, mins=18),   # yasha builds into manta
        row("skadi", 2.0, mins=32), row("abyssal_blade", 2.5, mins=37), row("basher", 2.6, mins=30),
        row("dagon", 4.0, mins=25), row("dagon_5", 5.0, mins=40),            # same family: only one
        row("ultimate_scepter_2", 9.0, mins=30),                              # blessing: no slot
        row("rapier", 9.0, n=40, mins=45),                                    # too few buys at the 100 floor
        row("butterfly", 0.5, mins=34), row("satanic", -3.0, lo=-4, hi=-2, mins=38),
        row("magic_wand", 9.0, mins=4),                                       # not a full item
    ]
    boots = [row("power_treads", -2.0, n=1500, lo=-3, hi=-1, mins=8), row("phase_boots", 0.6, n=300, mins=7)]
    return {"games": 2000, "items": items, "boots": boots}


def test_pick_rules(monkeypatch):
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {"manta": {"yasha"}, "abyssal_blade": {"basher"}})
    six = sixslot.pick(FakeStats(), build())
    keys = [r["key"] for r in six]
    assert len(keys) == 6
    assert "phase_boots" in keys and "power_treads" not in keys          # best boots that don't clearly hurt
    assert "basher" not in keys and "yasha" in keys and "manta" not in keys  # never both a part and its upgrade
    assert sum(k.startswith("dagon") for k in keys) == 1
    assert "ultimate_scepter_2" not in keys and "rapier" not in keys and "magic_wand" not in keys
    assert "satanic" not in keys                                         # clearly hurts ranks last
    mins = [r["avg_min"] for r in six]
    assert mins == sorted(mins)                                          # early to late


def test_render_has_six_tiles_and_link(monkeypatch):
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {"manta": {"yasha"}, "abyssal_blade": {"basher"}})
    monkeypatch.setattr(sixslot.data, "item_icon", lambda stats, key, size=44, label="": f"<img alt='{key}'>")
    html, what = sixslot.render(FakeStats(), build(), "Juggernaut", "/heroes/juggernaut/items/")
    assert html.count('class="six-i"') == 6
    assert 'href="/heroes/juggernaut/items/"' in html and "Why these" in html and "buys" in html
    assert "6-slot" in what


def test_bundled_parts_map_knows_manta():
    sixslot._parts_cache = None
    assert "yasha" in sixslot.parts_map(None)["manta"]


def test_boots_all_hurt_takes_least_bad_and_thin_items_do_not_fill(monkeypatch):
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {})
    b = build()
    b["boots"] = [row("power_treads", -3.0, n=1500, lo=-4, hi=-2), row("arcane_boots", -1.5, n=400, lo=-2.5, hi=-0.5)]
    b["items"] = [row("bfury", 1.0), row("skadi", 2.0), row("butterfly", 0.5), row("rapier", 9.0, n=40)]
    keys = [r["key"] for r in sixslot.pick(FakeStats(), b)]
    assert "arcane_boots" in keys and "power_treads" not in keys
    assert "rapier" not in keys and len(keys) == 4


def test_rare_items_and_boots_get_no_slot(monkeypatch):
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {})
    b = build()
    b["items"] = [row("bfury", 1.0), row("skadi", 2.0), row("butterfly", 9.0, rate=9.9)]
    b["boots"] = [row("power_treads", -1.0, rate=70), row("travel_boots", 9.0, rate=4)]
    assert [r["key"] for r in sixslot.pick(FakeStats(), b) if r["buy_rate"] < 10] == []
    b["boots"] = [row("power_treads", -1.0, n=900, rate=9), row("travel_boots", 9.0, n=200, rate=4)]
    assert [r["key"] for r in sixslot.pick(FakeStats(), b) if "boots" in r["key"] or "treads" in r["key"]] == []


def test_items_most_players_buy_get_a_slot_first(monkeypatch):
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {})
    b = build()
    b["items"] = [row(k, 5.0) for k in ("bfury", "skadi", "butterfly", "abyssal_blade", "satanic")]
    b["items"] += [row("manta", -3.0, rate=53, lo=-4, hi=-2), row("dagon", -1.0, n=60, rate=60)]  # one hurts, one thin
    keys = [r["key"] for r in sixslot.pick(FakeStats(), b)]
    assert len(keys) == 6 and "manta" in keys and "dagon" in keys


def test_thin_hero_renders_without_filler(monkeypatch):
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {})
    monkeypatch.setattr(sixslot.data, "item_icon", lambda *a, **k: "")
    b = {"games": 80, "boots": [row("phase_boots", 0.5, n=50, rate=62)],
         "items": [row("bfury", 1.0, n=45, rate=56), row("skadi", 1.0, n=35, rate=44), row("rapier", 9.0, n=4, rate=5)]}
    html, what = sixslot.render(FakeStats(), b, "Treant", None)
    assert html.count('class="six-i"') == 3 and what.startswith("3 of the 6 slots")
    assert "bought in 56% of games" in html and "rapier" not in html


def test_part_stays_when_its_upgrade_is_not_listed(monkeypatch):
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {"manta": {"yasha"}})
    b = build()
    b["items"] = [row("yasha", 0.1, rate=98)] + [row(k, 5.0, rate=60) for k in
                  ("bfury", "skadi", "butterfly", "abyssal_blade")] + [row("manta", -3.0, rate=20, lo=-4, hi=-2),
                  row("satanic", 4.0)]
    keys = [r["key"] for r in sixslot.pick(FakeStats(), b)]
    assert "yasha" in keys and "manta" not in keys


def test_every_hero_lists_each_common_item_or_its_upgrade():
    """Over every hero and role of the loaded stats (the real export, or the made-up one in CI)."""
    stats = sixslot.data.load()
    if stats is None:
        pytest.skip("no stats")
    parts = sixslot.parts_map(stats)
    for path in sorted((stats.folder / "heroes").glob("*.json")):
        for pos, b in (stats.hero(path.stem).get("positions") or {}).items():
            six = sixslot.pick(stats, b)
            keys = {r["key"] for r in six}
            boots = {r["key"] for r in b.get("boots") or []}
            assert not any(keys & parts.get(k, set()) for k in keys), (path.stem, pos, keys)
            assert all(sixslot._rate(b, r) >= sixslot.MIN_RATE for r in six), (path.stem, pos)
            common = [r for r in b.get("items") or [] if stats.item(r["key"]).get("is_core")
                      and r["key"] not in boots | sixslot.SKIP and not r["key"].startswith("travel_boots")
                      and r.get("dw5") is not None and r.get("n", 0) >= sixslot.data.SHOWN
                      and sixslot._rate(b, r) >= sixslot.CORE_RATE]
            full = [r for r in six if r["key"] not in boots]
            if len(full) == sixslot.SLOTS and all(sixslot._rate(b, r) >= sixslot.CORE_RATE for r in full):
                continue      # not all fit: the most bought win
            for r in common:
                k = r["key"]
                assert any(c == k or k in parts.get(c, ()) or sixslot.family(c) == sixslot.family(k)
                           for c in keys), (path.stem, pos, k)


def test_tile_minute_is_the_item_rows_median_or_says_avg(monkeypatch):
    """Same buys as the item row: its median. Other buys: their average, labelled. Order follows the shown minute."""
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {})
    monkeypatch.setattr(sixslot.data, "item_icon", lambda stats, key, size=44, label="": f"<img alt='{key}'>")
    b = {"games": 2000, "items": [{**row("bfury", 1.0, mins=30), "median_min": 9.0},
                                  {**row("manta", 1.0, mins=20), "median_min": 19.0},
                                  {**row("skadi", 1.0, mins=25), "median_min": 24.0}],
         "boots": [row("phase_boots", 0.6, n=300, mins=14)]}
    assert [r["key"] for r in sixslot.pick(FakeStats(), b)] == ["bfury", "phase_boots", "manta", "skadi"]
    html = sixslot.render(FakeStats(), b, "Hero", None)[0]
    assert re.findall(r"any order · ([^<]+)<", html) == ["9m", "14m avg", "19m", "24m"]


def test_second_copy_does_not_count_as_a_second_buyer(monkeypatch):
    """A boots row with no item row has no buy_rate: its share (players) is the rate, not n (buys) per game."""
    monkeypatch.setattr(sixslot, "parts_map", lambda stats=None: {})
    boots = {"key": "phase_boots", "n": 210, "share": 9.5, "dw5": 1.0, "lo": 0.5, "hi": 1.5, "avg_min": 7.0}
    assert sixslot._rate({"games": 2000}, boots) == 9.5
    b = build() | {"boots": [boots]}                  # 210 buys would be 10.5% of games, past MIN_RATE
    assert "phase_boots" not in [r["key"] for r in sixslot.pick(FakeStats(), b)]
