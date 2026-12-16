"""Early new-hero export (pipeline/export_new_hero.py) on a tiny made-up dataset in tmp_path."""

from __future__ import annotations

import json

import pandas as pd
import pytest

import export_new_hero as enh
import export_v2 as ev
from test_export_v2 import make_match, p_rad, write_dataset

HERO = 150


def hero_match(mid: int, radiant_win: bool, logs: dict[int, list[dict]]) -> dict:
    """Slot 0 plays the new hero; the other nine are heroes 2..10."""
    m = make_match(mid, radiant_win, logs)
    m["players"][0]["hero_id"] = HERO
    m["players"][0]["ability_upgrades_arr"] = []
    return m


def matches() -> list[dict]:
    return [
        hero_match(1, True, {0: [{"time": 130, "key": "magic_wand"}, {"time": 1000, "key": "black_king_bar"}],
                             128: [{"time": 300, "key": "magic_wand"}]}),         # Dire wand: not the hero's
        hero_match(2, False, {0: [{"time": 400, "key": "magic_wand"}]}),
        hero_match(3, True, {0: [{"time": 700, "key": "magic_wand"}, {"time": 900, "key": "black_king_bar"}]}),
    ]


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "ITEM_ROW_MIN", 1)   # three games: let every item through
    data, config = write_dataset(tmp_path, matches())
    heroes = json.loads((data / "constants" / "heroes.json").read_text(encoding="utf-8"))
    heroes[str(HERO)] = {"id": HERO, "name": "npc_dota_hero_bex", "localized_name": "Bex", "primary_attr": "int",
                         "roles": ["Support"], "img": "/bex.png"}
    (data / "constants" / "heroes.json").write_text(json.dumps(heroes), encoding="utf-8")
    (data / "wpa" / "scored_actions.csv").unlink()   # the new-hero folder has no cross-fit scores
    return data, config


def test_payload_is_early_and_only_the_hero(dataset):
    out = enh.payload(ev.Data(*dataset), HERO)
    assert out["early"] is True and out["hero_id"] == HERO and out["hero"] == "Bex"
    assert out["games"] == 3 and out["sample"]["games"] == 3 and out["sample"]["wins"] == 2
    wand = next(r for r in out["items"] if r["key"] == "magic_wand")
    assert wand["n"] == 3                               # the Dire player's wand in game 1 is not counted
    assert wand["median_min"] == pytest.approx(400 / 60, abs=0.05)
    assert wand["dw5"] == pytest.approx(5.0, abs=0.01)  # made-up model adds 1 point a minute for Radiant
    assert wand["verdict"] == "thin" and wand["verdict_label"] == "Too few games"
    assert wand["name"] == "Magic Wand"
    assert [r["key"] for r in out["first_core"]] == []  # under FIRST_CORE_MIN games


def test_first_core_and_its_floor(dataset):
    d = ev.Data(*dataset)
    buys = d.buys[d.buys["hero"] == HERO]
    rows = enh.first_core_rows(buys, 3, min_games=1)
    assert [(r["key"], r["n"]) for r in rows] == [("black_king_bar", 2)]
    assert rows[0]["buy_rate"] == pytest.approx(66.7)
    assert enh.first_core_rows(buys, 3, min_games=3) == []


def test_skills_say_so_when_missing(dataset):
    out = enh.payload(ev.Data(*dataset), HERO)
    assert out["skills"]["max_order"] == [] and "not in the data" in out["skills"]["note"]


def test_no_games_for_the_hero_stops(dataset):
    with pytest.raises(SystemExit):
        enh.payload(ev.Data(*dataset), 999)


@pytest.mark.parametrize("n,lo,hi,want", [
    (99, 1.0, 3.0, "thin"),      # under the site's 100-buy floor: no verdict
    (100, 0.1, 3.0, "helps"),
    (100, -3.0, -0.1, "hurts"),
    (100, -1.0, 1.0, "unsure"),
    (500, None, None, "thin"),
])
def test_verdict_states_match_the_site(n, lo, hi, want):
    r = enh.item_row({"key": "x", "n": n, "dw5": 1.0, "lo": lo, "hi": hi})
    assert r["verdict"] == want
    assert r["verdict_label"] == {"helps": "Clearly helps", "hurts": "Clearly hurts", "unsure": "Not sure yet",
                                  "thin": "Too few games"}[want]


def test_minute_wp_scores_only_new_games(dataset, monkeypatch):
    data, _ = dataset
    path = data / "wpa" / "minute_wp.csv"
    wp = pd.read_csv(path)
    wp[wp["match_id"] != 3].to_csv(path, index=False)          # game 3 not scored yet
    seen = {}

    def fake_frame(paths, constants):
        seen["ids"] = [p.stem for p in paths]
        return pd.DataFrame({"match_id": [3, 3], "snapshot_time": [0, 60]}), {}

    monkeypatch.setattr(enh, "snapshot_frame", fake_frame)
    monkeypatch.setattr(enh, "score_minutes",
                        lambda frame, art: frame.assign(p_radiant=[p_rad(0), p_rad(1)]))
    new, total, rejected = enh.update_minute_wp(data, artifact={"stub": True})
    assert seen["ids"] == ["3"] and (new, total, rejected) == (1, 3, {})
    assert enh.update_minute_wp(data, artifact=None) == (0, 3, {})   # nothing left: no model needed


def test_unscored_games_without_a_model_stop(dataset):
    data, _ = dataset
    (data / "wpa" / "minute_wp.csv").unlink()
    with pytest.raises(SystemExit):
        enh.update_minute_wp(data, artifact=None)


def test_main_writes_the_file(dataset, tmp_path):
    data, config = dataset
    out = tmp_path / "new_hero_items.json"
    assert enh.main(["--hero", str(HERO), "--data", str(data), "--config", str(config), "--out", str(out)]) == 0
    obj = json.loads(out.read_text(encoding="utf-8"))
    assert obj["early"] is True and obj["games"] == 3
    assert {r["key"] for r in obj["items"]} == {"magic_wand", "black_king_bar"}
    assert "match_id" not in out.read_text(encoding="utf-8")   # aggregates only


def test_manifest_ids_keep_accepted_focus_games_only():
    lines = [json.dumps({"match_id": 1, "accepted": True, "focus_hero": HERO}),
             json.dumps({"match_id": 2, "accepted": False, "focus_hero": HERO}),
             json.dumps({"match_id": 3, "accepted": True, "focus_hero": 99}),
             json.dumps({"match_id": 4, "accepted": True}), "not json"]
    assert enh.manifest_ids(lines, HERO) == {1}


def test_extract_games_keeps_only_plain_match_files(tmp_path):
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name in ("123.json", "../evil.json", "sub/456.json", "notes.txt"):
            body = b"{}"
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    buf.seek(0)
    dest = tmp_path / "m"
    dest.mkdir()
    assert enh.extract_games(buf, dest) == 1
    assert [p.name for p in dest.iterdir()] == ["123.json"]
    assert not (tmp_path / "evil.json").exists()


def test_same_numbers_ignores_the_timestamp(tmp_path):
    out = tmp_path / "f.json"
    out.write_text(json.dumps({"games": 3, "updated": "a"}), encoding="utf-8")
    assert enh.same_numbers({"games": 3, "updated": "b"}, out)
    assert not enh.same_numbers({"games": 4, "updated": "b"}, out)
    assert not enh.same_numbers({"games": 3}, tmp_path / "missing.json")


def test_commit_pushes_only_when_numbers_change(dataset, tmp_path, monkeypatch):
    data, config = dataset
    out = tmp_path / "new_hero_items.json"
    calls = []
    monkeypatch.setattr(enh, "ROOT", tmp_path)
    monkeypatch.setattr(enh.pub, "sync_branch", lambda: calls.append("sync"))
    monkeypatch.setattr(enh.pub, "git", lambda *a: calls.append(a[0]) or "0")
    args = ["--hero", str(HERO), "--data", str(data), "--config", str(config), "--out", str(out), "--commit"]
    assert enh.main(args) == 0
    assert calls == ["sync", "add", "commit", "push"]
    calls.clear()
    assert enh.main(args) == 0          # same games: nothing to commit, nothing waiting to push
    assert calls == ["sync", "rev-list"]


def test_commit_refuses_a_file_outside_the_checkout(dataset, tmp_path, monkeypatch):
    data, config = dataset
    monkeypatch.setattr(enh, "ROOT", tmp_path / "repo")
    out = tmp_path / "elsewhere.json"
    assert enh.main(["--hero", str(HERO), "--data", str(data), "--config", str(config), "--out", str(out), "--commit"]) == 1
    assert not out.exists()


def test_a_failed_pull_still_exports(dataset, tmp_path, monkeypatch):
    data, config = dataset
    def boom(*a):
        raise RuntimeError("ssh failed")
    monkeypatch.setattr(enh, "pull_games", boom)
    out = tmp_path / "o.json"
    assert enh.main(["--hero", str(HERO), "--data", str(data), "--config", str(config), "--out", str(out),
                     "--pull-from", "pi:/x"]) == 0
    assert out.exists()


def test_commit_stops_off_the_branch(dataset, tmp_path, monkeypatch):
    data, config = dataset
    def off():
        raise RuntimeError("checkout is on x, not BortyBranch")
    monkeypatch.setattr(enh, "ROOT", tmp_path)
    monkeypatch.setattr(enh.pub, "sync_branch", off)
    out = tmp_path / "o.json"
    assert enh.main(["--hero", str(HERO), "--data", str(data), "--config", str(config), "--out", str(out), "--commit"]) == 1
    assert not out.exists()
