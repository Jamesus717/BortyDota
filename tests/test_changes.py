"""site/changes.py and the DOTAWPA_PREVIOUS build option."""
from __future__ import annotations

import json

import pytest

import build_site as bs
import changes

RULE = {"min_cost": 2000, "include": [], "exclude": []}


def data(rows: dict, date: str = "2026-12-08", patch: str = "7.42a") -> dict:
    """draft.json with one hero ("1"); rows = {item: (value, buys)}."""
    return {"generated": date + "T10:00:00+00:00", "scope": {"patch": patch}, "method": {"k_hero": 60},
            "items": {k: [k, "", 1500 if k == "cheap" else 4000] for k in rows},
            "hero": {"1": {k: [v, n] for k, (v, n) in rows.items()}}}


def diff(old: dict, new: dict):
    return changes.diff(data(old), data(new, "2026-12-20", "7.42b"), 190, RULE)


def test_row_dates_and_patches():
    out = diff({"bkb": (10, 5000)}, {"bkb": (30, 6000)})
    assert out == {"old": "2026-12-08", "new": "2026-12-20", "patch": ["7.42a", "7.42b"],
                   "heroes": {"1": {"up": [["bkb", 10, 30, 5000, 6000]], "down": []}}}


def test_both_sides_need_100_buys():
    assert diff({"a": (0, 99)}, {"a": (200, 5000)})["heroes"] == {}
    assert diff({"a": (0, 5000)}, {"a": (200, 99)})["heroes"] == {}
    assert diff({"a": (0, 100)}, {"a": (200, 100)})["heroes"]


def test_move_needs_half_a_point():
    assert diff({"a": (0, 10**6)}, {"a": (4, 10**6)})["heroes"] == {}
    assert diff({"a": (0, 10**6)}, {"a": (-5, 10**6)})["heroes"]


def test_move_needs_three_times_both_sides_noise():
    # 1,000 buys a side: noise of the difference 8.0 tenths, so 24.1 is the bar
    assert diff({"a": (0, 1000)}, {"a": (24, 1000)})["heroes"] == {}
    assert diff({"a": (0, 1000)}, {"a": (25, 1000)})["heroes"]
    # the same move passes with a solid old side only if the new side is solid too
    assert diff({"a": (0, 10**6)}, {"a": (20, 1000)})["heroes"]
    assert diff({"a": (0, 10**6)}, {"a": (20, 300)})["heroes"] == {}


def test_cheap_and_new_items_are_out():
    assert diff({"cheap": (0, 10**6)}, {"cheap": (50, 10**6), "fresh": (50, 10**6)})["heroes"] == {}


def test_three_a_side_biggest_first():
    moves = {"a": 10, "b": 40, "c": 30, "d": 20, "e": -10, "f": -40, "g": -30, "h": -20}
    hero = diff({k: (0, 10**6) for k in moves}, {k: (v, 10**6) for k, v in moves.items()})["heroes"]["1"]
    assert [r[0] for r in hero["up"]] == ["b", "c", "d"]
    assert [r[0] for r in hero["down"]] == ["f", "g", "h"]


def test_not_newer_is_none():
    assert changes.diff(data({}), data({}), 190, RULE) is None
    assert changes.diff(data({}, "2026-12-20"), data({}), 190, RULE) is None


def test_worst_case_is_under_60_kb():
    rows = {f"helm_of_the_dominator_{i}": (-100 if i % 2 else 100, 999999) for i in range(6)}
    old, new = data({k: (0, n) for k, (_, n) in rows.items()}), data(rows, "2026-12-20")
    for d in (old, new):
        d["hero"] = {str(h): d["hero"]["1"] for h in range(1, 151)}
    out = changes.diff(old, new, 190, RULE)
    assert len(out["heroes"]) == 150
    assert len(json.dumps(out, separators=(",", ":"))) < 60_000


def test_build_option(tmp_path, monkeypatch):
    out = tmp_path / "site"
    (out / "data").mkdir(parents=True)
    new = data({"bkb": (30, 6000)}, "2026-12-20")
    monkeypatch.setattr(bs, "OUT", out)
    previous = tmp_path / "previous"
    previous.mkdir()
    file = out / "data" / "changes.json"
    monkeypatch.delenv("DOTAWPA_PREVIOUS", raising=False)
    bs.build_changes(new)
    monkeypatch.setenv("DOTAWPA_PREVIOUS", str(previous))
    bs.build_changes(new)   # folder without draft.json
    (previous / "draft.json").write_text(json.dumps(data({"bkb": (0, 5000)}, "2026-12-20")), encoding="utf-8")
    bs.build_changes(new)   # same date
    assert list((out / "data").iterdir()) == []
    (previous / "draft.json").write_text(json.dumps(data({"bkb": (0, 5000)})), encoding="utf-8")
    bs.build_changes(new)
    assert json.loads(file.read_text(encoding="utf-8"))["heroes"]["1"]["up"] == [["bkb", 0, 30, 5000, 6000]]


@pytest.mark.parametrize("broken", [
    '{"generated": "2026-12-0', "not json", "[]", "{}", "null",
    json.dumps({**data({"bkb": (0, 5000)}), "method": {}}),
    json.dumps({**data({"bkb": (0, 5000)}), "hero": {"1": []}}),
    json.dumps({**data({"bkb": (0, 5000)}), "hero": {"1": {"bkb": [0]}}}),
])
def test_broken_previous_warns_and_leaves_no_file(broken, tmp_path, monkeypatch, capsys):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "changes.json").write_text("stale", encoding="utf-8")
    (tmp_path / "draft.json").write_text(broken, encoding="utf-8")
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setenv("DOTAWPA_PREVIOUS", str(tmp_path))
    bs.build_changes(data({"bkb": (30, 6000)}, "2026-12-20"))
    assert list((tmp_path / "data").iterdir()) == []
    assert capsys.readouterr().out.count("\n") == 1


def test_no_option_removes_an_old_file(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "changes.json").write_text("stale", encoding="utf-8")
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.delenv("DOTAWPA_PREVIOUS", raising=False)
    bs.build_changes(data({}))
    assert list((tmp_path / "data").iterdir()) == []


def test_broken_new_data_still_fails(tmp_path, monkeypatch):
    (tmp_path / "draft.json").write_text(json.dumps(data({"bkb": (0, 5000)})), encoding="utf-8")
    monkeypatch.setenv("DOTAWPA_PREVIOUS", str(tmp_path))
    monkeypatch.setattr(bs, "OUT", tmp_path)
    with pytest.raises(KeyError):
        bs.build_changes({"generated": "2026-12-20"})


@pytest.mark.skipif(not bs.DRAFT.exists(), reason="needs web/public/stats/draft.json")
def test_draft_build_is_byte_identical_without_a_usable_previous(tmp_path, monkeypatch):
    def built(name: str, previous) -> dict:
        out = tmp_path / name
        out.mkdir()
        monkeypatch.setattr(bs, "OUT", out)
        if previous:
            monkeypatch.setenv("DOTAWPA_PREVIOUS", str(previous))
        else:
            monkeypatch.delenv("DOTAWPA_PREVIOUS", raising=False)
        bs.build_draft()
        return {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}

    plain = built("plain", None)
    assert "data/draft.json" in plain and "data/changes.json" not in plain
    assert built("missing", tmp_path / "nowhere") == plain
    assert built("same-date", bs.DRAFT.parent) == plain
    older = tmp_path / "old-export"
    older.mkdir()
    old = {**json.loads(bs.DRAFT.read_text(encoding="utf-8")), "generated": "2000-01-01"}
    (older / "draft.json").write_text(json.dumps(old), encoding="utf-8")
    with_file = built("older", older)
    assert with_file.pop("data/changes.json")
    assert with_file == plain
