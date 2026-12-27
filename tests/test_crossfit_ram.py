"""crossfit_wpa.py keeps purchases on disk, and writes the same bytes as before.

SYNTHETIC input; the model is a stand-in (plain arithmetic on the match id and time), so the golden
files are the same on every machine. tests/golden/crossfit/ was written by the all-in-memory
crossfit_wpa.py (commit 5b9efe3) from exactly this input.
"""
import json
import random
import sys
from pathlib import Path

import numpy as np
import pytest

import crossfit_wpa
import score_wpa
from extract_item_actions import load_target_constants

GOLDEN = Path(__file__).resolve().parent / "golden"
CONSTANTS = GOLDEN / "fixture" / "constants"
sys.path.insert(0, str(GOLDEN))
from make_synthetic import match  # noqa: E402

FOLDS = 3
NO_ROWS = 9000000999  # has purchases but no snapshot rows
ACTION_COLUMNS = ("action_id,source_path,match_id,match_start_time,patch,match_duration,radiant_win,player_slot,"
                  "team,hero_id,item_key,item_id,item_name,purchase_log_index,purchase_time,"
                  "inventory_first_seen_time,inventory_last_seen_time,start_state_time,end_state_time,end_reason,"
                  "action_quality,candidate_status,exclusion_reason,split,not_exported").split(",")


def write_input(folder: Path) -> None:
    matches = [match(seed, 16 + seed % 7) for seed in range(100, 136)]
    (folder / "matches").mkdir()
    snapshots = ["match_id,match_start_time,snapshot_time,radiant_win"]
    for m in matches:
        (folder / "matches" / f"{m['match_id']}.json").write_text(json.dumps(m), encoding="utf-8")
        snapshots += [f"{m['match_id']},{m['start_time']},{t},{int(m['radiant_win'])}"
                      for t in range(0, m["duration"], 60)]
    (folder / "snapshots.csv").write_text("\n".join(snapshots) + "\n", encoding="utf-8")

    rnd = random.Random(1)
    rows = []
    for i, m in enumerate(matches):
        if i % FOLDS == FOLDS - 1:  # start times are in order, so the last fold gets no purchases
            continue
        for n in range(4):
            bought = rnd.randrange(60, m["duration"] - 120)
            accepted = rnd.random() < 0.8
            row = dict.fromkeys(ACTION_COLUMNS, "")
            row.update(
                action_id=str(rnd.choice([9, 10, 100, 2])) if n < 2 else f"{m['match_id']}:{n}",
                source_path=f"matches/{m['match_id']}.json", match_id=m["match_id"],
                match_start_time=m["start_time"], patch=61, match_duration=m["duration"],
                radiant_win=m["radiant_win"], player_slot=n, team=("radiant", "Dire")[n % 2], hero_id=n + 1,
                item_key="blink", item_id=1, item_name='Blink, "Dagger"', purchase_log_index=n,
                purchase_time=bought, inventory_first_seen_time=bought, start_state_time=bought - 30,
                end_state_time=bought + 90, end_reason="next", action_quality="1.50" if n else "2",
                candidate_status="accepted" if accepted else "excluded",
                exclusion_reason="" if accepted else "late", split="train", not_exported="x")
            if i > 20 and n == 3:  # blanks only late in the file
                row.update(inventory_last_seen_time="", hero_id="", end_reason="")
            elif n:
                row["inventory_last_seen_time"] = bought + 60
            rows.append(row)
    rows.insert(5, dict(rows[0], action_id="11", match_id=NO_ROWS, candidate_status="accepted"))
    rnd.shuffle(rows)  # a match's purchases need not be next to each other
    import csv
    with (folder / "actions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ACTION_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_state_rows(folder: Path) -> None:
    """The directory rust/snapshots --requests writes, built in Python."""
    patch, lobby, mode = load_target_constants(CONSTANTS)
    actions = score_wpa.load_actions(folder / "actions.csv")
    actions = actions[(actions["candidate_status"] == "accepted") & (actions["match_id"] != NO_ROWS)]
    out = folder / "rows"
    out.mkdir()
    index, data = [], b""
    for match_id, group in actions.groupby("match_id"):
        m = json.loads((folder / "matches" / f"{match_id}.json").read_text(encoding="utf-8"))
        rows = score_wpa.match_state_rows(m, group, current_patch=patch, ranked_lobby=lobby, ranked_game_mode=mode)
        text = score_wpa.pd.DataFrame(rows).to_csv(index=False, lineterminator="\n")
        header, body = text.split("\n", 1)
        data = data or (header + "\n").encode()
        times = " ".join(str(r["snapshot_time"]) for r in rows)
        index.append(f"{match_id},{len(data)},{len(body.encode())},{times}")
        data += body.encode()
    (out / "rows.csv").write_bytes(data)
    (out / "index.csv").write_text("\n".join(index) + "\n", encoding="utf-8")


def fake_probabilities(frame, artifact):
    value = frame["match_id"].to_numpy(dtype=np.int64) * 31 + frame["snapshot_time"].to_numpy(dtype=np.int64) * 7
    return (value % 997 + 1) / 999.0


def run(folder: Path, monkeypatch, *flags: str) -> Path:
    monkeypatch.setattr(crossfit_wpa, "train_fold", lambda *args, **kwargs: {})
    monkeypatch.setattr(crossfit_wpa, "calibrated_probabilities", fake_probabilities)
    monkeypatch.setattr(score_wpa, "calibrated_probabilities", fake_probabilities)
    out = folder / "out"
    monkeypatch.setattr(sys, "argv", [
        "crossfit_wpa", "--folds", str(FOLDS), "--snapshots", str(folder / "snapshots.csv"),
        "--actions", str(folder / "actions.csv"), "--matches-dir", str(folder / "matches"),
        "--constants-dir", str(CONSTANTS), "--output", str(out / "scored_actions.csv"),
        "--diagnostics", str(out / "diagnostics.json"), "--metrics", str(out / "metrics.json"),
        "--minute-output", str(out / "minute_wp.csv"), *flags])
    assert crossfit_wpa.crossfit(crossfit_wpa.parse_args()) == 0
    return out


def read_report(path: Path) -> dict:
    report = json.loads(path.read_text(encoding="utf-8"))
    report.pop("generated_at")
    report.pop("actions_path", None)  # holds the temporary folder
    return report


def approx(value):
    if isinstance(value, dict):
        return {k: approx(v) for k, v in value.items()}
    if isinstance(value, list):
        return [approx(v) for v in value]
    return pytest.approx(value, rel=1e-9) if isinstance(value, float) else value


@pytest.mark.parametrize("flags", [[], ["--fast-scoring"], ["--fast-scoring", "--state-rows"]],
                         ids=["per-match", "batched", "state-rows"])
def test_same_bytes_as_golden(tmp_path, monkeypatch, flags):
    write_input(tmp_path)
    if "--state-rows" in flags:
        write_state_rows(tmp_path)
        flags = flags + [str(tmp_path / "rows")]
    # tiny chunks and shards: column types differ per chunk and many part files get merged
    monkeypatch.setattr(crossfit_wpa, "CHUNK_ACTIONS", 7, raising=False)
    monkeypatch.setattr(crossfit_wpa, "SHARD_ACTIONS", 5, raising=False)
    out = run(tmp_path, monkeypatch, *flags)
    golden = GOLDEN / "crossfit"
    for name in ("scored_actions.csv", "minute_wp.csv"):
        assert (out / name).read_bytes() == (golden / name).read_bytes(), name
    for name in ("diagnostics.json", "metrics.json"):
        assert read_report(out / name) == approx(read_report(golden / name)), name
    assert sorted(p.name for p in out.iterdir()) == ["diagnostics.json", "metrics.json", "minute_wp.csv",
                                                     "scored_actions.csv"]


def test_part_files_removed_after_a_crash(tmp_path, monkeypatch):
    write_input(tmp_path)
    monkeypatch.setattr(crossfit_wpa, "SHARD_ACTIONS", 5)
    real, calls = score_wpa.finish_match_actions, []

    def crash(*args):
        calls.append(1)
        if len(calls) > 8:
            raise RuntimeError("boom")
        return real(*args)

    monkeypatch.setattr(score_wpa, "finish_match_actions", crash)
    with pytest.raises(RuntimeError, match="boom"):
        run(tmp_path, monkeypatch, "--fast-scoring")
    assert not list((tmp_path / "out").glob("*")), "part files left behind"


def test_killed_run_leftovers_removed(tmp_path, monkeypatch, capsys):
    fcntl = pytest.importorskip("fcntl")
    write_input(tmp_path)
    out = tmp_path / "out"
    prefix = ".crossfit-parts-scored_actions.csv-"
    dead, live = out / f"{prefix}deadrun1", out / f"{prefix}liverun1"
    other = out / ".crossfit-parts-other.csv-deadrun1"
    for folder in (dead, live, other, tmp_path / "target"):
        folder.mkdir(parents=True)
        (folder / "scored-0.csv").write_text("x")
    link = out / f"{prefix}symlink1"
    link.symlink_to(tmp_path / "target", target_is_directory=True)
    handle = crossfit_wpa.os.open(live, crossfit_wpa.os.O_RDONLY)
    fcntl.flock(handle, fcntl.LOCK_EX)
    try:
        run(tmp_path, monkeypatch, "--fast-scoring")
    finally:
        crossfit_wpa.os.close(handle)
    assert not dead.exists()
    for folder in (live, other, link):
        assert (folder / "scored-0.csv").exists(), folder.name
    assert dead.name in capsys.readouterr().out
    golden = GOLDEN / "crossfit" / "scored_actions.csv"
    assert (out / "scored_actions.csv").read_bytes() == golden.read_bytes()


def test_missing_state_rows_stop_before_training(tmp_path, monkeypatch):
    write_input(tmp_path)
    write_state_rows(tmp_path)
    index = tmp_path / "rows" / "index.csv"
    index.write_text("\n".join(index.read_text().splitlines()[:-1]) + "\n")
    monkeypatch.setattr(crossfit_wpa, "SHARD_ACTIONS", 5)

    def no_training(*args, **kwargs):
        raise AssertionError("trained before the state rows were checked")

    monkeypatch.setattr(crossfit_wpa, "train_fold", no_training)
    monkeypatch.setattr(sys, "argv", [
        "crossfit_wpa", "--folds", str(FOLDS), "--snapshots", str(tmp_path / "snapshots.csv"),
        "--actions", str(tmp_path / "actions.csv"), "--constants-dir", str(CONSTANTS),
        "--output", str(tmp_path / "out" / "s.csv"), "--fast-scoring", "--state-rows", str(tmp_path / "rows")])
    with pytest.raises(ValueError, match="state rows are missing"):
        crossfit_wpa.crossfit(crossfit_wpa.parse_args())
