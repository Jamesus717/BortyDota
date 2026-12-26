"""Guards against pages jumping while they load (browser CLS itself is not measured in CI)."""

import re

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()  # build_search writes its index there
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def test_every_image_has_a_size_and_late_changes_happen_while_parsing(out):
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])][:2]
    bs.build_hero(heroes[0], {}, heroes)
    bs.build_items()
    bs.build_search(heroes)
    pages = {f: f.read_text(encoding="utf-8") for f in out.rglob("*.html")}
    images = [tag for page in pages.values() for tag in re.findall(r"<img\b[^>]*>", page)]
    assert images and not [t for t in images if " width=" not in t or " height=" not in t]
    for page in pages.values():
        assert page.count("data-wide-open>") == page.count(bs.OPEN_WIDE)
        assert len(re.findall(r'rel="preload" href="/assets/fonts/', page)) == 3
    assert bs.SEARCH_BOOT in pages[out / "search" / "index.html"]


def test_web_fonts_have_fallbacks_of_the_same_shape():
    css = (bs.SITE / "static" / "site.css").read_text(encoding="utf-8")
    for fam in ("Plex Arial", "Plex Roboto", "Unbounded Arial", "Unbounded Roboto"):
        assert re.search(rf'@font-face {{ font-family: "{fam}";[^}}]*size-adjust', css)
        assert css.count(f'"{fam}"') > 1, f"{fam} is declared but not used"
    assert all("font-display: optional" in f for f in re.findall(r'@font-face { font-family: "(?:IBM Plex Sans|Unbounded)";[^}]*}', css))


def test_phone_folds_and_calm_motion(monkeypatch):
    monkeypatch.setattr(bs, "proof_body", lambda path: "built")  # proof.json is not in git, so it may be missing
    css = "".join((bs.SITE / "static" / f).read_text(encoding="utf-8") for f in ("site.css", "fix.css"))
    calm = re.search(r"@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{[^}]*\}", css)[0]
    assert "animation-duration: 0.01ms !important" in calm and "transition-duration: 0.01ms !important" in calm
    assert 'img[src*="/dota_react/items/"] { object-fit: contain; }' in css
    steps = bs.home_trust(1, 1, 60)
    assert "data-wide-open>" in steps and bs.OPEN_WIDE in steps and "Can you trust it?" in steps


def test_rows_in_a_closed_fold_skip_styling_and_an_open_fold_is_left_alone():
    css = (bs.SITE / "static" / "fix.css").read_text(encoding="utf-8")
    assert ".ifold:not([open]) tr { content-visibility: auto; }" in css
    assert css.count("content-visibility") == 1  # that rule and nothing else: no open table gets it


def test_tier_search_holds_its_room_before_site_js():
    css = "".join((bs.SITE / "static" / f).read_text(encoding="utf-8") for f in ("jarvis.css", "sort.css"))
    assert ".js .tools[data-tier-search][hidden] { display: flex !important; visibility: hidden; }" in css
    assert ".tools[data-tier-search] [data-count] { min-height: 1lh; }" in css
    assert ".tools[data-tier-search] + p:empty { position: absolute; }" in css   # site.js's "nothing found" line
    assert "th:not(.sortable, .col-bar, [data-nosort], :empty)::after" in css   # sort.js's arrow
