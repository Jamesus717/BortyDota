"""Loose ends #81: no lone card or tile on a row, hero boxes closed, cancel note spaced."""
from pathlib import Path

from test_new_items_page import bs

STATIC = Path(__file__).resolve().parents[1] / "site" / "static"


def css(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_home_questions_and_grade_are_cards():
    row = bs.insights.home_row([{"path": "/insights/a/", "question": "A?", "short": "Yes"}])
    assert 'class="paths asks"' in row and '<li><a href="/insights/a/"><b>A?</b><span>Yes</span></a></li>' in row
    start = bs.home_paths()
    assert start.count("<li>") == 6 and '<a href="/grade/"><b>Grade a game</b>' in start and 'class="more"' not in start
    assert f"<b>Counter build</b><span><span data-free-limit>{bs.FREE_DRAFTS} free a day. </span>" in start and "premium" not in start


def test_hero_and_premium_layout_rules():
    assert "main section.hbblock { border-top: 1px solid" in css("hb-base.css")
    assert ".hbblock > .grid { grid-template-columns: repeat(4," in css("hb-base.css")
    assert ".hbtals { grid-template-columns: repeat(2," in css("hb-card.css")
    assert ".premium + .faint { margin-top: 14px; }" in css("site.css")
