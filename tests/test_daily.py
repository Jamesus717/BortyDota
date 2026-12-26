"""The daily question (/daily/): which pairs may be asked, the day order, and the built page."""

import json

import build_site as bs
import daily

RULE = {"min_cost": 2000, "include": [], "exclude": []}
SD, K = 190, 250


def pairs(vs, costs):
    return daily.pairs(vs, costs, {"1"}, SD, K, RULE)


def two(a, b, costs=(3000, 3000), keys=("x", "y")):
    return pairs({keys[0]: {"1": a}, keys[1]: {"1": b}}, dict(zip(keys, costs)))


def test_a_clear_pair_is_asked():
    assert two((20, 2000), (0, 2000)) == {"1": [("x", "y")]}


def test_both_cells_need_1000_buys():
    assert two((40, 999), (0, 5000)) == {}
    assert two((40, 5000), (0, 999)) == {}


def test_gap_needs_one_and_a_half_points():
    assert two((14, 90000), (0, 90000)) == {}
    assert two((15, 90000), (0, 90000))


def test_gap_needs_two_standard_errors():
    # At today's spread 2 standard errors stay under 1.5 points from 1,000 buys, so a wider spread shows the rule.
    assert not daily.clear((16, 1000), (0, 1000), 300, K)    # 2 standard errors: about 2.1 points
    assert daily.clear((16, 20000), (0, 20000), 300, K)


def test_cost_within_a_quarter_and_no_cheap_items_or_boots():
    assert two((40, 2000), (0, 2000), costs=(3000, 4000))
    assert two((40, 2000), (0, 2000), costs=(2900, 4000)) == {}
    assert two((40, 2000), (0, 2000), costs=(1400, 1400)) == {}
    assert two((40, 2000), (0, 2000), keys=("travel_boots", "y")) == {}


def found(heroes, each=4):
    return {str(h): [(f"a{h}-{i}", f"b{i}") for i in range(each)] for h in range(heroes)}


def test_same_input_same_output_and_no_hero_twice_in_14_days_also_over_the_wrap():
    got = daily.questions(found(30))
    assert got == daily.questions(found(30)) and len(got) == 120
    heroes = [q[0] for q in got]
    for i in range(len(heroes)):
        window = [heroes[(i + j) % len(heroes)] for j in range(daily.HERO_GAP)]
        assert len(set(window)) == len(window)


def test_page_data_and_sitemap(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    assert bs.build_daily() == "/daily/"
    data = json.loads((tmp_path / "data" / "daily.json").read_text(encoding="utf-8"))
    for hero, a, b, x, n, y, m in data["q"]:
        assert hero in data["heroes"] and a in data["items"] and b in data["items"]
        assert abs(x - y) >= daily.MIN_GAP and min(n, m) >= daily.MIN_BUYS
    html = (tmp_path / "daily" / "index.html").read_text(encoding="utf-8")
    assert '<link rel="canonical" href="' in html and "not proof of cause" in html and "<noscript>" in html
    assert '<a href="/quiz/">' in html
    assert bs.build_quiz() == "/quiz/"
    quiz = (tmp_path / "quiz" / "index.html").read_text(encoding="utf-8")
    assert "<title>Dota 2 item quiz" in quiz and ">Dota 2 item quiz</h1>" in quiz
    assert "not proof of cause" in quiz and "<noscript>" in quiz and '<a href="/daily/">' in quiz


def test_answered_daily_shows_the_streak_and_one_next_step(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    bs.build_daily()
    after = (tmp_path / "daily" / "index.html").read_text(encoding="utf-8").split("data-dq-after", 1)[1].split("</section>")[0]
    assert after.count("btn primary") == 1 and f'href="{bs.GRADE_PATH}">Grade your last game</a>' in after
    assert after.index("dq-streak") < after.index("btn primary") < after.index("data-dq-copy")


def test_the_question_has_room_held_before_it_arrives_and_none_without_javascript(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    css = (bs.SITE / "static" / "daily.css").read_text(encoding="utf-8")
    for build, name in ((bs.build_daily, "daily"), (bs.build_quiz, "quiz")):
        build()
        html = (tmp_path / name / "index.html").read_text(encoding="utf-8")
        assert f"<noscript><style>[data-{name}] {{ display: none; }}</style>" in html
        assert f"[data-{name}] {{ min-height: " in css
    assert bs.DAILY_DONE_BOOT in (tmp_path / "daily" / "index.html").read_text(encoding="utf-8")
