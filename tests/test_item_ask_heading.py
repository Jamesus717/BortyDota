"""The all-heroes table on an item page is headed with the question people search for."""

import build_site as bs


def test_by_hero_heading_asks_about_your_hero(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    key = "black_king_bar"
    bs.build_item(key, bs.item_pages(heroes)[key], next(s for s in bs.S["overall"] if s["key"] == key))
    page = (tmp_path / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    name = bs.S["items"][key]["name"]
    assert f'id="by-hero"><h2>Is {name} good for your hero?</h2>' in page
    line = bs.way_on(founders=True)  # it names the Founder extra, so it is the only sign-in or Founder line
    assert line and 'class="wayon-fnd"' in line and page.count(line) == 1 and '<div class="premium' not in page
