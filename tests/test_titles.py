"""Hero, matchup and item page titles: "Dota 2" once, at most 60 characters, the least important tail goes first."""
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
