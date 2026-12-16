"""Trust fixes: home lists need HOME_MIN_BUYS, one ΔW wording, the privacy page and the analytics beacon."""

import re

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def buys_shown(html: str) -> list[int]:
    return [int(n.replace(",", "")) for n in re.findall(r'<span class="faint num">([\d,]+) buys</span>', html)]


def test_home_board_only_lists_items_with_500_plus_buys():
    if not bs.HB:
        pytest.skip("no herobuild data")
    board = bs.home_board(bs.home_pages())
    assert board and f"{bs.HOME_MIN_BUYS}+ buys" in board
    assert buys_shown(board) and min(buys_shown(board)) >= bs.HOME_MIN_BUYS


def test_win_rate_lies_lists_respect_the_buy_floor():
    rows, _pool, _what = bs.myth_rows(bs.HOME_MIN_BUYS)
    assert all(r["n"] >= bs.HOME_MIN_BUYS for r in rows)
    assert f"with {bs.HOME_MIN_BUYS}+ buys" in bs.myth_lists(bs.HOME_MIN_BUYS)


def test_glance_drops_thin_items():
    ix = bs.hb_mod("indexpage")
    if not (bs.HB and ix):
        pytest.skip("no herobuild data")
    thin = {i["key"] for i in bs.HB.index["items"] if (i.get("buys") or i.get("n") or 0) < bs.HOME_MIN_BUYS}
    html = ix.glance(bs.HB, None, min_buys=bs.HOME_MIN_BUYS)
    assert not any(f'href="{bs.item_url(k)}"' in html for k in thin)


def test_explainer_says_the_window_the_page_uses():
    assert "5 minutes later" in bs.explainer() and "actually added" not in bs.explainer()
    old = bs.explainer(five=False)
    assert "5 minutes" not in old and "sell it, or the game ends" in old


def test_privacy_page_and_footer_link(out):
    bs.build_privacy()
    page = (out / "privacy" / "index.html").read_text(encoding="utf-8")
    for must in ("Steam ID", "wpa_session", "Cloudflare Web Analytics", "UK GDPR", "ico.org.uk", "Contact"):
        assert must in page
    assert '<a href="/privacy/">Privacy</a>' in page


def test_beacon_only_with_a_token(out, monkeypatch):
    monkeypatch.setattr(bs, "ANALYTICS", "")
    bs.build_privacy()
    assert "cloudflareinsights" not in (out / "privacy" / "index.html").read_text(encoding="utf-8")
    monkeypatch.setattr(bs, "ANALYTICS", '<script defer src="https://static.cloudflareinsights.com/beacon.min.js"></script>\n')
    bs.build_privacy()
    assert "static.cloudflareinsights.com/beacon.min.js" in (out / "privacy" / "index.html").read_text(encoding="utf-8")
