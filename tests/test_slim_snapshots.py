"""Draft, matchups and proof JSON are the same from the matrix as from snapshots.csv.

tests/golden/snapfree holds a made-up snapshots.csv (60 matches) and the matrix that
rust/snapshots `snap2mat` wrote from it.
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for folder in ("src", "pipeline"):
    sys.path.insert(0, str(ROOT / folder))

import export_draft  # noqa: E402
import export_matchups  # noqa: E402
import proof_pack  # noqa: E402
import slim_snapshots  # noqa: E402

GOLDEN = ROOT / "tests" / "golden" / "snapfree"


def make_run(run: Path) -> None:
    """A run folder: the golden matrix plus small made-up model outputs."""
    rng = random.Random(94)
    shutil.copytree(GOLDEN / "matrix", run / "matrix")
    for name in ("wpa", "model", "constants"):
        (run / name).mkdir()
    matches = [9000000000 + m * 7 for m in range(60)]
    scored = ["match_id,team,hero_id,item_key,delta_w_5m,radiant_win,p_team_start,purchase_time"]
    for match in matches:
        for _ in range(12):
            scored.append(f"{match},{rng.choice(['radiant', 'dire'])},{rng.randint(1, 4)},"
                          f"{rng.choice(['blink', 'bkb'])},{rng.uniform(-0.2, 0.2):.5f},{rng.randint(0, 1)},0.5,600")
    (run / "wpa" / "scored_actions.csv").write_text("\n".join(scored) + "\n")
    minutes = ["match_id,snapshot_time,p_radiant"]
    minutes += [f"{match},{t},{rng.random():.5f}" for match in matches for t in range(0, 360, 60)]
    (run / "wpa" / "minute_wp.csv").write_text("\n".join(minutes) + "\n")
    cf = {"accuracy": 0.7, "roc_auc": 0.78, "brier_score": 0.19, "log_loss": 0.56, "ece_20": 0.01}
    (run / "model" / "crossfit_metrics.json").write_text(json.dumps(
        {"match_count": 60, "metrics": {"crossfit": cf}, "metrics_by_minute": {"crossfit": []}}))
    heroes = {str(i): {"id": i, "name": f"npc_dota_hero_h{i}", "localized_name": f"H{i}"} for i in range(1, 21)}
    (run / "constants" / "heroes.json").write_text(json.dumps(heroes))
    (run / "constants" / "items.json").write_text(json.dumps({"blink": {}, "bkb": {}}))


def test_exports_are_the_same_without_snapshots_csv(tmp_path, monkeypatch):
    run, slim = tmp_path / "run", tmp_path / "slim"
    make_run(run)
    assert slim_snapshots.write_slim(run, slim) == (60, 360)

    old_data = tmp_path / "olddata"
    old_data.mkdir()
    shutil.copy(GOLDEN / "snapshots.csv", old_data)
    for name in ("wpa", "model"):
        shutil.copytree(run / name, old_data / name)
    site = tmp_path / "site.json"
    site.write_text(json.dumps({"totals": {"min_support": 1}}))
    monkeypatch.setattr(export_draft, "CONSTANTS", run / "constants")
    monkeypatch.setattr(export_draft, "MIN_HERO_BUYS", 1)
    monkeypatch.setattr(export_draft, "MIN_ENEMY_BUYS", 1)

    def export(out: Path, drafts: Path, data: Path) -> dict:
        out.mkdir()
        commands = [
            (export_draft, ["--scored", run / "wpa" / "scored_actions.csv", "--snapshots", drafts,
                            "--site-stats", site, "--output", out / "draft.json"]),
            (export_matchups, ["--snapshots", drafts, "--site-stats", site, "--output", out / "matchups.json"]),
            (proof_pack, ["--data", data, "--out", out / "proof.json"]),
        ]
        for module, args in commands:
            monkeypatch.setattr(sys, "argv", [module.__name__, *map(str, args)])
            assert module.main() == 0
        found = {}
        for path in out.iterdir():
            found[path.name] = json.loads(path.read_text(encoding="utf-8")) | {"generated": ""}
        return found

    old = export(tmp_path / "old", old_data / "snapshots.csv", old_data)
    new = export(tmp_path / "new", slim / "drafts.csv", slim)
    assert new == old
    assert old["draft.json"]["vs"] and old["matchups.json"]["hero"] and old["proof.json"]["model"]["rows"] == 360


def test_a_failed_run_leaves_no_output_files(tmp_path):
    run, slim = tmp_path / "run", tmp_path / "slim"
    make_run(run)
    slim_snapshots.write_slim(run, slim)
    packed = run / "matrix" / "X.f32.zst"
    packed.write_bytes(packed.read_bytes()[:100])
    with pytest.raises(subprocess.CalledProcessError):
        slim_snapshots.write_slim(run, slim)
    assert sorted(p.name for p in slim.iterdir()) == ["model", "wpa"]


@pytest.mark.parametrize("matrix_json", [None, '{"n_rows": 360}'])
def test_no_usable_matrix_is_one_line(tmp_path, matrix_json):
    run, slim = tmp_path / "run", tmp_path / "slim"
    if matrix_json:
        (run / "matrix").mkdir(parents=True)
        (run / "matrix" / "matrix.json").write_text(matrix_json)
    slim.mkdir()
    (slim / "drafts.csv").write_text("old")
    done = subprocess.run([sys.executable, ROOT / "pipeline" / "slim_snapshots.py", "--run", run, "--out", slim],
                          capture_output=True, text=True)
    assert done.returncode != 0
    assert len(done.stderr.strip().splitlines()) == 1 and "no usable matrix" in done.stderr
    assert not list(slim.iterdir())
