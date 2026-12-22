"""Early builds for the new hero: only "Clearly helps" items are recommended, and a missing file keeps the holding page."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import build_site  # noqa: E402
from herobuild import newhero  # noqa: E402


def _item(key, n, dw5, lo, hi, mins):
    return {"key": key, "n": n, "dw5": dw5, "lo": lo, "hi": hi, "median_min": mins, "name": key.replace("_", " ").title()}


EXPORT = {
    "hero_id": 150, "early": True, "games": 1409,
    "rules": {"verdict_min_buys": 100, "first_core_min_games": 10},
    "items": [
        _item("bottle", 306, 5.78, 3.86, 7.7, 1.6),
        _item("null_talisman", 272, 2.96, 0.9, 5.0, 3.4),
        _item("ultimate_scepter", 375, 1.75, 0.1, 3.4, 31.9),
        _item("kaya", 194, -2.41, -4.8, -0.03, 15.0),
        _item("urn_of_shadows", 138, -2.99, -5.9, -0.1, 9.0),
        _item("magic_wand", 891, 0.1, -1.1, 1.3, 6.0),
        _item("blink", 845, 1.0, -0.1, 2.1, 21.0),
        _item("rare_relic", 40, 9.0, 1.0, 17.0, 20.0),  # big ΔW, too few buys: never a recommendation
    ],
    "first_core": [{"key": "blink", "n": 449, "dw5": 1.0, "lo": -0.1, "hi": 2.1}],
    "skills": {"max_order": [{"order": ["bex_shriek", "bex_cosmic_horrors", "bex_eldritch_grasp"], "n": 467, "share": 33.1}]},
}


class _Stats:
    def item_name(self, key):
        return key

    def ability(self, key):
        return {}

    def item(self, key):
        return {}


@pytest.fixture
def stats(monkeypatch):
    monkeypatch.setattr(newhero.data, "item_icon", lambda stats, key, size=44, label="": "")
    return _Stats()


def test_load_falls_back_to_none(tmp_path):
    f = tmp_path / "new_hero_items.json"
    assert newhero.load(f, "150") is None  # missing
    for bad in ("not json", "[]", json.dumps({**EXPORT, "hero_id": 128}), json.dumps({**EXPORT, "items": []})):
        f.write_text(bad, encoding="utf-8")
        assert newhero.load(f, "150") is None
    f.write_text(json.dumps(EXPORT), encoding="utf-8")
    assert newhero.load(f, "150")["games"] == 1409


def test_only_clearly_helps_items_are_recommended(stats):
    assert [r["key"] for r in newhero.helps(EXPORT)] == ["bottle", "null_talisman", "ultimate_scepter"]
    assert [r["key"] for r in newhero.hurts(EXPORT)] == ["urn_of_shadows", "kaya"]
    q = newhero.quick(stats, EXPORT, "bex-and-bogg", set())
    for key in ("bottle", "null_talisman", "ultimate_scepter"):
        assert newhero._name(stats, next(r for r in EXPORT["items"] if r["key"] == key)) in q
    for key in ("Magic Wand", "Blink", "Rare Relic", "Kaya"):
        assert key not in q
    assert "+5.8%" in q and "likely +3.9% to +7.7%" in q
    assert "Start" in q and "Late" in q


def test_page_parts(stats):
    html = newhero.render(stats, EXPORT, "bex-and-bogg", {"bottle"})
    assert "Early data:</b> 1,409 games so far, so these numbers will move." in html
    assert '/items/bottle/?from=bex-and-bogg' in html and "/items/kaya/" not in html  # links only to built item pages
    most = html.split("<h2>Most bought</h2>")[1]
    assert "Not sure yet" in most and "not the same as best" in most
    assert "Most bought first core item: <b>blink</b>" in html and "Verdict: Not sure yet." in html
    assert "Shriek › Cosmic Horrors › Eldritch Grasp" in html and "33% of games (467)" in html
    assert "−2.4%" in html  # hurts list uses the % helper


def test_no_helps_says_so(stats):
    d = {**EXPORT, "items": [r for r in EXPORT["items"] if newhero.verdict(r) != "helps"]}
    q = newhero.quick(stats, d, "bex-and-bogg", set())
    assert "No item clearly helps yet" in q and "hbq-step" not in q


def test_dw_example_matches_the_chip(stats):
    d = {**EXPORT, "items": [_item("bottle", 306, 3.85, 1.0, 6.0, 2.0)]}
    q = newhero.quick(stats, d, "bex-and-bogg", set())
    assert "+3.9%" in q and "about <b class=\"num\">53.9%</b>" in q


def test_ability_name_from_key():
    assert newhero.ability_name(_Stats(), "bex_cosmic_horrors") == "Cosmic Horrors"


def _built_body(monkeypatch, items_file):
    got = {}
    monkeypatch.setattr(build_site, "NEW_HERO_ITEMS", items_file)
    monkeypatch.setattr(build_site, "page", lambda path, title, desc, body, **kw: got.update(body=body, kw=kw))
    build_site.build_new_hero()
    return got


def test_missing_file_keeps_holding_page(tmp_path, monkeypatch):
    got = _built_body(monkeypatch, tmp_path / "missing.json")
    assert "collecting Bex &amp; Bogg games now" in got["body"]
    assert "Early data" not in got["body"] and "nh-early-builds" not in got["body"]
    assert "<link" not in got["kw"].get("extra_head", "")  # no styles for a section that isn't there


@pytest.mark.skipif(not build_site.HB, reason="needs the 7.42a stats")
def test_file_present_adds_early_builds(tmp_path, monkeypatch):
    f = tmp_path / "new_hero_items.json"
    f.write_text(json.dumps(EXPORT), encoding="utf-8")
    got = _built_body(monkeypatch, f)
    assert "collecting Bex &amp; Bogg games now" in got["body"]
    assert "Early data:</b> 1,409 games" in got["body"] and "nh-early-builds" in got["body"]
    assert "early numbers from <b class=\"num\">1,409</b>" in got["body"] or "Early numbers from" in got["body"]
    assert "hb-card.css" in got["kw"]["extra_head"]


def test_counts_shown_separately(tmp_path, monkeypatch):
    if not build_site.HB:
        pytest.skip("needs the 7.42a stats")
    f, c = tmp_path / "new_hero_items.json", tmp_path / "new_hero.json"
    f.write_text(json.dumps(EXPORT), encoding="utf-8")
    c.write_text(json.dumps({"hero_id": 150, "games": 2723}), encoding="utf-8")
    monkeypatch.setattr(build_site, "NEW_HERO_COUNT", c)
    body = _built_body(monkeypatch, f)["body"]
    assert '<b class="num">2,723</b> Bex &amp; Bogg games collected · early numbers from <b class="num">1,409</b>.' in body
