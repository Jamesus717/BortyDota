"""The /go-premium/ page: the 3 founder features, the existing founder button, no invented prices, no dead links."""

import re

import pytest

import build_site as bs
import go_premium as gp


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.delenv("DOTAWPA_STRIPE_PK", raising=False)
    monkeypatch.setitem(bs.cfg, "founders", {"enabled": True, "price": "£2/mo", "limit": 50,
                                             "payment_url": "https://buy.example.com/abc"})
    monkeypatch.setitem(bs.cfg["premium"], "price", "£3–5")
    return tmp_path


def build(out) -> str:
    bs.build_go_premium()
    return (out / "go-premium" / "index.html").read_text(encoding="utf-8")


def test_page_shows_the_three_features_and_the_founder_button(out):
    page = build(out)
    for title in ("Match report card", "Hero pool coach", "Build to Dota 2"):
        assert title in page
    # the existing pay button, twice (top and bottom), tagged so site.js adds the Steam ID
    assert page.count('href="/me/?founder=signin" data-founder-url="https://buy.example.com/abc"') == 2
    assert page.count("data-founder-link") == 2
    assert 'data-where="go-premium"' in page
    assert "/assets/gopremium.css" in page


def test_only_the_configured_prices_appear(out):
    page = build(out)
    assert "Founders £2/mo now (first 50), Premium later £3–5" in page
    text = re.sub(r"<[^>]+>", " ", page)
    prices = set(re.findall(r"£[\d.]+(?:–\d+)?", text))
    assert prices <= {"£2", "£3–5"}, prices


def test_every_preview_is_labelled_as_an_example(out):
    page = build(out)
    assert page.count('class="gp-ex"') == 4   # season strip + 3 previews
    assert "Grades your item choices against the data, not how you played." in page


def test_unmerged_features_say_coming_soon_not_a_link(tmp_path, out, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    assert gp.live_features(static) == set()
    page = gp.body(live=set(), cta="<a>x</a>", price_line="p", me_path="/me/", draft_path="/draft/",
                   founders_path="/founders/", free_drafts=3, manage="")
    assert page.count("Coming soon</span>") == 6 and "aren't live yet" in page   # by each feature heading and in the jump list
    assert "See your games" not in page

    for f in gp.FEATURE_FILES.values():
        (static / f).write_text("", encoding="utf-8")
    live = gp.live_features(static)
    assert live == {"card", "pool", "build"}
    page = gp.body(live=live, cta="<a>x</a>", price_line="p", me_path="/me/", draft_path="/draft/",
                   founders_path="/founders/", free_drafts=3, manage="")
    assert "Coming soon</span>" not in page and "aren't live yet" not in page
    assert 'href="/me/">See your games' in page and 'href="/draft/">Open Counter build' in page


def test_payment_panel_only_with_a_publishable_key(out, monkeypatch):
    page = build(out)
    assert "data-pay " not in page and "/assets/founders.js" not in page
    monkeypatch.setenv("DOTAWPA_STRIPE_PK", "pk_test_dummy")   # a fake test-mode key: nothing calls Stripe here
    page = build(out)
    assert "data-pay " in page and "/assets/founders.js" in page
    assert "Manage or cancel on your profile" in page


def test_copy_follows_the_site_rules(out):
    text = re.sub(r"<[^>]+>", " ", build(out)).lower()
    assert "caused" not in text and "causes it" in text   # only in "not proof it causes it"
    assert "linked to" in text


def test_premium_and_founders_pages_link_here(out):
    bs.build_premium()
    bs.build_founders()
    for path in ("premium", "founders"):
        assert f'href="{gp.PATH}"' in (out / path / "index.html").read_text(encoding="utf-8"), path


def test_stylesheet_is_shipped():
    assert "gopremium.css" in bs.STATIC_ASSETS
    assert (bs.SITE / "static" / "gopremium.css").exists()
