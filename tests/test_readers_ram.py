"""The slimmer readers of the big tables give the same output as reading them whole."""

import argparse
import json

import numpy as np
import pandas as pd
import pytest

import aggregate_wpa
import patch_day


def scored_table(rows=60):
    rng = np.random.default_rng(1)
    start, end = rng.random(rows), rng.random(rows)
    return pd.DataFrame({
        "action_id": [f"{i // 3}:{i % 3}:{i}" for i in range(rows)], "source_path": "/x.json",
        "match_id": np.arange(rows) // 3, "player_slot": np.arange(rows) % 3, "radiant_win": np.arange(rows) % 2,
        "team": np.where(np.arange(rows) % 2, "radiant", "dire"), "hero_id": np.arange(rows) % 4 + 1,
        "item_id": np.arange(rows) % 2 + 1, "item_key": np.where(np.arange(rows) % 2, "b", "a"), "item_name": "x",
        "purchase_time": np.arange(rows) * 40 + 100, "end_reason": "upgraded", "p_team_start": start,
        "p_team_end": end, "delta_w": end - start,
        # empty only near the end: a chunk on its own would read this as whole numbers
        "horizon_10m_state_time": [700] * (rows - 2) + [None] * 2, "exclusion_reason": None})


def test_aggregate_reads_few_columns_and_gives_the_same_result(tmp_path, monkeypatch):
    scored_table().to_csv(tmp_path / "scored.csv", index=False)
    read = pd.read_csv

    def run(name):
        aggregate_wpa.aggregate(argparse.Namespace(
            input=str(tmp_path / "scored.csv"), output=str(tmp_path / f"{name}.json"),
            diagnostics=str(tmp_path / f"{name}_d.json"), min_actions=2, bootstrap_repetitions=20, seed=1))
        result = json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
        del result["generated_at"]
        return result

    slim = run("slim")
    monkeypatch.setattr(pd, "read_csv", lambda path, **_: read(path))
    assert slim == run("whole")


def test_action_scope_follows_the_rows(tmp_path):
    def scope(table):
        table.to_csv(tmp_path / "scored.csv", index=False)
        aggregate_wpa.aggregate(argparse.Namespace(
            input=str(tmp_path / "scored.csv"), output=str(tmp_path / "r.json"),
            diagnostics=str(tmp_path / "d.json"), min_actions=2, bootstrap_repetitions=20, seed=1))
        return json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["action_scope"]

    one_each = scored_table()  # three buys per match, each by another hero
    assert scope(one_each) == "first_core_item"
    second = one_each.iloc[[0]].assign(action_id="again", item_id=2, item_key="b")
    assert scope(pd.concat([one_each, second])) == "all_core_item_purchases"
    with pytest.raises(ValueError, match="empty"):
        scope(one_each.iloc[:0])


def test_first_core_subset_in_chunks_writes_the_same_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(patch_day, "CHUNK_ROWS", 7)
    scored = scored_table()
    scored.to_csv(tmp_path / "scored_actions.csv", index=False)
    scored.assign(player_slot=0, core_order=np.arange(len(scored)) % 3 + 1).to_csv(tmp_path / "actions.csv", index=False)

    count = patch_day.first_core_subset({"wpa": tmp_path}, {"a": 5000, "b": 5000})

    whole = pd.read_csv(tmp_path / "scored_actions.csv", dtype={"action_id": str})
    ids = pd.read_csv(tmp_path / "scored_first_core.csv", dtype={"action_id": str})["action_id"]
    expected = whole[whole["action_id"].isin(ids)]
    assert 0 < count == len(expected) < len(whole)
    expected.to_csv(tmp_path / "expected.csv", index=False)
    assert (tmp_path / "scored_first_core.csv").read_bytes() == (tmp_path / "expected.csv").read_bytes()
