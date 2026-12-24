"""/items/new/: most bought first, and an item with few buys gets no number, no heroes and no rank."""

import build_site as bs


class Stats:
    """Fake new items: one with few buys and a big number, one clear, one unsure."""
    mock = False
    const = {"heroes": {}, "items": {}}
    meta = {"patch": "7.99", "rank_floor": "Ancient 2+", "matches": 1000, "window": {"from": "2026-01-01", "to": "2026-02-03T04:05:06Z"},
            "new_items_sample": {"note": "Small sample note."}}
    files = {"few": {"buys": 12, "dw5": 9.9, "lo": 5.0, "hi": 14.0, "median_min": 7.0},
             "good": {"buys": 900, "dw5": 2.0, "lo": 1.0, "hi": 3.0, "median_min": 20.0},
             "maybe": {"buys": 500, "dw5": 0.4, "lo": -1.0, "hi": 1.8, "median_min": 30.0}}
    index = {"items": [{"key": k, "is_new": True, "buys": f["buys"]} for k, f in files.items()]}

    def item_file(self, key):
        return self.files[key]

    def item_name(self, key):
        return f"Item {key}"

    def item(self, key):
        return {}

    def item_heroes(self, key):
        return [{"hero": "1", "n": 200, "dw5": 3.0, "lo": 1.0, "hi": 5.0}]

    def hero_meta(self, hero_id):
        return {"name": "Fakehero", "slug": "fakehero"}


def test_few_buys_are_not_sure_and_never_ranked(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr(bs, "HB", Stats())
    assert bs.build_new_items() == ["/items/new/"]
    monkeypatch.setattr(bs, "home_pages", lambda: set())
    assert ["New items in 7.42", "/items/new/", "Page"] in bs.search_index([])
    page = (tmp_path / "items" / "new" / "index.html").read_text(encoding="utf-8")
    good, maybe, few = (page.index(f'<section id="{k}"') for k in ("good", "maybe", "few"))
    assert good < maybe < few   # by buys, although "few" has the biggest number
    block = page[few:page.index("</section>", few)]
    assert "Not sure yet" in block and "12 buys" in block
    assert "9.9" not in block and "Fakehero" not in block
    assert "Fakehero" in page[good:maybe]
    for text in ("patch 7.99", "2026-02-03", "BreadcrumbList", "Small sample note.", "/items/good/"):
        assert text.lower() in page.lower()
    assert "/items/new/" in bs.new_items_link("good") and bs.new_items_link("blink") == ""


def test_no_new_items_no_page(monkeypatch):
    monkeypatch.setattr(bs, "HB", None)
    assert bs.build_new_items() == [] and bs.new_items_link("good") == ""
    monkeypatch.setattr(bs, "home_pages", lambda: set())
    assert "/items/new/" not in {r[1] for r in bs.search_index([])}
