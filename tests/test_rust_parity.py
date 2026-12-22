"""T9 parity: the Python snapshot builder, the golden file and (when built) the
Rust builder agree byte for byte on a SYNTHETIC fixture (tests/golden/fixture;
regenerate with tests/golden/make_synthetic.py, no real match data involved).

The Rust half runs when RUST_SNAPSHOTS_BIN points at the binary, or
rust/target/release/snapshots exists; otherwise it is skipped.
"""
import os
import subprocess
import sys
from pathlib import Path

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
