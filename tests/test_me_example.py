"""Signed-out /me/: an example of the games report (made-up, tagged), only while the report is live."""

import re

import build_site as bs


def test_signed_out_example_is_tagged_made_up(monkeypatch):
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", True)
    html = bs.me_example()
    assert "Example with made-up numbers" in html and "Example with made-up games" in html
    assert "Free: your latest game." in html   # the free vs founder limit in words


def test_no_example_while_the_report_is_down(monkeypatch):
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", False)
    assert bs.me_example() == ""


def test_example_sits_in_the_signed_out_panel_only(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", True)
    bs.build_me()
    page = (tmp_path / "me" / "index.html").read_text(encoding="utf-8")
    out = page.split('data-me-state="out"', 1)[1].split('data-me-state="in"', 1)[0]
    assert 'class="me-eg"' in out and page.count('class="me-eg"') == 1
    assert "/assets/gopremium.css" in page


def test_ended_line_is_on_the_page_above_the_games_report(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setitem(bs.cfg, "founders", {"enabled": True, "price": "£2/mo", "limit": 50, "payment_url": ""})
    bs.build_me()
    page = re.sub(r"<!--.*?-->", "", (tmp_path / "me" / "index.html").read_text(encoding="utf-8"), flags=re.S)
    signed_in = page.split('data-me-state="in"', 1)[1]
    assert "data-me-ended" in signed_in
    assert signed_in.index("data-me-ended") < signed_in.index(bs.report_block())


def test_intro_is_held_back_until_signed_out_but_shows_without_js(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    bs.build_me()
    page = (tmp_path / "me" / "index.html").read_text(encoding="utf-8")
    assert '<p data-me-intro style="visibility:hidden">' in page
    assert "[data-me-intro] { visibility: visible !important; }" in page


def test_hero_search_is_hidden_without_js():
    assert "<noscript><style>[data-hero-search] { display: none; }</style></noscript>" in bs.search_box([])
