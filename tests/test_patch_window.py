"""Letter-patch window: games are kept by start time, not by patch label."""

import time

import collect_matches as cm
import match_filters as mf

WINDOW = {"name": "7.42a", "opendota_patch_id": 61, "min_start_time": 1000, "max_start_time": None}


def test_in_patch_window_bounds():
    assert mf.in_patch_window(1000, WINDOW) and mf.in_patch_window(5000, WINDOW)
    assert not mf.in_patch_window(999, WINDOW)
    assert not mf.in_patch_window(2000, WINDOW | {"max_start_time": 2000})
    assert not mf.in_patch_window(None, WINDOW) and not mf.in_patch_window(True, WINDOW)
    assert mf.in_patch_window(5, {})                 # no window: everything passes


def test_shipped_window_config_is_742a():
    window = mf.patch_window()
    assert window["name"] == "7.42a" and window["opendota_patch_id"] == 61
    assert window["min_start_time"] == 1795564800    # 2026-11-25T00:00:00Z
    assert {"helm_of_the_overlord", "angels_demise"} <= set(window["removed_items"])
    assert "javelin" not in window["removed_items"]  # still bought in 7.42a games


def test_candidate_rows_drop_games_before_the_window():
    now = int(time.time())
    rows = [{"match_id": i, "lobby_type": 7, "game_mode": 22, "avg_rank_tier": 70, "duration": 2400,
             "start_time": start} for i, start in ((1, now - 86400), (2, now - 3 * 86400))]
    keep = cm.candidate_rows(rows, lobby=7, mode=22, min_rank=62, min_age_seconds=0, skip=set(),
                             window={"min_start_time": now - 2 * 86400})
    assert [r["match_id"] for r in keep] == [1]


def test_sweep_ends_at_the_patch_start_or_the_last_sweep():
    window = {"min_start_time": 1000}
    old_page = [{"match_id": 5, "start_time": 900}, {"match_id": 6, "start_time": 950}]
    new_page = [{"match_id": 7, "start_time": 1500}, {"match_id": 8, "start_time": 800}]
    assert cm.sweep_finished(old_page, 6, {}, window)
    assert not cm.sweep_finished(new_page, 8, {}, window)
    assert cm.sweep_finished(new_page, 8, {"floor_id": 10}, window)    # below the last sweep's top
    assert not cm.sweep_finished(old_page, 6, {}, None)                # no window: page on


def test_finish_sweep_moves_the_floor_up_and_resets():
    state = {"cursor": 42, "sweep_top": 500, "floor_id": 300}
    cm.finish_sweep(state)
    assert state == {"cursor": 0, "floor_id": 500}
    state = {"cursor": 42, "floor_id": 300}
    cm.finish_sweep(state)
    assert state == {"cursor": 0, "floor_id": 300}


def test_effective_window_moves_to_a_new_numbered_patch_only():
    patches = [{"name": "7.42", "id": 61, "date": "2026-11-18T21:28:07.019Z"}]
    assert mf.effective_window(WINDOW, patches) is WINDOW                   # same patch: config wins (7.42a)
    newer = patches + [{"name": "7.43", "id": 62, "date": "2027-02-01T20:00:00.000Z"}]
    moved = mf.effective_window(WINDOW, newer)
    assert moved["name"] == "7.43" and moved["opendota_patch_id"] == 62 and moved["auto"]
    assert moved["min_start_time"] == 1801512000                            # 2027-02-01T20:00:00Z
    assert mf.effective_window(None, newer)["opendota_patch_id"] == 62     # no config file at all
    assert mf.effective_window(WINDOW, []) is WINDOW
