"""The "your games" report: its build-time data and the /me/ page (maths: tests/report.test.mjs)."""

import json

import pytest

import build_site as bs
import report_data


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


DRAFT = {
    "items": {k: [k, "", 2000] for k in ("yasha", "manta", "treads", "rare")},
    "item_all": {"yasha": [1, 900], "manta": [1, 900], "treads": [1, 900], "rare": [1, 499]},
    "hero": {"8": {"yasha": [1, 100], "manta": [1, 99], "rare": [1, 900]}},
}
CONSTANTS = {"items": {
    "boots": {"id": 29},
    "yasha": {"id": 170, "components": ["blade_of_alacrity"]},
    "manta": {"id": 147, "components": ["yasha", "ultimate_orb"]},
    "treads": {"id": 63, "components": ["boots", "gloves"]},
    "rare": {"id": 7, "components": []},
}}
CURVES = {"item": {"yasha": [[14.2, 1.25, 0, 2, 300]], "rare": [[1, 1, 0, 2, 60]]},
          "hero_item": {"8:yasha": [[15, 2.0, 1, 3, 120]], "8:manta": [[20, 1.0, 0, 2, 60]]}}


def test_report_data_keeps_both_buy_floors():
    d = report_data.report_data(DRAFT, CONSTANTS, CURVES, 123, {"damage": ["manta", "unknown"], "farm": ["treads"]})
    assert (d["since"], d["min_item_buys"], d["min_hero_buys"]) == (123, 500, 100)
    assert d["ids"] == {"170": "yasha", "147": "manta", "63": "treads", "7": "rare"}
    assert d["parts"] == {"manta": ["yasha"]}
    assert d["roles"] == {"manta": "damage", "treads": "boots"}
    assert d["curves"]["item"] == {"yasha": [[14.2, 12, 300]]}          # rare: under 500 buys overall
    assert d["curves"]["hero_item"] == {"8:yasha": [[15, 20, 120]]}     # manta: under 100 on this hero


def test_role_strength_keeps_positions_with_enough_games():
    positions = {"14": {"all": {"games": 30810, "wr": 48.0, "lo": 47.5, "hi": 48.6},
                        "4": {"games": 11554, "share": 37.5, "wr": 47.51, "lo": 46.6, "hi": 48.4},
                        "1": {"games": 299, "wr": 47.8, "lo": 42.8, "hi": 52.9},
                        "5": {"games": 300, "wr": 51.0, "lo": None, "hi": 53.0}},
                 "8": {"1": {"games": 14755, "share": 97.0, "wr": 49.7, "lo": 48.9, "hi": 50.6}}}
    d = report_data.report_data(DRAFT, CONSTANTS, CURVES, 123, {}, positions)
    # "all" is not a position; pos 1 is under 300 games; pos 5 has no interval.
    # Juggernaut pos 1 holds 97% of games, so its build is the hero page itself (home = 1); Pudge has no home role.
    assert d["role_strength"] == {"8:1": [14755, 49.7, 48.9, 50.6, 1], "14:4": [11554, 47.5, 46.6, 48.4, 0]}
    assert report_data.report_data(DRAFT, CONSTANTS, CURVES, 123, {})["role_strength"] == {}


def test_role_strength_rows_match_the_pos_pages_the_site_builds():
    """usual.js roleHref links a row to /heroes/<slug>/pos-<n>/ unless it is home. That page exists only for an
    export role that isn't herobuild default_position, so every row must be an export role and home must be the
    default (the hero page itself)."""
    from herobuild import data as hbd
    positions = {"14": {"all": {"games": 30810}, "4": {"games": 11554, "share": 37.5, "wr": 47.5, "lo": 46.6, "hi": 48.4},
                        "5": {"games": 10769, "share": 35.0, "wr": 52.0, "lo": 51.0, "hi": 53.0}},
                 "8": {"all": {"games": 15200}, "1": {"games": 14755, "share": 97.0, "wr": 49.7, "lo": 48.9, "hi": 50.6},
                       "2": {"games": 445, "share": 3.0, "wr": 50.0, "lo": 45.0, "hi": 55.0}}}
    rs = report_data.role_strength(positions)
    assert set(rs) == {"14:4", "14:5", "8:1", "8:2"}
    for key, row in rs.items():
        hero, pos = key.split(":")
        built = dict(hbd.positions({"positions": positions[hero]}))
        default = hbd.default_position({"positions": positions[hero]})
        assert pos in built
        assert bool(row[4]) == (pos == default)
def test_pos_minutes_keep_the_floors_and_skip_all_roles():
    positions = {"8": {
        "all": {"items": [{"key": "yasha", "n": 900, "median_min": 18.0}]},
        "1": {"items": [{"key": "yasha", "n": 600, "median_min": 17.44}, {"key": "manta", "n": 600, "median_min": 22.0},
                        {"key": "rare", "n": 600, "median_min": 15.0}]},
        "2": {"items": [{"key": "yasha", "n": 99, "median_min": 20.0}]},
        "5": {"items": [{"key": "yasha", "n": 150, "median_min": None}]},
    }, "9": {"1": {"items": [{"key": "yasha", "n": 900, "median_min": 18.0}]}}}
    d = report_data.report_data(DRAFT, CONSTANTS, CURVES, 123, {}, positions)
    # manta: under 100 on the hero; rare: under 500 overall; pos 2: under 100 there; pos 5: no minute; hero 9: no rows
    assert d["pos_minutes"] == {"8:1:yasha": [17.4, 600]}
    assert report_data.report_data(DRAFT, CONSTANTS, CURVES, 123, {})["pos_minutes"] == {}


def test_item_roles_leave_scepter_out_and_list_each_item_once():
    roles = json.loads(bs.ITEM_ROLES.read_text(encoding="utf-8"))["roles"]
    listed = [k for keys in roles.values() for k in keys]
    assert len(listed) == len(set(listed))
    assert not {"ultimate_scepter", "ultimate_scepter_2", "refresher"} & set(listed)
    assert "monkey_king_bar" in roles["damage"] and "sphere" in roles["defence"] and "radiance" in roles["farm"]
    assert "manta" in roles["damage"] and "nullifier" in roles["control"]
    if bs.DRAFT.exists():
        known = json.loads(bs.DRAFT.read_text(encoding="utf-8"))["items"]
        assert set(listed) <= set(known)


def test_me_page_has_the_report_and_one_founder_button_per_state(out, monkeypatch):
    monkeypatch.setitem(bs.cfg, "founders", {"enabled": True, "price": "£2/mo", "limit": 50, "payment_url": "https://buy.example.com/abc"})
    bs.build_me()
    page = (out / "me" / "index.html").read_text(encoding="utf-8")
    assert "Your games report" in page and "data-report-locked" in page
    assert 'data-where="report"' in page and "data-founder-link" in page
    scripts = [page.index(f"/assets/{n}.js") for n in ("draft", "report", "reportcard", "heropool", "goals", "progress", "me")]
    assert scripts == sorted(scripts)
    # signed-out visitors don't run or download the report: me.js loads it after sign-in
    for n in ("draft", "usual", "report", "reportcard", "behind", "heropool", "newhero", "goals", "progress"):
        assert f'<script type="text/plain" data-me-late src="/assets/{n}.js' in page
        assert f'<script src="/assets/{n}.js' not in page
    assert "/assets/reportcard.css" in page and "/assets/heropool.css" in page
    assert {"reportcard.js", "reportcard.css", "heropool.js", "heropool.css", "goals.js", "goals.css", "progress.js", "progress.css"} <= set(bs.STATIC_ASSETS)
    assert "not proof an item caused anything" in page
    assert "actually added" not in page and "you lost" not in page.lower()


def test_real_report_data_builds(out):
    if not (bs.DRAFT.exists() and bs.HB):
        pytest.skip("no draft.json or 7.42a constants")
    assert bs.build_report_data()
    d = json.loads((out / "data" / "report.json").read_text(encoding="utf-8"))
    assert d["ids"]["1"] == "blink" and d["curves"]["item"] and d["since"] > 1_700_000_000
    rs = d["role_strength"]
    assert rs and all(v[0] >= report_data.MIN_ROLE_GAMES and v[2] <= v[1] <= v[3] for v in rs.values())
    assert rs["8:1"][4] == 1 and sum(v[4] for k, v in rs.items() if k.startswith("8:")) == 1
    assert len(json.dumps(rs)) < 30_000
    assert d["pos_minutes"] and all(len(k.split(":")) == 3 for k in d["pos_minutes"])
    assert len(json.dumps(d["pos_minutes"], separators=(",", ":"))) < 250_000


def test_privacy_page_says_what_the_report_keeps(out):
    bs.build_privacy()
    page = (out / "privacy" / "index.html").read_text(encoding="utf-8")
    for must in ("Your games report", "STRATZ", "30 days"):
        assert must in page
    assert "so your hero pool grows" in page and "at most 200" in page


def test_report_asks_for_changes_only_when_the_build_wrote_the_file(out):
    assert "data-changes" not in bs.report_block()
    (out / "data").mkdir()
    (out / "data" / "changes.json").write_text("{}", encoding="utf-8")
    assert " data-report data-changes " in bs.report_block()


def test_report_data_carries_bin_edges_only_when_they_match():
    edges = {"item": {"yasha": [[14, 16]]}, "hero_item": {"8:yasha": []}}
    d = report_data.report_data(DRAFT, CONSTANTS, {**CURVES, "edges": edges}, 123, {})
    assert d["curves"]["item"]["yasha"] == [[14.2, 12, 300, [14, 16]]]
    assert d["curves"]["hero_item"]["8:yasha"] == [[15, 20, 120]]
