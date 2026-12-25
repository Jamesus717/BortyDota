"""Guards the one rule that stops iPhone zooming into a tapped field (measured in a browser; CI only reads the rule)."""
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "site" / "static" / "fix.css").read_text(encoding="utf-8")


def test_touch_and_phone_fields_are_at_least_16px():
    rule = "input, select, textarea { font-size: max(16px, 1em) !important; }"
    assert "@media (pointer: coarse), (max-width: 640px) { " + rule + " }" in CSS
