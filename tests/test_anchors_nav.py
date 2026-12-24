"""Hero page jumps and keyboard: a jump clears the sticky bar, and hidden section sub-links stay unfocusable."""
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "site" / "static"


def test_first_core_block_clears_the_sticky_bar():
    assert ".hbfirst[id] { scroll-margin-top: 64px; }" in (STATIC / "fix.css").read_text(encoding="utf-8")


def test_hidden_section_sub_links_are_not_focusable():
    # display:none, not zero size or clipping: those would leave the links in the Tab order
    assert ".hbnav-wrap .hbnav-sub { display: none; }" in (STATIC / "jarvis.css").read_text(encoding="utf-8")
