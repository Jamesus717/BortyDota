"""Look fixes on /draft/, /grade/ and /counter/ (brief 109) that live in markup and CSS."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "site"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_recommend_is_described_by_the_reason_line():
    build = read("build_site.py")
    assert 'aria-describedby="go-why">Recommend items' in build and 'id="go-why"' in build


def test_grade_says_why_a_position_is_lit():
    assert 'id="g-pos-note"' in read("build_site.py")
    assert "most played role" in read("static/grade.js")


def test_counter_holds_room_and_spaces_the_role_select():
    css = read("static/site.css")
    assert ".my-heroes[hidden] { display: block !important; visibility: hidden; }" in css
    assert "[data-newhero] h2 { margin:" in css
