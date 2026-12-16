"""scored_fill: buys whose game ended inside the dW horizon keep a value (no survivorship bias)."""

import numpy as np
import pandas as pd

from scored_fill import fill_game_end


def test_short_games_get_the_last_snapshot_and_others_stay():
    wp = pd.DataFrame({"match_id": [1, 1, 1, 2, 2], "snapshot_time": [0, 60, 120, 0, 60],
                       "p_radiant": [0.5, 0.7, 0.95, 0.5, 0.2]})
    scored = pd.DataFrame({"match_id": [1, 1, 2, 3], "team": ["radiant", "dire", "Radiant", "radiant"],
                           "p_team_start": [0.6, 0.4, 0.45, 0.5], "delta_w_5m": [np.nan, np.nan, 0.03, np.nan],
                           "delta_w_10m": [np.nan, np.nan, np.nan, np.nan], "p_team_5m": [np.nan, np.nan, 0.48, np.nan]})
    out = fill_game_end(scored, wp)
    assert np.allclose(out["delta_w_5m"].iloc[:3], [0.95 - 0.6, 0.05 - 0.4, 0.03])   # filled, filled, kept
    assert np.allclose(out["delta_w_10m"].iloc[:3], [0.35, -0.35, 0.2 - 0.45])
    assert out["p_team_5m"].iloc[0] == 0.95 and np.isnan(out["delta_w_5m"].iloc[3])   # match 3 has no snapshots
    assert scored["delta_w_5m"].isna().sum() == 3                                       # input untouched


def test_missing_minute_file_changes_nothing(tmp_path):
    scored = pd.DataFrame({"match_id": [1], "team": ["radiant"], "p_team_start": [0.5], "delta_w_5m": [np.nan]})
    assert fill_game_end(scored, tmp_path / "minute_wp.csv")["delta_w_5m"].isna().all()


def test_only_games_that_ended_inside_the_horizon_are_filled():
    wp = pd.DataFrame({"match_id": [1.0, 1.0], "snapshot_time": [0, 1200], "p_radiant": [0.5, 0.9]})  # float ids
    scored = pd.DataFrame({"match_id": [1, 1], "team": ["radiant", "radiant"], "p_team_start": [0.5, 0.5],
                           "purchase_time": [1000, 600], "delta_w_5m": [np.nan, np.nan]})
    out = fill_game_end(scored, wp)
    assert np.isclose(out["delta_w_5m"].iloc[0], 0.4)      # 1000 + 300 > 1200: ended inside 5 min
    assert np.isnan(out["delta_w_5m"].iloc[1])             # 600 + 300 < 1200: some other gap, left alone
