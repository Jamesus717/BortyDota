"""run_daily.py --dry-run and the scheduled-rebuild workflow. Offline: no API
calls, nothing written to data/."""

from __future__ import annotations

import re
from pathlib import Path

import run_daily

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
