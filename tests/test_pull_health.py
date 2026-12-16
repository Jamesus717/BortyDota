"""pull_health: a stale or missing status counts as unhealthy."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import pull_health as ph  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, 0)


def status(tmp_path, minutes_ago, state="pulling"):
    path = tmp_path / "pull_status.json"
    path.write_text(json.dumps({"updated": (NOW - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds"),
                                "state": state, "accepted": 41234}), encoding="utf-8")
    return path


def test_fresh_status_is_healthy(tmp_path):
    ok, text = ph.check(status(tmp_path, 5), 150, NOW)
    assert ok and "41,234 matches" in text


def test_waiting_between_runs_is_still_healthy_but_stuck_is_not(tmp_path):
    assert ph.check(status(tmp_path, 65, "waiting"), 150, NOW)[0]       # normal hour-long wait
    assert not ph.check(status(tmp_path, 200), 150, NOW)[0]


def test_missing_or_broken_status_is_unhealthy(tmp_path):
    assert not ph.check(tmp_path / "nope.json", 150, NOW)[0]
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert not ph.check(bad, 150, NOW)[0]


def test_cap_reached_is_flagged(tmp_path):
    assert not ph.check(status(tmp_path, 1, "cap_reached"), 150, NOW)[0]
