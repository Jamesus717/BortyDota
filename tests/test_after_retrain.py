"""scripts/after_retrain.sh: step order, resume after a failed step, and the same-games end check."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "after_retrain.sh"
sys.path.insert(0, str(ROOT / "scripts"))
from add_core_order import add  # noqa: E402
from check_same_data import problems  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash script for borty-server")


def stats(tmp_path, draft=1000, last="2026-12-07"):
    files = {"site.json": {"totals": {"matches": 999}, "data": {"first_match": "2026-11-25", "last_match": "2026-12-07"}},
             "draft.json": {"totals": {"matches": draft}}, "matchups.json": {"totals": {"matches": 1000}},
             "proof.json": {"model": {"matches": 1000}},
             "742a/all/meta.json": {"matches": 1000, "window": {"from": "2026-11-25T00:00:00Z",
                                                               "to": f"{last}T08:00:00Z"}}}
    for name, data in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(json.dumps(data))
    return tmp_path


def test_end_check(tmp_path):
    assert problems(stats(tmp_path), "742a") == []
    assert problems(stats(tmp_path, draft=500), "742a") == ["the game counts differ"]
    assert problems(stats(tmp_path, last="2026-12-21"), "742a") == ["the date ranges differ"]


def test_core_order_is_added_without_touching_the_input(tmp_path):
    source, target = tmp_path / "run.csv", tmp_path / "work.csv"
    text = "match_id,player_slot,candidate_status\n1,0,accepted\n1,1,accepted\n1,0,excluded\n1,0,accepted\n"
    source.write_text(text)
    target.symlink_to(source)
    add(source, target)
    assert source.read_text() == text and not target.is_symlink()
    assert [line.split(",")[3] for line in target.read_text().splitlines()[1:]] == ["1", "1", "", "2"]


def test_dry_run_lists_steps_in_order():
    out = subprocess.run(["bash", str(SCRIPT), "--dry-run"], capture_output=True, text=True, check=True).stdout
    names = [line.split(":")[0].split(" ")[1] for line in out.splitlines()[1:]]
    assert names == ["keep_old", "first_core", "aggregate", "site_data", "build_data", "slim", "draft", "matchups",
                     "proof", "contract", "same_data", "build_site", "seo_audit", "pytest", "node_tests"]


@pytest.mark.skipif(not (ROOT / "web" / "node_modules").is_dir(), reason="needs web/node_modules")
def test_stops_at_the_first_fault_and_goes_on_from_there(tmp_path):
    run, pub, out, calls = tmp_path / "run", tmp_path / "pub", tmp_path / "out", tmp_path / "calls"
    for name in ("done/matrix", "done/crossfit", "done/export", "matrix/matrix.json", "wpa/actions.csv",
                 "wpa/scored_actions.csv", "wpa/minute_wp.csv", "model/crossfit_metrics.json",
                 "constants/items.json", "export/meta.json"):
        (run / name).parent.mkdir(parents=True, exist_ok=True)
        (run / name).write_text("x")
    os.utime(run / "done" / "matrix", (1, 1))
    pub.mkdir()
    for name in ("site.json", "draft.json", "matchups.json", "proof.json"):
        (pub / name).write_text("{}")
    python = tmp_path / "python"  # a stand-in that records each call and fails on the script named in $FAIL
    python.write_text(f'#!/bin/sh\n[ "$1" = -c ] && {{ echo 742a; exit 0; }}\necho "$1" >> "{calls}"\n'
                      'case "$1" in *"$FAIL"*) exit 1 ;; esac\n')
    python.chmod(0o755)

    def go(fail):
        calls.write_text("")
        env = {**os.environ, "PY": str(python), "FAIL": fail, "AFTER_WRAPPED": "1",
               "MIN_DISK_GB": "0", "MIN_RAM_GB": "0"}
        done = subprocess.run(["bash", str(SCRIPT), "--out", str(out), "--run", str(run), "--published", str(pub)],
                              capture_output=True, text=True, env=env)
        return done, [Path(c).stem for c in calls.read_text().split()]

    done, ran = go("export_draft")
    assert done.returncode == 1 and "STOP: step draft failed" in done.stderr
    assert ran == ["add_core_order", "aggregate_wpa", "export_data", "export_build", "slim_snapshots", "export_draft"]
    done, ran = go("check_same_data")
    assert done.returncode == 1 and "STOP: step same_data failed" in done.stderr
    assert ran == ["export_draft", "export_matchups", "proof_pack", "contract_check", "check_same_data"]
    assert (pub / "site.json").read_text() == "{}"

    os.utime(run / "wpa" / "minute_wp.csv", (0, 0))
    done, ran = go("nothing")
    assert done.returncode == 1 and "older than this run" in done.stderr and ran == []
