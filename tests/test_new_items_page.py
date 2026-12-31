"""/items/new/: most bought first, and an item with few buys gets no number, no heroes and no rank."""

import pytest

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

    def hero(self, hero_id):
        return None

    def hero_meta(self, hero_id):
        return {"name": "Fakehero", "slug": "fakehero"}


@pytest.fixture(autouse=True)
def no_proof(monkeypatch):
    """Every page asks for /proof/, which would read the fake stats here (cached, so only when run alone)."""
    monkeypatch.setattr(bs, "proof_body", lambda path: "")


def test_few_buys_are_not_sure_and_never_ranked(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    monkeypatch.setattr(bs, "HB", Stats())
    assert bs.build_new_items() == ["/items/new/"]
    monkeypatch.setattr(bs, "home_pages", lambda: set())
    assert ["New items in 7.42", "/items/new/", "Page"] in bs.search_index([])
    page = (tmp_path / "items" / "new" / "index.html").read_text(encoding="utf-8")
    good, maybe, few = (page.index(f'<article id="{k}"') for k in ("good", "maybe", "few"))
    assert good < maybe < few   # by buys, although "few" has the biggest number
    block = page[few:page.index("</article>", few)]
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


def build(tmp_path, monkeypatch, heroes) -> str:
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    stats = Stats()
    stats.item_heroes = lambda key: heroes
    monkeypatch.setattr(bs, "HB", stats)
    bs.build_new_items()
    return (tmp_path / "items" / "new" / "index.html").read_text(encoding="utf-8")


def test_no_clear_hero_gives_one_note_and_no_empty_headings(tmp_path, monkeypatch):
    none = build(tmp_path, monkeypatch, [])
    assert none.count("No hero clearly stands out") == 1
    assert "Heroes it clearly helps" not in none
    assert 'href="/items/"' in none and 'href="/items/good/"' in none
    some = build(tmp_path, monkeypatch, Stats().item_heroes("good"))
    assert "No hero clearly stands out" not in some and "none stands out yet" not in some
    assert some.count("<h3>Heroes it clearly helps</h3>") == 2   # not on the "Not sure yet" item


def test_grade_a_game_is_linked_from_menu_and_home_not_repeated_in_footer(tmp_path, monkeypatch):
    page = build(tmp_path, monkeypatch, [])
    menu = page[page.index('<nav aria-label="Main">'):]
    assert '<a href="/grade/">Grade a game</a>' in menu[:menu.index("</nav>")]
    assert 'href="/grade/"' not in page[page.index("<footer>"):]
    assert 'href="/grade/"' in bs.home_paths()


def test_new_item_meta_counts_the_buys_behind_the_number(monkeypatch):
    stats = Stats()
    monkeypatch.setattr(bs, "HB", stats)
    monkeypatch.setitem(stats.meta, "new_items_sample", {"matches": 3499})
    monkeypatch.setattr(bs, "hb_mod", lambda name: None)
    seen = []
    monkeypatch.setattr(bs, "page", lambda url, title, desc, body, **kw: seen.append(desc))
    monkeypatch.setattr(bs, "explainer", lambda: "")
    bs.build_new_item({"key": "good"})
    assert "from 900 buys." in seen[0] and "3,499" not in seen[0]
