"""The 5v5 draft numbers, worked by hand on a tiny dataset."""

import json
import sys

import pandas as pd
import pytest

import export_draft as ed


@pytest.fixture
def draft(tmp_path, monkeypatch):
    # 20 matches: hero 1 (Radiant) buys "blink" once a match with dW +0.10; enemies are 6..10.
    scored = pd.DataFrame({
        "match_id": range(20), "team": "radiant", "hero_id": 1, "item_key": "blink", "delta_w_5m": 0.10,
        "radiant_win": [1, 0] * 10, "p_team_start": 0.5, "purchase_time": 600})
    snaps = pd.DataFrame([{"match_id": m, **{f"hero_r{i}": i + 1 for i in range(5)},
                           **{f"hero_d{i}": i + 6 for i in range(5)}} for m in range(20)])
    constants = tmp_path / "constants"
    constants.mkdir()
    (constants / "items.json").write_text(json.dumps({"blink": {"dname": "Blink", "img": "/b.png?t=1", "cost": 2250}}))
    (constants / "heroes.json").write_text(json.dumps({"1": {
        "id": 1, "localized_name": "Anti-Mage", "name": "npc_dota_hero_antimage", "img": "/a.png"}}))
    scored.to_csv(tmp_path / "scored.csv", index=False)
    snaps.to_csv(tmp_path / "snaps.csv", index=False)
    monkeypatch.setattr(ed, "CONSTANTS", constants)
    monkeypatch.setattr(sys, "argv", ["x", "--scored", str(tmp_path / "scored.csv"),
                                      "--snapshots", str(tmp_path / "snaps.csv"),
                                      "--site-stats", str(tmp_path / "none.json"),
                                      "--output", str(tmp_path / "draft.json")])
    assert ed.main() == 0
    return json.loads((tmp_path / "draft.json").read_text())


def test_shrinkage_by_hand(draft):
    item_prior = 2.0 / (20 + ed.K_ITEM)                     # sum of dW over (buys + K)
    base = (20 * 0.10 + ed.K_HERO * item_prior) / (20 + ed.K_HERO)
    row = draft["hero"]["1"]["blink"]
    assert draft["item_all"]["blink"] == [ed.tenths(item_prior), 20]
    assert row[:3] == [ed.tenths(base), 20, ed.tenths(0.10)]
    assert row[3:] == [50.0, 50.0, 10.0]                    # win rate, W at buy, minute

    lift = 20 * (0.10 - base) / (20 + ed.K_ENEMY)
    assert draft["vs"]["blink"]["6"] == [ed.tenths(lift), 20]


def test_only_real_enemies_get_an_adjustment(draft):
    assert sorted(draft["vs"]["blink"], key=int) == ["6", "7", "8", "9", "10"]


def test_query_strings_are_stripped_and_totals_counted(draft):
    assert draft["items"]["blink"][1] == f"{ed.CDN}/b.png"
    assert draft["heroes"][0][2] == "antimage"
    assert draft["totals"] == {"matches": 20, "buys": 20}


def test_tenths():
    assert ed.tenths(0.0123) == 12 and ed.tenths(-0.0126) == -13
