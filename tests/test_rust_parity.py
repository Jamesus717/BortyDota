"""T9 parity: the Python snapshot builder, the golden file and (when built) the
Rust builder agree byte for byte on a SYNTHETIC fixture (tests/golden/fixture;
regenerate with tests/golden/make_synthetic.py, no real match data involved).

The Rust half runs when RUST_SNAPSHOTS_BIN points at the binary, or
rust/target/release/snapshots exists; otherwise it is skipped.
"""
import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"
FIXTURE = GOLDEN / "fixture"
RUST_BIN = Path(os.environ.get("RUST_SNAPSHOTS_BIN") or ROOT / "rust" / "target" / "release" / "snapshots")


def run_python(out: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "pipeline" / "build_snapshots_stream.py"),
                    "--matches-dir", str(FIXTURE / "matches"), "--constants-dir", str(FIXTURE / "constants"),
                    "--output", str(out / "snapshots.csv"), "--manifest", str(out / "manifest.jsonl")],
                   check=True, capture_output=True, cwd=ROOT)


def test_python_matches_golden(tmp_path):
    run_python(tmp_path)
    assert (tmp_path / "snapshots.csv").read_bytes() == (GOLDEN / "snapshots.csv").read_bytes()


@pytest.mark.skipif(not RUST_BIN.exists(), reason="Rust snapshot builder not built")
def test_rust_matches_python_bytes(tmp_path):
    py, rs = tmp_path / "py", tmp_path / "rs"
    py.mkdir()
    rs.mkdir()
    run_python(py)
    subprocess.run([str(RUST_BIN), "--matches-dir", str(FIXTURE / "matches"),
                    "--constants-dir", str(FIXTURE / "constants"), "--config", str(ROOT / "config" / "phase1.json"),
                    "--output", str(rs / "snapshots.csv"), "--manifest", str(rs / "manifest.jsonl")],
                   check=True, capture_output=True, cwd=ROOT)
    assert (rs / "snapshots.csv").read_bytes() == (py / "snapshots.csv").read_bytes()
    assert (rs / "manifest.jsonl").read_bytes() == (py / "manifest.jsonl").read_bytes()


def build_state_rows(requests: Path, out: Path, *source: str) -> None:
    subprocess.run([str(RUST_BIN), "--requests", str(requests), *source,
                    "--constants-dir", str(FIXTURE / "constants"), "--config", str(ROOT / "config" / "phase1.json"),
                    "--output", str(out)], check=True, capture_output=True, cwd=ROOT)


@pytest.mark.skipif(not RUST_BIN.exists(), reason="Rust snapshot builder not built")
def test_rust_state_rows_match_python_at_custom_times(tmp_path):
    from build_snapshots import build_match_rows, fieldnames
    from state_rows import StateRows

    names = [n for n in fieldnames() if not n.startswith("ability_")]
    expected, lines = {}, []
    for path in sorted((FIXTURE / "matches").glob("*.json")):
        match = json.loads(path.read_text(encoding="utf-8"))
        end = match["duration"]
        # 0, last second, past the last minute-grid point, off-grid, duplicates, outside the game; unsorted
        asked = [end - 1, 0, 0, 61, 61, 59, 60, end // 60 * 60, min(end // 60 * 60 + 1, end - 1),
                 299, 137, end, end + 300, -5]
        rows = build_match_rows(match, current_patch=61, ranked_lobby=7, ranked_game_mode=22, timestamps=asked)
        expected[match["match_id"]] = rows
        lines.append(f"{match['match_id']} " + " ".join(map(str, asked)))
    requests = tmp_path / "requests.txt"
    requests.write_text("\n".join(lines + ["123 0 60"]) + "\n")  # 123: no such match
    build_state_rows(requests, tmp_path / "rows", "--matches-dir", str(FIXTURE / "matches"))

    state = StateRows(tmp_path / "rows")
    assert sorted(state._index) == sorted(expected)
    for match_id, rows in expected.items():
        want = io.StringIO(newline="")
        writer = csv.DictWriter(want, fieldnames=names, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        times, chunk = state.read(match_id)
        assert state._header + chunk == want.getvalue().encode()
        assert times == [r["snapshot_time"] for r in rows]
        frame = state.frame([chunk], times)
        pd.testing.assert_frame_equal(frame, pd.DataFrame(rows)[names].astype(float),
                                      check_dtype=False, check_exact=True)

    # the same rows when read from a .tar.zst chunk
    subprocess.run(["tar", "--zstd", "-cf", str(tmp_path / "c.tar.zst"), "-C", str(FIXTURE), "matches"], check=True)
    build_state_rows(requests, tmp_path / "tar", "--chunk", str(tmp_path / "c.tar.zst"))
    packed = StateRows(tmp_path / "tar")
    assert all(packed.read(m) == state.read(m) for m in expected)


@pytest.mark.skipif(not RUST_BIN.exists(), reason="Rust snapshot builder not built")
def test_scoring_from_state_rows_and_clear_errors(tmp_path, monkeypatch):
    import score_wpa
    from state_rows import StateRows, write_requests

    matches, actions = {}, []
    for path in sorted((FIXTURE / "matches").glob("*.json")):
        match = json.loads(path.read_text(encoding="utf-8"))
        match_id, duration = match["match_id"], match["duration"]
        matches[match_id] = match
        actions.append({"action_id": f"{match_id}-a", "match_id": match_id, "team": "dire",
                        "purchase_time": 30, "start_state_time": 17, "end_state_time": duration - 1,
                        "match_duration": duration})
    actions = pd.DataFrame(actions)
    write_requests(actions, tmp_path / "requests.txt")
    build_state_rows(tmp_path / "requests.txt", tmp_path / "rows", "--matches-dir", str(FIXTURE / "matches"))
    state = StateRows(tmp_path / "rows")
    state.check(actions)

    monkeypatch.setattr(score_wpa, "calibrated_probabilities",  # any row-wise stand-in for the model
                        lambda f, a: ((f["gold_total_diff"] + f["xp_r0"] + f["snapshot_time"]) % 997 / 997).to_numpy())
    kwargs = dict(current_patch=61, ranked_lobby=7, ranked_game_mode=22, artifact={},
                  model_artifact="m", batch_rows=6)
    groups = [(m, actions[actions["match_id"] == m]) for m in matches]
    python = score_wpa.score_matches_batched(((matches[m], a) for m, a in groups), **kwargs)
    assert score_wpa.score_matches_batched(groups, state_rows=state, **kwargs) == python

    with pytest.raises(ValueError, match="other times"):
        state.check(actions.assign(start_state_time=18))
    with pytest.raises(ValueError, match="missing for match 123"):
        state.check(actions.assign(match_id=123))
