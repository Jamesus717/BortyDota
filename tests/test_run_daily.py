"""run_daily.py --dry-run and the scheduled-rebuild workflow. Offline: no API
calls, nothing written to data/."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

import run_daily
import train_model as tm

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "rebuild.yml"


def test_dry_run_prints_plan_and_writes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(run_daily, "accepted_count", lambda: 0)
    lock_before = run_daily.LOCK.exists()
    logs_before = run_daily.LOGS.exists()
    assert run_daily.main(["--dry-run", "--add", "300", "--budget", "1500"]) == 0
    out = capsys.readouterr().out
    assert "--free-tier --budget 1500" in out
    assert "--add 300" in out
    assert "build site: site/build_site.py" in out
    assert run_daily.LOCK.exists() == lock_before
    assert run_daily.LOGS.exists() == logs_before


def test_dry_run_skips_pull_at_target(monkeypatch, capsys):
    monkeypatch.setattr(run_daily, "accepted_count", lambda: run_daily.CONFIG["target_matches"])
    assert run_daily.main(["--dry-run"]) == 0
    assert "pull: skipped" in capsys.readouterr().out


def test_free_pull_never_uses_the_key():
    args = run_daily.argparse.Namespace(add=300, keyed=False, budget=1500)
    cmd = run_daily.pull_args(args, 20000)
    assert "--free-tier" in cmd and "--per-minute" not in cmd


def test_rebuild_ends_with_export_then_site():
    names = [step for step, _ in run_daily.rebuild_steps()]
    assert names[-2:] == ["export site data", "build site"]


def test_workflow_is_manual_only_pinned_and_read_only():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "workflow_dispatch:" in text
    # The daily schedule stays commented out until Borty turns it on.
    assert not re.search(r"^\s*schedule:", text, re.M)
    assert re.search(r"^\s*#\s*schedule:", text, re.M)
    assert re.search(r"^permissions:\s*\n\s+contents: read", text, re.M)
    for ref in re.findall(r"uses:\s*(\S+)", text):
        assert re.search(r"@[0-9a-f]{40}$", ref), f"{ref} is not pinned to a SHA"
    assert "--keyed" not in text and "secrets." not in text
    assert "path: site/dist" in text


def _sandbox(tmp_path, monkeypatch, matches):
    """main() on a temp folder: no steps run, nothing under the real data/ is touched."""
    monkeypatch.setattr(run_daily, "ROOT", tmp_path)
    monkeypatch.setattr(run_daily, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(run_daily, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(run_daily, "LOCK", tmp_path / "pipeline.lock")
    monkeypatch.setattr(run_daily, "accepted_count", lambda: matches)
    ran = []
    monkeypatch.setattr(run_daily, "run", lambda step, *_: ran.append(step))
    return ran


def _last_run(tmp_path):
    return json.loads((tmp_path / "logs" / "runs.jsonl").read_text().splitlines()[-1])


def test_failed_item_audit_is_not_ok(tmp_path, monkeypatch, capsys):
    _sandbox(tmp_path, monkeypatch, 10)
    (tmp_path / "data" / "wpa").mkdir(parents=True)
    (tmp_path / "data" / "wpa" / "audit.json").write_text('{"passes": false}')
    assert run_daily.main(["--no-pull"]) == 1
    assert "item audit FAILED" in capsys.readouterr().out
    summary = _last_run(tmp_path)
    assert summary["ok"] is False and summary["audit_passed"] is False


def test_at_target_says_nothing_was_pulled(tmp_path, monkeypatch, capsys):
    ran = _sandbox(tmp_path, monkeypatch, run_daily.CONFIG["target_matches"])
    assert run_daily.main([]) == 0 and ran == []
    out = capsys.readouterr().out
    assert "already at the target" in out and "--force-build rebuilds" in out
    assert "already at the target" in _last_run(tmp_path)["note"]


def test_lock_of_a_dead_process_is_taken_over_and_a_live_one_is_kept(tmp_path, monkeypatch, capsys):
    _sandbox(tmp_path, monkeypatch, 0)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    run_daily.LOCK.write_text(str(dead.pid))
    assert run_daily.main(["--pull-only", "--no-pull"]) == 0
    assert "taking over" in capsys.readouterr().out and not run_daily.LOCK.exists()

    live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        run_daily.LOCK.write_text(str(live.pid))
        os.utime(run_daily.LOCK, (0, 0))  # age alone does not free a live process's lock
        assert run_daily.main(["--pull-only", "--no-pull"]) == 1
        assert live.poll() is None and run_daily.LOCK.read_text() == str(live.pid)
    finally:
        live.kill()
        live.wait()


def _split_files(tmp_path, n=20):
    snapshots = tmp_path / "snapshots.csv"
    # Two rows per match, as snapshots.csv has many.
    pd.DataFrame({"match_id": [*range(1, n + 1)] * 2, "match_start_time": [*range(1000, 1000 + n)] * 2,
                  "gold": 0}).to_csv(snapshots, index=False)
    return tmp_path / "saved.json", tmp_path / "run.json", snapshots


def _sizes(snapshots, plan):
    ids = tm.split_matches(pd.read_csv(snapshots), split_plan_path=plan)[3]
    return [len(ids[k]) for k in ("train", "calibration", "test")]


@pytest.mark.parametrize("bad", [
    '{"calibration_cutoff": [1100, 1], "test_cutoff": [1200, 2]}',  # empty splits
    '{"calibration_cutoff": [1002, 3], "test_cutoff": [1004, 5]}',  # train under half
    '{"calibration_cutoff": [10', "{}", None,                       # truncated, no keys, missing
])
def test_unhealthy_saved_plan_gets_one_fresh_plan_that_is_reused(tmp_path, capsys, bad):
    saved, run_plan, snapshots = _split_files(tmp_path)
    if bad:
        saved.write_text(bad)
    run_daily.prepare_split(saved, run_plan, snapshots)
    assert "fresh 70/15/15 plan" in capsys.readouterr().out
    assert _sizes(snapshots, run_plan) == [14, 3, 3]
    first = run_plan.read_bytes()
    run_daily.prepare_split(saved, run_plan, snapshots)
    assert "earlier run" in capsys.readouterr().out and run_plan.read_bytes() == first
    assert (saved.read_text() == bad) if bad else not saved.exists()


def test_healthy_saved_plan_is_used_and_recorded(tmp_path):
    saved, run_plan, snapshots = _split_files(tmp_path)
    saved.write_text(json.dumps({"calibration_cutoff": [1012, 13], "test_cutoff": [1016, 17]}))
    run_plan.write_text("stale")
    run_daily.prepare_split(saved, run_plan, snapshots)
    assert run_plan.read_bytes() == saved.read_bytes()
    info = json.loads((tmp_path / run_daily.SPLIT_INFO).read_text())
    assert [info["train"], info["calibration"], info["test"]] == [12, 4, 4]
    assert info["plan"].startswith("saved plan")


def test_split_steps_read_the_run_plan_and_the_summary_records_it(tmp_path, monkeypatch):
    _sandbox(tmp_path, monkeypatch, 0)
    steps = run_daily.rebuild_steps()
    assert [s for s, _ in steps][:3] == ["snapshots", "split plan", "train"]
    plans = [cmd[cmd.index("--split-plan") + 1] for _, cmd in steps if "--split-plan" in cmd]
    assert plans == [str(tmp_path / "data" / run_daily.RUN_SPLIT)] * 4

    info = tmp_path / "data" / run_daily.SPLIT_INFO
    info.parent.mkdir()
    (info.parent / "wpa").mkdir()
    (info.parent / "wpa" / "audit.json").write_text('{"passes": true}')
    monkeypatch.setattr(run_daily, "run", lambda step, *_: step == "split plan" and info.write_text('{"train": 14}'))
    assert run_daily.main(["--no-pull"]) == 0
    assert _last_run(tmp_path)["split"] == {"train": 14}
