"""Spread mode: sample every hour of the patch, newer hours weighted more (Borty, 2026-11-26)."""

import collect_matches as cm

H = cm.SLICE_SECONDS
START = 1_000 * H            # patch start, on an hour boundary
NOW = START + 48 * H         # two days in


def test_quota_is_full_for_the_newest_hour_and_older_share_at_the_patch_start():
    newest = cm.slice_quota(cm.slice_of(NOW - 1), START, NOW, 450, 0.4)
    first = cm.slice_quota(cm.slice_of(START), START, NOW, 450, 0.4)
    middle = cm.slice_quota(cm.slice_of(START + 24 * H), START, NOW, 450, 0.4)
    assert 440 <= newest <= 450 and 180 <= first <= 190
    assert first < middle < newest


def test_estimate_id_interpolates_between_the_farthest_anchors():
    anchors = [(1_000_000, START), (1_480_000, START + 48 * H), (1_240_500, START + 24 * H)]
    assert abs(cm.estimate_id(START + 12 * H, anchors) - 1_120_000) < 10
    assert cm.estimate_id(START, [(5, START)]) is None             # one anchor: no rate
    assert cm.estimate_id(START, [(5, START), None]) is None


def test_spread_filter_stops_each_hour_at_its_quota():
    counts = {}
    hour_a, hour_b = START + 5 * H, START + 6 * H
    rows = ([{"match_id": i, "start_time": hour_a + i} for i in range(10)]
            + [{"match_id": 100 + i, "start_time": hour_b + i} for i in range(10)])
    keep = cm.spread_filter(rows, counts, lambda s: 3)
    assert [c["match_id"] for c in keep] == [0, 1, 2, 100, 101, 102]
    assert cm.spread_filter(rows, counts, lambda s: 3) == []        # counts persist across pages


def test_candidate_rows_carry_start_time_for_spreading():
    import time
    now = int(time.time())
    rows = [{"match_id": 1, "lobby_type": 7, "game_mode": 22, "avg_rank_tier": 70, "duration": 2400,
             "start_time": now - 86400}]
    keep = cm.candidate_rows(rows, lobby=7, mode=22, min_rank=62, min_age_seconds=0, skip=set())
    assert keep[0]["start_time"] == now - 86400
