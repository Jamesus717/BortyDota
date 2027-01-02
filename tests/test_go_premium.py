"""The /go-premium/ page: the founder features, the existing founder button, no invented prices, no dead links."""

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


NAMES = ("Match report card", "Hero pool coach", "Build to Dota 2", "Timing goals", "Week by week progress")


def test_page_shows_the_five_features_and_the_founder_button(out):
    page = build(out)
    assert tuple(f[1] for f in gp.FEATURES) == NAMES and set(gp.FEATURE_FILES) == {f[0] for f in gp.FEATURES}
    # sections in the same order as the jump list
    anchors = [f[5] for f in gp.FEATURES]
    assert re.findall(r'<section class="gp-feat" id="([\w-]+)"', page) == anchors
    assert re.findall(r'<li><a href="#([\w-]+)"><span class="fn-n"', page) == anchors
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
    assert page.count('class="gp-ex"') == 1 + len(NAMES)   # season strip + a preview each
    assert "Grades your item choices against the data, not how you played or who won." in page


def test_unmerged_features_say_coming_soon_not_a_link(tmp_path, out, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    assert gp.live_features(static) == set()
    page = gp.body(live=set(), cta="<a>x</a>", price_line="p", me_path="/me/", draft_path="/draft/",
                   founders_path="/founders/", free_drafts=3, manage="")
    assert page.count("Coming soon</span>") == 2 * len(NAMES) and "aren't live yet" in page   # by each feature heading and in the jump list
    assert "See your games" not in page

    for f in gp.FEATURE_FILES.values():
        (static / f).write_text("", encoding="utf-8")
    live = gp.live_features(static)
    assert live == {"card", "pool", "build", "goals", "progress"}
    page = gp.body(live=live, cta="<a>x</a>", price_line="p", me_path="/me/", draft_path="/draft/",
                   founders_path="/founders/", free_drafts=3, manage="")
    assert "Coming soon</span>" not in page and "aren't live yet" not in page
    assert 'href="/me/">See your games' in page and 'href="/draft/">Open Counter items' in page


def test_payment_panel_only_with_a_publishable_key(out, monkeypatch):
    page = build(out)
    assert "data-pay " not in page and "/assets/founders.js" not in page
    monkeypatch.setenv("DOTAWPA_STRIPE_PK", "pk_test_dummy")   # a fake test-mode key: nothing calls Stripe here
    page = build(out)
    assert "data-pay " in page and "/assets/founders.js" in page
    assert "Manage or cancel on your profile" in page


def test_copy_follows_the_site_rules(out):
    text = re.sub(r"<[^>]+>", " ", build(out)).lower()
    assert "tuned" not in text
    assert "caused" not in text and "causes it" in text   # only in "not proof it causes it"
    assert "linked to" in text


def test_premium_and_founders_pages_link_here(out):
    bs.build_premium()
    bs.build_founders()
    for path in ("premium", "founders"):
        page = (out / path / "index.html").read_text(encoding="utf-8")
        assert f'href="{gp.PATH}"' in page and all(name in page for name in NAMES), path


def test_locked_box_on_me_lists_what_it_adds(out):
    box = bs.report_block()
    for line in ("Build to Dota 2", "Timing goals", "Week by week progress", "Habit games and enemies", "Unlimited Counter items"):
        assert f"<b>{line}</b><span>: " in box, line


def test_stylesheet_is_shipped():
    assert "gopremium.css" in bs.STATIC_ASSETS
    assert (bs.SITE / "static" / "gopremium.css").exists()


def test_premium_page_leads_with_price_and_button_then_a_marked_sample(out, monkeypatch):
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", True)
    bs.build_premium()
    page = (out / "premium" / "index.html").read_text(encoding="utf-8")
    button = f'<a class="btn primary" href="{bs.FOUNDERS_PATH}">'
    assert page.index(bs.price_line()) < page.index(button) < page.index("pl-sample") < page.index('<table class="plans">')
    assert "Sample with a made-up game" in page and "gopremium.css" in page
    js = (bs.SITE / "static" / "reportcard.js").read_text(encoding="utf-8")
    assert re.search(r'const SUBTITLE = "([^"]+)"', js).group(1) in gp.profile_sample()


def test_plans_table_has_scope_headers_and_the_samples_match_the_report(out):
    bs.build_premium()
    page = (out / "premium" / "index.html").read_text(encoding="utf-8")
    table = page[page.index('<table class="plans">'):page.index("</table>")]
    assert "<th scope='row'>" in table and "<td>" not in table
    for sample in (gp.profile_sample(), gp.card_preview()):
        assert "Based on 5 item buys compared." in sample and gp.CARD_LINES in sample


def test_grade_claims_state_the_latest_20_limit(out):
    page = " ".join(build(out).split())
    assert "Every game graded" not in page and "a grade for every game" not in page
    assert "Your latest 20 games graded" in page
    assert "a grade for each of their latest 20 games" in page


def test_founders_page_says_the_configured_free_uses(out, monkeypatch):
    monkeypatch.setattr(bs, "FREE_DRAFTS", 7)
    bs.build_founders()
    assert "Free accounts get 7 a day." in (out / "founders" / "index.html").read_text(encoding="utf-8")
