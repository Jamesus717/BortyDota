"""Four small look fixes: item names on /heroes/, verdict before Compare links, caveat order on /timings/."""

from test_herobuild_indexpage import FakeStats, ix



def test_best_item_name_is_written_in_the_hero_tile(monkeypatch):
    monkeypatch.setattr(ix, "clear_best", lambda stats, block: {"key": "bf", "dw5": 2.0, "lo": 1.0, "hi": 3.0, "n": 900})
    html = ix.hero_grid(FakeStats(), "all")
    assert '<span class="hbiname">Bf</span>' in html and 'alt="" title="Bf"' in html


def test_timings_has_one_short_line_on_top_and_the_whole_caveat_below(full_site):
    page = (full_site / "timings" / "index.html").read_text(encoding="utf-8")
    top, _, below = page.partition('<table class="thub"')
    assert "not proof that buying then wins." in top and "marked “also”" not in top
    for part in ("(the middle buy)", "It shows what players did", "marked “also”", "over all roles"):
        assert part in below


def test_compare_links_follow_the_verdict(full_site):
    linked = [p.read_text(encoding="utf-8") for p in (full_site / "items").glob("*/index.html")]
    linked = [p for p in linked if 'Compare with another item' in p and 'class="iv-eg"' in p]
    assert all(p.index('class="iv-eg"') < p.index('Compare with another item') for p in linked)
    assert linked  # or the check above proves nothing
