"""/draft/ (Counter build): the empty page shows a labelled example result, in the same markup draft.js draws."""

import build_site as bs

D = {
    "heroes": [[8, "Juggernaut", "juggernaut", "/j.png"], [2, "Axe", "axe", "/a.png"], [26, "Lion", "lion", "/l.png"]],
    "items": {"bfury": ["Battle Fury", "/bf.png", 1], "black_king_bar": ["Black King Bar", "/bkb.png", 1],
              "armlet": ["Armlet of Mordiggian", "/arm.png", 1]},
}


def test_example_is_labelled_made_up_and_shows_every_sample_level():
    html = bs.draft_example(D)
    assert "Example with made-up numbers" in html
    assert "against Axe and Lion" in html
    for level in ("solid", "fair", "early"):   # the bars meter: three, two, one
        assert f'class="conf {level}"' in html
    assert "bought ~14 min" in html            # the buy minute on every row
    assert html.count('<li class="rec">') == 3
    assert "three for plenty, two for a fair sample, one for an early sign" in html


def test_example_uses_a_real_minus_sign_and_hero_names_as_alt_text():
    html = bs.draft_example(D)
    assert "−0.7" in html and 'alt="Axe"' in html


def test_example_drops_out_when_its_heroes_or_items_are_missing():
    assert bs.draft_example({**D, "items": {}}) == ""
    assert bs.draft_example({**D, "heroes": D["heroes"][:1]}) == ""


def test_try_link_is_the_example_lineup_as_a_share_link():
    html = bs.draft_try(D)
    assert 'href="/draft/?hero=juggernaut&amp;pos=1&amp;vs=axe,lion"' in html
    assert "Load Juggernaut against Axe and Lion" in html
    assert bs.draft_try({**D, "heroes": D["heroes"][:1]}) == ""
