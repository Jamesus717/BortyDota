"""site/draft_roles.py: per-role item ΔW for the counter build role picker."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "site"))
import draft_roles as dr  # noqa: E402

DRAFT = {"hero": {"8": {"bfury": [19, 11344], "yasha": [11, 100]}}}
HERO = {"positions": {
    "all": {"games": 15213, "items": [{"key": "bfury", "n": 11346, "dw5": 1.92}]},
    "1": {"games": 14755, "items": [{"key": "bfury", "n": 11211, "dw5": 1.92}, {"key": "yasha", "n": 8, "dw5": 3.0},
                                    {"key": "other", "n": 900, "dw5": 1.0}],
          "boots": [{"key": "bfury", "n": 5, "dw5": 9.0}], "early": []},
    "3": {"games": 5, "items": []},
}}


def test_tenths_games_and_filters():
    out = dr.draft_roles(DRAFT, lambda h: HERO if h == "8" else None)["roles"]
    assert out == {"8": {"1": {"g": 14755, "i": {"bfury": [19, 11211]}}}}   # no 'all', no thin item, no item outside the hero's rows


def test_hero_without_a_file_is_skipped():
    assert dr.draft_roles(DRAFT, lambda h: None) == {"roles": {}, "all": {}}
