"""Hero, matchup and item page titles: "Dota 2" once, at most 60 characters, the least important tail goes first."""
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "site"))
import build_site as bs


def test_fit_title_drops_the_tail():
    assert bs.fit_title("Axe Dota 2 build", " 7.42a", " | BortyDota") == "Axe Dota 2 build 7.42a | BortyDota"
    long = bs.fit_title("Keeper of the Light soft support Dota 2 skills and talents", " 7.42a", " | BortyDota")
    assert long == "Keeper of the Light soft support Dota 2 skills and talents"


def test_item_titles():
    for name in ("Io", "Blink Dagger", "Parasma of the Very Long Name"):
        for when in (True, False):
            for against in (True, False):
                t = bs.item_title(name, "7.42a", when, against)
                assert len(t) <= 60 and t.startswith(f"{name} Dota 2") and t.count("Dota 2") == 1


def test_compare_titles():
    names = ("Io", "Lion", "Abaddon", "Keeper of the Light", "Nature's Prophet", "Ancient Apparition", "Treant Protector")
    titles = [bs.compare_title(a, b, "7.42a") for a in names for b in names if a != b]
    assert len(set(titles)) == len(titles)
    for t, (a, b) in zip(titles, [(a, b) for a in names for b in names if a != b]):
        assert len(t) <= 60 and t.startswith(f"{a} vs {b} Dota 2") and t.count("Dota 2") == 1


def test_every_hero_page_names_itself(full_site):
    """All hero pages: titles unique and 60 or under, a position page says "pos N", one <h1> each, none shared."""
    pages = [f for f in (full_site / "heroes").rglob("index.html")
             if len(f.relative_to(full_site / "heroes").parts) > 1 and f.relative_to(full_site / "heroes").parts[0] != "role"]
    titles, headings = [], []
    for f in pages:
        hero, *rest = f.relative_to(full_site / "heroes").parts[:-1]
        page = f.read_text(encoding="utf-8")
        title = html.unescape(re.search(r"<title>(.*?)</title>", page).group(1))
        h1 = re.findall(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        assert len(title) <= 60 and len(h1) == 1, (f, title, h1)
        titles.append(title)
        headings.append((hero, h1[0]))
        desc = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', page).group(1))
        if rest and rest[0].startswith("pos-") and rest[-1] != "matchups":
            number = f"pos {rest[0][4:]}"
            assert number in title and number in desc, (f, title, desc)
        if rest and rest[0] == "all":
            assert "all roles" in title and "all roles" in desc, (f, title, desc)
    assert any("/pos-" in f.as_posix() for f in pages)
    assert len(set(titles)) == len(titles), sorted(t for t in titles if titles.count(t) > 1)
    assert len(set(headings)) == len(headings), sorted(h for h in headings if headings.count(h) > 1)
