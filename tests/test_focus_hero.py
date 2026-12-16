"""Hero focus (--focus-hero): only games with one hero, found through STRATZ hero-filtered
player histories. No network: STRATZ answers are faked."""
import json
import time
from argparse import Namespace

import collect_matches as cm
import stratz_source as ss

KEEP = dict(lobby=7, mode=22, min_rank=62, min_age_seconds=3600, skip=set())


def row(**over):
    return {"match_id": 1, "lobby_type": 7, "game_mode": 22, "avg_rank_tier": 62,
            "duration": 2400, "start_time": int(time.time()) - 86400} | over


def test_candidate_rows_hero_filter_reads_stratz_and_opendota_rows():
    assert cm.candidate_rows([row(heroes=[1, 150, 3])], hero=150, **KEEP)
    assert cm.candidate_rows([row(radiant_team=[150], dire_team=[2])], hero=150, **KEEP)
    assert cm.candidate_rows([row(radiant_team=[1], dire_team=[2])], hero=150, **KEEP) == []
    assert cm.candidate_rows([row()], hero=150, **KEEP) == []
    assert cm.candidate_rows([row()], **KEEP)  # no focus: unchanged


def test_focus_accepted_counts_latest_accepted_records_with_the_hero(tmp_path):
    manifest = tmp_path / "m.jsonl"
    lines = [{"match_id": 1, "accepted": True, "focus_hero": 150},
             {"match_id": 2, "accepted": True},
             {"match_id": 3, "accepted": False, "focus_hero": 150},
             {"match_id": 4, "accepted": True, "focus_hero": 151}]
    manifest.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
    assert cm.focus_accepted(manifest, 150) == {1}
    assert cm.focus_accepted(tmp_path / "missing.jsonl", 150) == set()


def test_parse_since():
    assert cm.parse_since(None) is None
    assert cm.parse_since("1796853600") == 1796853600
    assert cm.parse_since("2026-12-09T22:00:00Z") == 1796853600


def test_hero_matches_merges_the_three_lists_once_and_finds_pickers():
    client = ss.StratzClient(token="x")
    seen = {}

    def fake_query(query, variables=None):
        seen["query"], seen["vars"] = query, variables
        game = {"id": 9, "startDateTime": 100, "durationSeconds": 2000, "actualRank": 70,
                "players": [{"steamAccountId": 11, "heroId": 150}, {"steamAccountId": 12, "heroId": 2},
                            {"steamAccountId": 0, "heroId": 3}]}
        other = {"id": 8, "startDateTime": 90, "durationSeconds": 1900, "actualRank": 64,
                 "players": [{"steamAccountId": 13, "heroId": 4}]}
        return {"player": {"own": [game], "ally": [game], "enemy": [other]}}

    client.query = fake_query
    rows, met, pickers = client.hero_matches(5, 50, 150, lobby=7, mode=22)
    assert [r["match_id"] for r in rows] == [9, 8]
    assert rows[0]["heroes"] == [150, 2, 3] and rows[0]["avg_rank_tier"] == 70
    assert met == {11, 12, 13} and pickers == {11}
    assert "heroIds: [150]" in seen["query"] and "withEnemyHeroIds: [150]" in seen["query"]
    assert "LOBBY" not in seen["query"] and "lobbyTypeIds: [7]" in seen["query"]
    assert seen["vars"] == {"id": 5, "since": 50, "take": 50}


def test_stratz_day_reserve_is_configurable():
    client = ss.StratzClient(token="x", day_reserve=400)
    client.remaining = {"day": 400}
    try:
        client._wait_for_quota()
        raise AssertionError("should stop at the reserve")
    except RuntimeError as exc:
        assert "400" in str(exc)
    assert ss.StratzClient(token="x").day_reserve == ss.RESERVE["day"]


def test_pull_until_passes_focus_through():
    import pull_until as pu
    args = Namespace(target=10, min_start_age_hours=3, continuous=True, hybrid=False,
                     opendota_fallback=True, opendota_first=1000, spread_per_hour=450,
                     focus_hero=150, focus_since="2026-12-09T22:00:00Z", stratz_reserve=400)
    cmd = pu.collector_args(args, None)
    assert cmd[cmd.index("--focus-hero") + 1] == "150"
    assert cmd[cmd.index("--focus-since") + 1] == "2026-12-09T22:00:00Z"
    assert cmd[cmd.index("--stratz-reserve") + 1] == "400"
    assert "--spread-per-hour" not in cmd
