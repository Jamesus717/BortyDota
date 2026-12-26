"""/draft/ (Counter build): the empty page shows a real example result, in the same markup draft.js draws."""

import re

import pytest

import build_site as bs

# draft.json row: [base, buys, raw dW, win rate, W at buy, minute]
D = {
    "heroes": [[8, "Juggernaut", "juggernaut", "/j.png"], [2, "Axe", "axe", "/a.png"], [26, "Lion", "lion", "/l.png"]],
    "items": {k: [k.upper(), f"/{k}.png"] for k in ("top", "second", "third", "fourth", "early", "thin")},
    "hero": {"8": {"top": [30, 4200, 0, 0, 0, 14], "second": [20, 240, 0, 0, 0, 24], "third": [9, 150, 0, 0, 0, 0],
                   "fourth": [1, 900, 0, 0, 0, 9], "early": [90, 60, 0, 0, 0, 19], "thin": [99, 29, 0, 0, 0, 5]}},
    "vs": {"top": {"2": [4, 200], "26": [8, 40]}, "third": {"2": [-7, 500]}, "second": {"26": [2, 300]}},
    "vsAvg": {},   # too few items here for a fair average
}


def test_example_is_the_top_three_the_page_would_answer():
    html = bs.draft_example(D, {"8": {"1": {"g": 500, "i": {"second": [60, 240]}}}}, {})
    assert "made-up" not in html and "Example from real games" in html
    assert "Juggernaut, Pos 1 Carry, against Axe and Lion" in html
    assert re.findall(r"<b>([A-Z]+)</b>", html) == ["SECOND", "TOP", "THIRD"]   # role number lifts SECOND; early and thin wait
    assert re.findall(r'class="rs \w*"><b>([^<]+)</b><span>all buys ([^<]+)<', html) == [
        ("+5.4%", "+5.2%"), ("+4.2%", "+3.0%"), ("+0.2%", "+0.9%")]   # SECOND: (240*60 + 60*20) / 300 = 52, +2 Lion
    assert "4,200 buys" in html and "bought ~14 min" in html and "all roles" in html
    assert 'class="ac helps weak"' in html and "−0.7%" in html and 'alt="Axe"' in html
    assert re.findall(r"<img[^>]*>([^<]+)</span>", html).count("+0.2%") == 0             # effects under 0.3 get no hero tag
    assert "other enemies +0.2%</span>" in html                                  # they show added together


def test_example_drops_out_when_the_data_cannot_answer_it():
    assert bs.draft_example({**D, "hero": {}}, {}, {}) == ""
    assert bs.draft_example({**D, "heroes": D["heroes"][:1]}, {}, {}) == ""


def test_try_link_is_the_example_lineup_as_a_share_link():
    html = bs.draft_try(D)
    assert 'href="/draft/?hero=juggernaut&amp;pos=1&amp;vs=axe,lion"' in html
    assert "Load Juggernaut against Axe and Lion" in html
    assert bs.draft_try({**D, "heroes": D["heroes"][:1]}) == ""


def test_build_without_node_stops_with_one_clear_line(monkeypatch):
    monkeypatch.setattr(bs, "DRAFT_VS", {"heroes": []})
    monkeypatch.setattr(bs.shutil, "which", lambda name: None)
    monkeypatch.setattr(bs.out_dir, "clear", lambda *a: pytest.fail("touched the output folder"))
    with pytest.raises(SystemExit, match="needs Node.js") as stop:
        bs.main()
    assert "\n" not in str(stop.value.code)


def test_ingame_file_holds_all_roles_and_only_the_usable_role_cells():
    hero = {"positions": {
        "all": {"items": [
            {"key": "bkb", "n": 500, "dw5": 1.87, "median_min": 20, "context": [{"state": "behind", "n": 502, "dw5": 0.29, "lo": -1, "hi": 1}]},
            {"key": "blink", "dw5": 0.5}, {"key": "none", "dw5": None}]},
        "1": {"items": [
            {"key": "bkb", "dw5": 2.1, "context": [{"state": "behind", "n": 100, "dw5": 0.4}, {"state": "ahead", "n": 99, "dw5": 3.0}]},
            {"key": "blink", "dw5": 0.7, "context": [{"state": "even", "n": 40, "dw5": 1.0}]}]},
        "5": {"items": []}}}
    assert bs.ingame_slim(hero) == {"all": {"bkb": [1.87, {"behind": [502, 0.29]}], "blink": [0.5, {}]},
                                    "1": {"bkb": [2.1, {"behind": [100, 0.4]}]}}


def test_playing_link_carries_the_hero_and_role():
    h = {"name": "Nature's Prophet", "slug": "natures-prophet"}
    assert bs.playing_link(h) == ('<a class="btn primary hbdraft" href="/draft/?hero=natures-prophet">'
                                  'Facing 5 enemies? Build against them</a>')
    assert 'href="/draft/?hero=natures-prophet&amp;pos=4"' in bs.playing_link(h, "4")
