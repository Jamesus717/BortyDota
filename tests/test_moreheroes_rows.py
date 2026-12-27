"""The 8 "More heroes" tiles keep their even rows when the block is a fold (hero pages) or not (thin role pages)."""

from pathlib import Path

import build_site as bs

CSS = (Path(__file__).resolve().parents[1] / "site" / "static" / "hb-base.css").read_text(encoding="utf-8")


def test_column_rules_reach_the_folded_grid():
    rules = [line for line in CSS.splitlines() if "grid-template-columns: repeat(" in line and ".hbblock" in line]
    assert len(rules) == 2
    for rule in rules:
        assert ".hbblock > .cfold > .grid, .hbblock > .grid {" in rule


def test_every_hero_gets_8_tiles_even_at_the_ends_of_the_list():
    heroes = list(range(20))
    for i in heroes:
        tiles = bs.more_heroes_for(heroes, i)
        assert len(set(tiles)) == 8 and i not in tiles
