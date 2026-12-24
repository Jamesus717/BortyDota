"""Search pages lead on with one button to a page that exists; hero pages say what each item number counts."""

import re

import build_site as bs
from herobuild import card


def test_search_pages_have_one_next_step_to_a_built_page(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr("sys.argv", ["build_site.py"])
    bs.main()
    pages = {"counter": ("/draft/", "Pick your hero and their 5: get your items"),
             "items/new": ("/grade/", "Grade your last game")}
    for pos, slug, label in bs.POS_TIERS:
        pages[f"tiers/{slug}"] = (f"/draft/?pos={pos}", f"Playing {label.lower()}? Get a counter build")
    built = 0
    for path, (href, text) in pages.items():
        file = tmp_path / path / "index.html"
        if not file.exists():
            continue
        built += 1
        page = file.read_text(encoding="utf-8")
        assert re.findall(r'<p class="hp-go"><a class="btn primary" href="([^"]*)">([^<]*)</a>', page) == [(href, text)], path
        assert (tmp_path / href.split("?")[0].strip("/") / "index.html").exists()
    assert built


def test_core_step_numbers_say_what_they_count():
    row = {"n": 7750, "dw5": 2.6, "lo": 2.2, "hi": 3.0}
    assert "7,750 games in this order" in card._range(row, "games in this order")
