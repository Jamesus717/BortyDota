"""Guards the CSS that gives small links their tap room (measured in a browser; CI only reads the rules)."""

from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "site" / "static" / "site.css").read_text(encoding="utf-8")


def test_small_links_keep_their_tap_room():
    assert '[data-l="Picked most by"] a { padding-block: 2px; }' in CSS  # 22px links, 26px with padding
    assert "footer a { padding-block: 3px; } footer .wrap span { line-height: 1.75; } }" in CSS  # 24px links, rows 24px apart
