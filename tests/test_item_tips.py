"""Item tooltips: slim bundled JSON (exact in-game text, keyed by icon name), loaded lazily by itemtip.js."""
import json
import re

import pytest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "site" / "tools"))

import make_item_tips as mk  # noqa: E402

TIPS = json.loads((ROOT / "site/static/item-tips.json").read_text(encoding="utf-8"))


def test_tips_cover_export_items_with_exact_fields():
    bkb = TIPS["black_king_bar"]
    assert bkb["n"] == "Black King Bar" and bkb["c"] > 0 and bkb["cd"] and bkb["mc"]
    assert bkb["a"][0][0] == "active" and bkb["a"][0][1] == "Avatar"
    assert any("Strength" in s for s in bkb["s"])
    assert all("lore" not in t for t in TIPS.values())
    stats = ROOT / "web/public/stats/742a/all/constants.json"
    if not stats.exists():
        pytest.skip("needs real numbers: tooltips are checked against the real 7.42a export's costs")
    export = json.loads(stats.read_text(encoding="utf-8"))["items"]
    for key in ("manta", "power_treads", "sphere", "blink"):
        assert TIPS[key]["c"] == export[key]["cost"]


def test_stat_lines_and_short_notes():
    assert mk.stat({"display": "+ {value} Strength", "value": "10"}) == "+10 Strength"
    assert mk.stat({"key": "duration", "value": "9"}) is None
    assert mk.stat({"display": "+ {value} Armor", "value": 0}) is None
    t = mk.tip({"dname": "X", "cost": 1, "notes": "a" * (mk.NOTE_MAX + 1), "hint": ["Short hint."], "lore": "no"})
    assert t["no"] == ["Short hint."] and "lore" not in t


def test_every_page_loads_the_script_not_the_data(full_site):
    for path in ("index.html", "items/black-king-bar/index.html", "heroes/nevermore/index.html"):
        page = (full_site / path).read_text(encoding="utf-8")
        assert re.search(r'<script src="/assets/itemtip\.js(\?v=\w+)?" defer></script>', page), path
    assert "item-tips.json" in (ROOT / "site/static/itemtip.js").read_text(encoding="utf-8")


def test_tip_stays_open_while_hovered_and_scrolls_inside():
    js = (ROOT / "site/static/itemtip.js").read_text(encoding="utf-8")
    assert "BRIDGE = 150" in js and 'tip.addEventListener("pointerenter"' in js and 'tip.addEventListener("pointerleave"' in js
    css = (ROOT / "site/static/site.css").read_text(encoding="utf-8")
    assert "overscroll-behavior: contain" in css and "overflow-y: auto" in css


def test_every_slug_in_the_built_data_is_a_built_item_page(full_site):
    tips = json.loads((full_site / "assets" / "item-tips.json").read_text(encoding="utf-8"))
    linked = {k: t["u"] for k, t in tips.items() if "u" in t}
    assert linked["blink"] == "blink" and linked["black_king_bar"] == "black-king-bar"
    missing = [u for u in linked.values() if not (full_site / "items" / u / "index.html").exists()]
    assert not missing
