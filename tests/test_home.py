"""Home page: headline, search, pick a hero, then a few tools and the links that explain the numbers."""

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def test_home_leaves_out_the_skipped_items(out):
    bs.build_home([{"name": "Sniper", "slug": "sniper", "img": "/x.png", "buys": 10}])
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "Soul Booster" not in page and "Battle Fury" not in page


def test_home_page_keeps_search_sign_in_paths_and_page_basics(out):
    hs = [{"name": "Sniper", "slug": "sniper", "img": "/x.png", "buys": 10}]
    bs.build_home(hs)
    page = (out / "index.html").read_text(encoding="utf-8")
    assert '<a class="skip" href="#main">' in page
    assert 'action="/search/"' in page and 'id="home-q"' in page and "data-site-search" in page
    for href in ("/heroes/", "/items/", bs.ITEM_TIER_LIST_PATH, "/draft/", bs.METHOD_PATH, bs.proof_page.PATH):
        assert f'href="{href}"' in page
    assert f"{bs.site_matches():,}" in page
    assert '<link rel="canonical" href="' in page and 'name="description"' in page
    if bs.founders_cfg()["enabled"]:
        assert f'href="{bs.FOUNDERS_PATH}">What founders get' in page
        assert "data-founder-link" not in page.split("<main", 1)[1]  # the home links to the page, it doesn't charge
    if bs.cfg.get("cf_analytics_token"):
        assert "cloudflareinsights" in page


def test_underrated_copy_does_not_overclaim():
    lists = bs.myth_lists(bs.HOME_MIN_BUYS)
    assert "clearly gain" not in lists


def test_home_v2_puts_the_main_job_first_with_one_yellow_button(out):
    """Pick your hero comes before the explanation; search is an outline button, so the only yellow
    button in the page body is "Full <hero> build" inside the build preview (one per hero, one shown at a time)."""
    hs = [{"name": f"Hero {i}", "slug": f"hero-{i}", "img": "/x.png", "buys": 1000 - i} for i in range(20)]
    bs.build_home(hs)
    main = (out / "index.html").read_text(encoding="utf-8").split("<main", 1)[1].split("</main>", 1)[0]
    assert main.index("home-q") < main.index("Pick your hero") < main.index("Why not win rate?")
    assert main.count('<li><a class="pk') == bs.HOME_PICKS
    before_preview = main.split("data-hp-box", 1)[0]
    assert 'class="btn primary' not in before_preview
    assert main.count('class="btn primary') == main.count('class="hp-pane')
