"""Home page (2026-12-09 revamp): the win rate lies hook comes from the data, and the first screen keeps search and sign in."""

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def test_hook_rows_come_from_the_data():
    rows = bs.home_hook()
    if not rows:
        pytest.skip("no herobuild data")
    card = bs.home_hook_card()
    behind = next(c for c in bs.HB.item_file("rapier")["context"] if c["state"] == "behind")
    assert rows[0]["key"] == "rapier" and rows[0]["dw"] == behind["dw5"]
    for s in rows:
        assert bs.hb.signed(s["dw"]) in card and f'href="{bs.item_url(s["key"])}"' in card


def test_hook_drops_claims_the_export_no_longer_backs(monkeypatch):
    if not bs.HB:
        pytest.skip("no herobuild data")
    monkeypatch.setattr(bs.HB, "item_file", lambda key: {"context": [{"state": "behind", "dw5": 1.0, "lo": -1.0}]})
    assert bs.home_hook() == []
    assert bs.home_hook_card() == ""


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
    if bs.GAMES_REPORT_LIVE:
        assert 'href="/auth/steam/login" data-games-cta' in page
    else:
        assert 'href="/draft/"><span>Try the free counter build' in page and "data-games-cta" not in page
    for href in ("/heroes/", "/items/", bs.ITEM_TIER_LIST_PATH, "/draft/", bs.proof_page.PATH):
        assert f'href="{href}"' in page
    assert f"{bs.site_matches():,}" in page
    n = bs.site_matches()
    assert f'data-count="{n}">{n:,}</b> ranked' in page  # the headline total: the scope bar alone passes the line above
    assert '<link rel="canonical" href="' in page and 'name="description"' in page
    if bs.founders_cfg()["enabled"]:
        assert f'href="{bs.FOUNDERS_PATH}">What founders get' in page
        assert "data-founder-link" not in page.split("<main", 1)[1]  # the home links to the page, it doesn't charge
    if bs.cfg.get("cf_analytics_token"):
        assert "cloudflareinsights" in page


@pytest.mark.parametrize("live", [True, False])
def test_home_cta_follows_the_games_report_flag(monkeypatch, live):
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", live)
    cta = bs.home_cta()
    assert ("/auth/steam/login" in cta and "data-games-cta" in cta) is live
    assert ('href="/draft/"' in cta and "data-games-cta" not in cta) is not live


def test_underrated_copy_does_not_overclaim():
    lists = bs.myth_lists(bs.HOME_MIN_BUYS)
    assert "clearly gain" not in lists


def test_home_v2_puts_the_main_job_first_with_one_yellow_button(out):
    """Pick your hero comes before the explanation; search and sign in are outline buttons, so the only yellow
    button in the page body is "Full <hero> build" inside the build preview (one per hero, one shown at a time)."""
    hs = [{"name": f"Hero {i}", "slug": f"hero-{i}", "img": "/x.png", "buys": 1000 - i} for i in range(20)]
    bs.build_home(hs)
    main = (out / "index.html").read_text(encoding="utf-8").split("<main", 1)[1].split("</main>", 1)[0]
    assert main.index("Pick your hero") < main.index("A win rate can")
    assert main.count('<li><a class="pk') == bs.HOME_PICKS
    before_preview = main.split("data-hp-box", 1)[0]
    assert 'class="btn primary' not in before_preview
    assert main.count('class="btn primary') == main.count('class="hp-pane')
