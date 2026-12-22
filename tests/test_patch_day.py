from pathlib import Path

import pandas as pd

import patch_day


def test_real_and_sandbox_layouts_have_the_same_keys():
    assert set(patch_day.layout(None)) == set(patch_day.layout(Path("w")))


def test_sandbox_never_points_at_real_outputs():
    sandbox = patch_day.layout(Path("w"))
    assert all(p == Path("w") or Path("w") in p.parents for p in sandbox.values())


def test_first_core_subset_skips_items_under_the_core_cost(tmp_path):
    paths = {"wpa": tmp_path}
    ids = ["drum", "bkb", "butterfly", "parts"]
    pd.DataFrame({"action_id": ids, "dw": [1, 2, 3, 4]}).to_csv(tmp_path / "scored_actions.csv", index=False)
    pd.DataFrame({"action_id": ids, "match_id": 1, "player_slot": 0, "item_key": ids,
                  "purchase_time": [1, 2, 3, 4], "core_order": [1, 2, 3, None]}).to_csv(tmp_path / "actions.csv", index=False)
    costs = {"drum": 1650, "bkb": 4050, "butterfly": 5450, "parts": 500}
    assert patch_day.first_core_subset(paths, costs) == 2
    out = pd.read_csv(tmp_path / "scored_first_core.csv")
    # BKB is the first core item; Drum stays only so its own (not-core) page keeps its numbers.
    assert list(out.columns) == ["action_id", "dw"] and list(out["action_id"]) == ["drum", "bkb"]


def test_built_matches_counts_the_model_rows_not_the_raw_folder(tmp_path):
    assert patch_day.built_matches(tmp_path) == 0
    (tmp_path / "wpa").mkdir()
    pd.DataFrame({"match_id": [1, 1, 2, 3], "snapshot_time": [0, 60, 0, 0]}).to_csv(
        tmp_path / "wpa" / "minute_wp.csv", index=False)
    assert patch_day.built_matches(tmp_path) == 3
