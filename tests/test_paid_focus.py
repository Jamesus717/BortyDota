"""--paid-daily-cap: keyed OpenDota calls for focus games, capped per UTC day."""
import json
from argparse import Namespace

import pull_until as pu

NOON = 1796990400  # 2026-12-11 12:00 UTC


def _args(**kw):
    base = dict(target=10, min_start_age_hours=3, continuous=True, hybrid=False, opendota_fallback=True,
                opendota_first=1000, spread_per_hour=450, focus_hero=150, focus_since=None,
                stratz_reserve=400, paid_daily_cap=25000, paid_per_minute=120)
    return Namespace(**{**base, **kw})


def test_no_key_means_free(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENDOTA_API_KEY", raising=False)
    monkeypatch.setattr(pu, "PAID_DIR", tmp_path)
    assert pu.paid_plan(_args(), NOON) is None
    cmd = pu.collector_args(_args(), None, paid=None)
    assert "--free-tier" in cmd and "--budget" not in cmd
    assert int(cmd[cmd.index("--until") + 1]) % 86400 == 0  # still stops at a UTC midnight


def test_key_gives_todays_left_as_hard_budget(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENDOTA_API_KEY", "test-not-a-key")
    monkeypatch.setattr(pu, "PAID_DIR", tmp_path)
    (tmp_path / "2026-12-11.json").write_text(json.dumps({"month": "2026-12", "requests": 24000}))
    plan = pu.paid_plan(_args(), NOON)
    assert plan == {"left": 1000, "usage": str(tmp_path / "2026-12-11.usage.json"), "until": NOON + 43200}
    cmd = pu.collector_args(_args(), None, paid=plan)
    assert "--free-tier" not in cmd and "--stratz-only" not in cmd
    assert cmd[cmd.index("--paid-daily-cap") + 1] == "25000" and "--budget" not in cmd
    assert cmd[cmd.index("--usage") + 1] == plan["usage"]
    assert cmd[cmd.index("--per-minute") + 1] == "120"


def test_day_spent_goes_free_and_new_day_resets(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENDOTA_API_KEY", "test-not-a-key")
    monkeypatch.setattr(pu, "PAID_DIR", tmp_path)
    (tmp_path / "2026-12-11.json").write_text(json.dumps({"requests": 24990}))
    assert pu.paid_plan(_args(), NOON) is None
    assert pu.paid_plan(_args(), NOON + 86400)["left"] == 25000


def test_cap_needs_focus(monkeypatch):
    monkeypatch.setenv("OPENDOTA_API_KEY", "test-not-a-key")
    assert pu.paid_plan(_args(focus_hero=None)) is None


def test_reserve_paid_call_is_a_hard_per_day_cap(tmp_path):
    import collect_matches as cm
    assert all(cm.reserve_paid_call(tmp_path, 3, NOON) for _ in range(3))
    assert not cm.reserve_paid_call(tmp_path, 3, NOON)          # cap reached
    assert cm.paid_calls_today(tmp_path, NOON) == 3
    assert cm.reserve_paid_call(tmp_path, 3, NOON + 43200)      # 00:00 UTC: a new count


def test_unreadable_count_fails_closed(tmp_path):
    import collect_matches as cm
    cm.paid_count_path(tmp_path, NOON).write_text("not json")
    assert cm.paid_calls_today(tmp_path, NOON) is None
    assert not cm.reserve_paid_call(tmp_path, 100, NOON)


class _NoWait:
    def wait(self): pass
    def defer(self, _s): pass
    def reserve(self): pass


def _capped_client(tmp_path, cap, monkeypatch, status=429):
    import collect_matches as cm
    import requests
    sent = []

    def fake_send(self, method, url, **kw):
        sent.append(url)
        r = requests.Response()
        r.status_code, r.url = status, url
        return r

    monkeypatch.setattr(requests.Session, "request", fake_send)
    client = cm.TrackingClient("https://example.invalid/api", usage_path=tmp_path / "usage.json")
    client.rate_limiter = client.usage = _NoWait()
    client.paid_cap, client.paid_dir = cap, tmp_path
    return client, sent


def test_client_refuses_keyed_calls_past_the_cap(tmp_path, monkeypatch):
    import collect_matches as cm
    import pytest
    client, sent = _capped_client(tmp_path, 1, monkeypatch)
    cm.reserve_paid_call(tmp_path, 1)
    with pytest.raises(cm.PaidCapReached):
        client._request("GET", "publicMatches")
    assert sent == []


def test_every_retry_counts_against_the_cap(tmp_path, monkeypatch):
    import collect_matches as cm
    import pytest
    client, sent = _capped_client(tmp_path, 2, monkeypatch)  # 429 every time: base client retries
    with pytest.raises(cm.PaidCapReached):
        client._request("GET", "publicMatches")
    assert len(sent) == 2 and cm.paid_calls_today(tmp_path) == 2


def test_count_write_failure_refuses_the_call(tmp_path, monkeypatch):
    import collect_matches as cm
    import pytest
    client, sent = _capped_client(tmp_path, 10, monkeypatch, status=200)

    def broken_write(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(cm.os, "replace", broken_write)
    with pytest.raises(cm.PaidCapReached):
        client._request("GET", "publicMatches")
    assert sent == []


def test_pull_until_corrupt_count_runs_free(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENDOTA_API_KEY", "test-not-a-key")
    monkeypatch.setattr(pu, "PAID_DIR", tmp_path)
    (tmp_path / "2026-12-11.json").write_text("{broken")
    assert pu.paid_plan(_args(), NOON) is None


def test_odd_counts_fail_closed(tmp_path):
    import collect_matches as cm
    for bad in ('{"requests": null}', '{"requests": [1]}', '{"requests": -5}', '{"requests": 2.5}'):
        cm.paid_count_path(tmp_path, NOON).write_text(bad)
        assert cm.paid_calls_today(tmp_path, NOON) is None, bad
        assert not cm.reserve_paid_call(tmp_path, 10, NOON), bad
