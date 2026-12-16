"""pull_until: live status refresh and the paid-call cap wiring."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import pull_until as pu  # noqa: E402


def test_last_progress_returns_latest_progress_or_wait_line(tmp_path):
    log = tmp_path / "pull.log"
    assert pu.last_progress(log) is None
    log.write_text("=== run\nPROGRESS 10/30000 accepted\nnoise\nPROGRESS 12/30000 accepted\nother\n",
                   encoding="utf-8")
    assert pu.last_progress(log) == "PROGRESS 12/30000 accepted"
    with log.open("a", encoding="utf-8") as fh:
        fh.write("STRATZ hourly quota low, waiting 59 min\n")
    assert pu.last_progress(log) == "STRATZ hourly quota low, waiting 59 min"


def test_run_collector_refreshes_status_while_running(tmp_path, monkeypatch):
    monkeypatch.setattr(pu, "STATUS", tmp_path / "pull_status.json")
    log = tmp_path / "pull.log"
    script = "import time\nfor i in range(3):\n    print(f'PROGRESS {i}/9 accepted', flush=True)\n    time.sleep(0.4)\n"
    code = pu.run_collector([sys.executable, "-c", script], log,
                            {"state": "pulling", "accepted": 0, "target": 9}, every=0.3)
    assert code == 0
    status = json.loads(pu.STATUS.read_text(encoding="utf-8"))
    assert status["state"] == "pulling" and status["last_line"].startswith("PROGRESS")
    assert "PROGRESS 2/9 accepted" in log.read_text(encoding="utf-8")


def test_collector_args_hybrid_passes_budget_free_stays_free():
    hybrid = SimpleNamespace(hybrid=True, per_minute=150, min_start_age_hours=8, target=30000)
    free = SimpleNamespace(hybrid=False, per_minute=150, min_start_age_hours=8, target=30000)
    h = pu.collector_args(hybrid, 1234)
    f = pu.collector_args(free, None)
    assert "--budget" in h and h[h.index("--budget") + 1] == "1234" and "--free-tier" not in h
    assert "--free-tier" in f and "--budget" not in f
    assert "--stratz-only" in f
    fallback = pu.collector_args(SimpleNamespace(**vars(free), opendota_fallback=True), None)
    assert "--free-tier" in fallback and "--stratz-only" not in fallback   # still free, OpenDota fills in


def test_paid_calls_survive_restarts_and_month_rollover(tmp_path, monkeypatch):
    usage = tmp_path / "api_usage.json"
    monkeypatch.setattr(pu, "USAGE", usage)
    monkeypatch.setattr(pu, "BASELINE", tmp_path / "hybrid_baseline.json")

    def ledger(month, requests):
        usage.write_text(json.dumps({"month": month, "requests": requests, "limit": 50000}), encoding="utf-8")

    ledger("2026-11", 61)
    assert pu.paid_calls_so_far() == 0           # baseline taken at first call
    ledger("2026-11", 5061)
    assert pu.paid_calls_so_far() == 5000
    assert pu.paid_calls_so_far() == 5000        # restart: same baseline, same count
    ledger("2026-12", 300)                       # monthly ledger reset
    assert pu.paid_calls_so_far() == 5300


def test_continuous_args_aim_past_the_count_and_follow_new_patches():
    args = SimpleNamespace(hybrid=False, per_minute=150, min_start_age_hours=8, target=30000,
                           continuous=True, opendota_fallback=True, spread_per_hour=450)
    cmd = pu.collector_args(args, None, 52_000)
    assert cmd[1] == "52000" and "--auto-patch" in cmd and "--free-tier" in cmd
    assert "--stratz-only" not in cmd and cmd[cmd.index("--spread-per-hour") + 1] == "450"


def test_continuous_never_stops_at_the_target_and_refuses_hybrid(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(pu, "LOGS", tmp_path)
    monkeypatch.setattr(pu, "LOCK", tmp_path / "pull.lock")
    monkeypatch.setattr(pu, "STATUS", tmp_path / "pull_status.json")
    counts = iter([40_000, 40_100, 40_100, 40_300, 40_300, 40_300])
    monkeypatch.setattr(pu, "accepted", lambda: next(counts))
    targets = []
    monkeypatch.setattr(pu, "run_collector", lambda cmd, log, status: targets.append(int(cmd[3])) or 0)

    class Stop(Exception):
        pass

    sleeps = []

    def fake_sleep(s):
        sleeps.append(s)
        if len(sleeps) == 2:
            raise Stop

    monkeypatch.setattr(pu.time, "sleep", fake_sleep)
    monkeypatch.setattr(sys, "argv", ["pull_until.py", "30000", "--continuous"])
    with pytest.raises(Stop):
        pu.main()
    assert targets == [40_000 + pu.CONTINUOUS_CHUNK, 40_100 + pu.CONTINUOUS_CHUNK]   # past the 30k target
    assert json.loads(pu.STATUS.read_text(encoding="utf-8"))["target"] == "continuous"
    monkeypatch.setattr(sys, "argv", ["pull_until.py", "--continuous", "--hybrid", "--max-paid-calls", "10"])
    with pytest.raises(SystemExit):
        pu.main()


def test_rotate_log_keeps_one_old_copy(tmp_path):
    log = tmp_path / "pull.log"
    log.write_text("x" * 100, encoding="utf-8")
    assert not pu.rotate_log(log, max_bytes=1000)
    assert pu.rotate_log(log, max_bytes=50)
    assert not log.exists() and (tmp_path / "pull.log.1").exists()


def test_opendota_first_reserve_reaches_the_collector_only_with_the_fallback():
    base = dict(hybrid=False, per_minute=150, min_start_age_hours=8, target=30000)
    on = pu.collector_args(SimpleNamespace(**base, opendota_fallback=True, opendota_first=1000), None)
    assert on[on.index("--opendota-first") + 1] == "1000" and "--free-tier" in on
    off = pu.collector_args(SimpleNamespace(**base, opendota_fallback=False, opendota_first=1000), None)
    assert "--opendota-first" not in off and "--stratz-only" in off


def test_run_collector_logs_a_continuous_run_and_updates_the_count(tmp_path, monkeypatch):
    monkeypatch.setattr(pu, "STATUS", tmp_path / "pull_status.json")
    log = tmp_path / "pull.log"
    script = "import time; print('PROGRESS 41234/50000 accepted | +3 this run', flush=True); time.sleep(1.5)"
    status = dict(state="pulling", accepted=41_000, target="continuous")
    assert pu.run_collector([sys.executable, "-c", script], log, status, every=0.5) == 0
    assert "run: 41,000 (continuous)" in log.read_text(encoding="utf-8")
    assert json.loads(pu.STATUS.read_text(encoding="utf-8"))["accepted"] == 41_234
