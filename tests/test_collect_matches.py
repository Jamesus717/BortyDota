import json
import time

import collect_matches as cm

KEEP = dict(lobby=7, mode=22, min_rank=62, min_age_seconds=3600, skip=set())


def row(**over):
    now = int(time.time())
    return {"match_id": 1, "lobby_type": 7, "game_mode": 22, "avg_rank_tier": 62,
            "duration": 2400, "start_time": now - 3 * 86400} | over


def test_candidate_rows_keeps_a_good_row():
    good = row()
    assert cm.candidate_rows([good], **KEEP) == [{"match_id": 1, "avg_rank_tier": 62,
                                                   "start_time": good["start_time"]}]


def test_candidate_rows_rejects():
    now = int(time.time())
    for bad in (row(lobby_type=0), row(game_mode=23), row(avg_rank_tier=61), row(avg_rank_tier=None),
                row(duration=0), row(start_time=now - 2400), row(match_id="x")):
        assert cm.candidate_rows([bad], **KEEP) == []
    assert cm.candidate_rows([row()], **(KEEP | {"skip": {1}})) == []


def test_start_age_counts_from_the_start_to_avoid_short_game_bias():
    fresh = row(start_time=int(time.time()) - 3 * 3600)
    assert cm.candidate_rows([fresh], **KEEP)
    assert not cm.candidate_rows([fresh], **KEEP, min_start_age_seconds=24 * 3600)


def test_accepted_ids_uses_the_latest_record(tmp_path):
    manifest = tmp_path / "m.jsonl"
    records = [{"match_id": 1, "accepted": True, "avg_rank_tier": 65},
               {"match_id": 2, "accepted": True, "avg_rank_tier": 65},
               {"match_id": 2, "accepted": False, "avg_rank_tier": 65},
               {"match_id": 3, "accepted": True},
               {"match_id": 4, "accepted": True, "avg_rank_tier": 40}]
    manifest.write_text("\n".join(json.dumps(r) for r in records) + "\nnot json\n", encoding="utf-8")
    assert cm.accepted_ids(manifest, 62) == {1}
    assert cm.accepted_ids(tmp_path / "missing.jsonl", 62) == set()


def test_known_ids_joins_manifest_and_files(tmp_path):
    (tmp_path / "7.json").write_text("{}")
    (tmp_path / "note.json").write_text("{}")
    manifest = tmp_path / "m.jsonl"
    manifest.write_text('{"match_id": 8}\n{"oops": 1}\n', encoding="utf-8")
    assert cm.known_ids(manifest, tmp_path) == {7, 8}


def test_mature_cursor_jumps_back_by_id_rate():
    now = int(time.time())
    rows = [{"match_id": 1000 + i * 10, "start_time": now - 100 + i} for i in range(11)]
    cursor = cm.mature_cursor(rows, 3600)
    assert cursor < 1100 - 10 * 3400
    assert cm.mature_cursor(rows, 0) is None
    assert cm.mature_cursor(rows[:5], 3600) is None


def test_load_state_defaults(tmp_path):
    assert cm.load_state(tmp_path / "none.json") == {"cursor": None, "queue": [], "waiting": {}}


def test_opendota_first_only_while_free_calls_exceed_the_reserve():
    from collect_matches import DAILY_MARGIN, opendota_first_active as on
    assert on(3000, 1000, keyed=False, stratz_only=False)
    assert not on(1000 + DAILY_MARGIN, 1000, keyed=False, stratz_only=False)   # reserve kept for pages
    assert not on(None, 1000, keyed=False, stratz_only=False)                  # allowance not known yet
    assert not on(3000, None, keyed=False, stratz_only=False)                  # flag off
    assert not on(3000, 1000, keyed=True, stratz_only=False)                   # never with a paid key
    assert not on(3000, 1000, keyed=False, stratz_only=True)                   # STRATZ-only stays STRATZ-only


def test_cached_constants_used_when_opendota_refuses(tmp_path):
    import json

    import pytest
    import requests
    from collect_matches import CONSTANT_FILES, constants_or_cache

    class Refusing:
        def get_json(self, endpoint, params=None):
            raise requests.HTTPError("429 Client Error: Too Many Requests")

    with pytest.raises(requests.HTTPError):   # nothing cached yet: no silent empty constants
        constants_or_cache(Refusing(), tmp_path)
    for name in CONSTANT_FILES:
        (tmp_path / f"{name}.json").write_text(json.dumps({"name": name}), encoding="utf-8")
    assert constants_or_cache(Refusing(), tmp_path)["patch"] == {"name": "patch"}


def test_parsed_games_need_every_players_purchase_log():
    from collect_matches import has_purchase_logs
    ok = {"players": [{"purchase_log": [{"time": 1, "key": "tango"}]}, {"purchase_log": []}]}
    assert has_purchase_logs(ok)
    assert not has_purchase_logs({"players": [{"purchase_log": []}, {"purchase_log": None}]})
    assert not has_purchase_logs({"players": []})


def test_opendota_day_spent_only_without_a_key():
    assert cm.opendota_day_spent(cm.DAILY_MARGIN, keyed=False)
    assert not cm.opendota_day_spent(cm.DAILY_MARGIN + 1, keyed=False)
    assert not cm.opendota_day_spent(None, keyed=False)
    assert not cm.opendota_day_spent(0, keyed=True)


def test_seed_accounts_from_opendota_files(tmp_path):
    (tmp_path / "1.json").write_text(json.dumps({"players": [{"account_id": 5}, {"account_id": None},
                                                             {"account_id": 5}, {"account_id": 7}]}))
    (tmp_path / "2.json").write_text(json.dumps({"players": [{"hero_id": 1}]}))  # STRATZ-converted: no ids
    assert sorted(cm.seed_accounts(tmp_path)) == [5, 7]


def test_stratz_recent_matches_become_publicmatches_rows():
    import stratz_source

    class Fake(stratz_source.StratzClient):
        def __init__(self):
            self.sent = None

        def query(self, query, variables=None):
            self.sent = query
            return {"player": {"matches": [
                {"id": 11, "startDateTime": 100, "durationSeconds": 2000, "actualRank": 64,
                 "players": [{"steamAccountId": 9}, {"steamAccountId": None}, {"steamAccountId": 0}]}]}}

    c = Fake()
    rows, seeds = c.recent_matches(3, 50, lobby=7, mode=22)
    assert rows == [{"match_id": 11, "start_time": 100, "duration": 2000, "avg_rank_tier": 64,
                     "lobby_type": 7, "game_mode": 22}]
    assert seeds == {9}
    assert "lobbyTypeIds: [7]" in c.sent and "gameModeIds: [22]" in c.sent


def test_stratz_low_hour_reading_from_an_earlier_hour_does_not_wait(monkeypatch):
    import stratz_source

    c = stratz_source.StratzClient.__new__(stratz_source.StratzClient)
    c.remaining, c.hour_read = {"hour": 3}, ("old", -1)
    slept = []
    monkeypatch.setattr(stratz_source.time, "sleep", slept.append)
    c._wait_for_quota()
    assert "hour" not in c.remaining
    assert all(s < 1 for s in slept)  # only the usual short spacing, no hour-long wait


def test_hard_429_marks_opendota_spent_with_growing_backoff(monkeypatch):
    """A 429 that survives the client's retries hands over to STRATZ (day marked spent) and
    schedules an OpenDota retry after 30, 60, then 120 min, never past the next UTC day."""
    import pytest
    import requests

    class Resp:
        def __init__(self, code):
            self.status_code, self.headers = code, {}

    outcome = {"code": 429}

    def fake_request(self, method, endpoint, params=None):
        if outcome["code"] == 429:
            raise requests.HTTPError("429 Client Error", response=Resp(429))
        return Resp(200)

    monkeypatch.setattr(cm.OpenDotaClient, "_request", fake_request)
    now = 1_764_590_400.0  # 2025-12-01 12:00 UTC: 12 h before the next UTC day
    monkeypatch.setattr(cm.time, "time", lambda: now)
    client = object.__new__(cm.TrackingClient)
    waits = []
    for _ in range(4):
        with pytest.raises(requests.HTTPError):
            client._request("GET", "publicMatches")
        assert client.remaining_day == 0
        assert cm.opendota_day_spent(client.remaining_day, keyed=False)
        waits.append(client.retry_at - now)
    assert waits == [1800, 3600, 7200, 7200]

    outcome["code"] = 200   # OpenDota answers again: back-off resets
    client._request("GET", "publicMatches")
    assert client.blocks == 0

    now = 1_764_633_000.0   # 23:50 UTC: the retry is capped at midnight
    monkeypatch.setattr(cm.time, "time", lambda: now)
    outcome["code"] = 429
    with pytest.raises(requests.HTTPError):
        client._request("GET", "publicMatches")
    assert client.retry_at == 1_764_633_600.0


def test_other_http_errors_do_not_mark_opendota_spent(monkeypatch):
    import pytest
    import requests

    class Resp:
        status_code, headers = 500, {}

    def fake_request(self, method, endpoint, params=None):
        raise requests.HTTPError("500 Server Error", response=Resp())

    monkeypatch.setattr(cm.OpenDotaClient, "_request", fake_request)
    client = object.__new__(cm.TrackingClient)
    with pytest.raises(requests.HTTPError):
        client._request("GET", "publicMatches")
    assert client.remaining_day is None and client.retry_at is None
