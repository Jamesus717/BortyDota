"""Small fixes: the go-premium grade sample, the counter build share card, the /draft/ heading order."""

import re

import pytest

import build_site as bs
import go_premium as gp


def test_sample_card_uses_the_grade_page_sentences():
    card = gp.card_preview()
    js = (bs.SITE / "static" / "reportcard.js").read_text(encoding="utf-8")
    subtitle = re.search(r'const SUBTITLE = "([^"]+)"', js).group(1)
    assert subtitle in card
    assert card.count("against these heroes") == 3 and "against these enemies" not in card.lower()


@pytest.fixture
def draft(tmp_path, monkeypatch):
    if not bs.DRAFT.exists():
        pytest.skip("no draft.json")
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return bs.hb.read_json(bs.DRAFT)


def test_draft_headings_never_skip_a_level(draft, tmp_path):
    bs.build_draft()
    page = (tmp_path / "draft" / "index.html").read_text(encoding="utf-8")
    levels = [int(n) for n in re.findall(r"<h([1-6])[ >]", page)]
    assert levels[0] == 1 and all(b <= a + 1 for a, b in zip(levels, levels[1:])), levels


def test_draft_share_card_is_a_top_pick_against_five(draft, monkeypatch):
    names = [h[1] for h in draft["heroes"]]
    drawn = {}
    monkeypatch.setattr(bs, "SHARE_IMAGES", True)
    monkeypatch.setattr(bs.share_card, "available", lambda fonts: True)
    monkeypatch.setattr(bs.share_card, "cached", lambda kind, facts, *a: drawn.update(facts, kind=kind))
    for hero in names:  # the first hero with an item that adds win chance against the next five
        vs = tuple(n for n in names if n != hero)[:5]
        monkeypatch.setattr(bs, "DRAFT_CARD_EXAMPLE", (hero, "1", vs))
        url, alt = bs.draft_share_image()
        if url:
            break
    assert url == "/draft/share-card.png" and drawn["kind"] == "story"
    assert drawn["question"] == "Enemy picked 5 heroes? See what to buy"
    assert " +" in drawn["big"] and all(v in drawn["caption"] for v in vs)
    monkeypatch.setattr(bs, "DRAFT_CARD_EXAMPLE", ("Nobody", "1", vs))
    assert bs.draft_share_image() == ("", "")


def test_timings_tools_take_their_space_before_the_table_is_drawn(full_site):
    """site.js unhiding them later pushed the table down 219px on phones (layout shift 0.108)."""
    page = (full_site / "timings" / "index.html").read_text(encoding="utf-8")
    assert re.search(r'data-count aria-live="polite"></span></div>'
                     r'<script>document\.currentScript\.previousElementSibling\.hidden = false</script>\s*<table class="thub"', page)
