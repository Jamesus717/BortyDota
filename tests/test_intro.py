"""First-visit intro and site tour (D2, docs/design/intro-concepts.md): what build_site.py puts in the pages.
The behaviour (once only, skip, reduced motion, replay) is tested in tests/intro.test.mjs."""

import gzip
import json
import re

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


HEROES = [{"name": "Sniper", "slug": "sniper", "img": "/x.png", "buys": 10}]


def home(out) -> str:
    bs.build_home(HEROES)
    return (out / "index.html").read_text(encoding="utf-8")


def test_brand_words_come_from_one_place_in_the_config():
    assert bs.cfg["brand_spaced"] == bs.BRAND_SPACED
    assert bs.cfg["slogan"] == bs.SLOGAN
    layer = bs.intro_layer()
    assert "Welcome to" in layer and bs.e(bs.SLOGAN) in layer
    words = re.sub(r"<[^>]+>", "", layer.split('class="in-brand" translate="no">', 1)[1].split("</p>", 1)[0])
    assert words == bs.BRAND_SPACED
    if bs.INTRO_CFG.get("signature"):
        assert bs.e(bs.INTRO_CFG["signature"]) in layer


def test_slogan_makes_no_promise_it_cannot_keep():
    for word in ("guarantee", "always win", "never lose", "win every"):
        assert word not in bs.SLOGAN.lower()


def test_home_inlines_the_boot_and_never_blocks_the_page(out):
    page = home(out)
    head = page.split("</head>", 1)[0]
    if bs.INTRO_CFG["enabled"]:
        assert f"<script>{bs.intro_boot()}</script>" in head
        assert "dotawpa.intro" in head
    assert '<script src="/assets/intro.js' in head and re.search(r'<script src="/assets/intro\.js[^"]*" defer>', head)
    assert re.search(r'<link rel="stylesheet" href="/assets/intro\.css', head)
    assert "/*" not in bs.intro_boot(), "comments stripped from the inline boot"


def test_skip_is_a_real_button_and_the_animation_is_hidden_from_screen_readers(out):
    if not bs.INTRO_CFG["enabled"]:
        pytest.skip("intro off")
    page = home(out)
    assert '<button class="in-skip" type="button" data-intro-skip>' in page
    assert '<div class="in-stage" aria-hidden="true">' in page
    assert page.index('class="intro"') > page.index("<main"), "the layer comes after the page, not over its markup"
    for tag in ("<audio", "<video", "autoplay"):
        assert tag not in page.split('class="intro"', 1)[1]


def test_the_intro_stays_on_the_home_page(out):
    home(out)
    bs.page("/x/", "X", "x", "<h1>X</h1>")
    other = (out / "x" / "index.html").read_text(encoding="utf-8")
    assert "dotawpa.intro" not in other and "intro.js" not in other and 'id="tour-data"' not in other


def test_every_page_has_the_site_tour_button(out):
    bs.page("/x/", "X", "x", "<h1>X</h1>")
    other = (out / "x" / "index.html").read_text(encoding="utf-8")
    assert f'<a class="tourbtn" href="{bs.TOUR_PATH}" data-tour-open>Site tour</a>' in other
    assert bs.TOUR_PATH == "/?guide=1"
    assert other.count("data-tour-open") == 1


def test_tour_has_4_to_6_steps_with_real_targets(out):
    page = home(out)
    blob = page.split('<script type="application/json" id="tour-data">', 1)[1].split("</script>", 1)[0]
    data = json.loads(blob)
    steps = data["steps"]
    assert 4 <= len(steps) <= 6
    assert steps[0]["h"] == "Find your hero" and steps[-1]["h"] == "Find your way around"
    for s in steps:
        assert s["h"] and s["t"] and len(s["t"]) <= 220, s["h"]
        assert s["at"] and all(isinstance(sel, str) and sel for sel, _alt in s["at"])
    # Every desktop target exists in the built home (the sidebar and the menu button are in every page).
    for sel in ("home-search", "data-hp-box", "r-core", "pick-grid", 'class="side-panel"', "data-tour-open", "data-menu"):
        assert sel in page, sel
    if bs.founders_cfg()["enabled"]:
        prem = next(s for s in steps if s["h"] == "Free, or founder")
        assert bs.founders_cfg()["price"] in prem["t"] and "stays free" in prem["t"]
    offer = data["offer"]
    assert offer["go"] == "Take the 30-second tour" and offer["no"] == "No thanks"
    assert offer["calm_h"] == f"Welcome to {bs.BRAND_SPACED}" and offer["calm_t"] == bs.SLOGAN


def test_report_step_follows_whether_the_report_is_live(monkeypatch):
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", False)
    assert all(s["h"] != "Your games, graded" for s in bs.tour_steps())
    monkeypatch.setattr(bs, "GAMES_REPORT_LIVE", True)
    step = next(s for s in bs.tour_steps() if s["h"] == "Your games, graded")
    assert "Sign in with Steam" in step["t"]


def test_tour_json_cannot_close_its_script_tag(monkeypatch):
    monkeypatch.setattr(bs, "SLOGAN", "</script><b>x")
    blob = bs.tour_data()
    assert blob.count("</script>") == 1 and blob.endswith("</script>")
    inner = blob.split('id="tour-data">', 1)[1][: -len("</script>")]
    assert json.loads(inner)["offer"]["calm_t"] == "</script><b>x"


def test_intro_off_in_the_config_drops_the_animation_but_keeps_the_tour(monkeypatch, out):
    monkeypatch.setitem(bs.INTRO_CFG, "enabled", False)
    page = home(out)
    assert "dotawpa.intro" not in page.split("</head>", 1)[0]
    assert 'class="intro"' not in page
    assert 'id="tour-data"' in page and json.loads(
        page.split('id="tour-data">', 1)[1].split("</script>", 1)[0])["intro"] is False


def test_assets_ship_and_stay_inside_the_15kb_budget():
    assert "intro.js" in bs.STATIC_ASSETS and "intro.css" in bs.STATIC_ASSETS
    static = bs.SITE / "static"
    gz = sum(len(gzip.compress((static / f).read_bytes(), 9)) for f in ("intro.js", "intro.css"))
    gz += len(gzip.compress(bs.intro_boot().encode(), 9))
    assert gz < 15_000, f"{gz} bytes gzipped"
    assert len(bs.intro_boot()) < 2_000, "the inline boot stays tiny"
