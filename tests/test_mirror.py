"""Radiant <-> Dire mirroring on the full column list of a real snapshot file."""
import json
import subprocess

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT
from matrix_store import MatrixStore
from train_model import mirror_column_name, mirror_sources, mirrored_training_frame

COLUMNS = pd.read_csv(ROOT / "tests" / "golden" / "snapshots.csv", nrows=0).columns.tolist()
RECENT = [f"{ward}{kind}_recent_{team}" for ward in ("obs", "sen") for kind in ("", "_removed") for team in "rd"]


def random_frame(columns):
    values = np.random.default_rng(0).integers(0, 100, (20, len(columns)))
    frame = pd.DataFrame(values, columns=columns)
    frame["radiant_win"] %= 2
    return frame


def test_every_team_column_has_its_partner_and_mirrors_twice_back():
    frame = random_frame(COLUMNS)
    sources = mirror_sources(COLUMNS)
    assert all(mirror_column_name(source) == column for column, source in sources.items())
    assert sources["obs_removed_recent_r"] == "obs_removed_recent_d"
    assert sources["item_r3_5"] == "item_d3_5"
    assert sources["radiant_towers_destroyed"] == "dire_towers_destroyed"
    mirrored = mirrored_training_frame(frame)
    for column in RECENT:
        assert (mirrored[column] == frame[mirror_column_name(column)]).all()
    pd.testing.assert_frame_equal(mirrored_training_frame(mirrored), frame)


@pytest.mark.parametrize("column", ["obs_recent_d", "gold_total_r", "dire_ancient_destroyed", "xp_d4"])
def test_team_column_without_partner_is_an_error(column):
    with pytest.raises(ValueError, match="has no partner"):
        mirrored_training_frame(random_frame([c for c in COLUMNS if c != column]))


def test_old_models_keep_the_old_rule():
    old, new = mirror_sources(COLUMNS, version=1), mirror_sources(COLUMNS)
    assert not set(RECENT) & set(old)
    assert {c: s for c, s in new.items() if c not in RECENT and c in old} == old
    frame = random_frame(COLUMNS)
    assert (mirrored_training_frame(frame, 1)["obs_recent_r"] == frame["obs_recent_r"]).all()


def test_matrix_path_matches_frame_path(tmp_path):
    frame = random_frame(COLUMNS)
    features = [c for c in COLUMNS if not c.startswith(("match_", "ability_")) and c not in ("patch", "radiant_win")]
    data = frame[features].to_numpy(dtype="<f4")
    size = len(frame) // 3 + 1  # three blocks, as snap2mat writes them
    frames = [subprocess.run(["zstd", "-qc"], input=data[i:i + size].tobytes(), stdout=subprocess.PIPE,
                             check=True).stdout for i in range(0, len(frame), size)]
    (tmp_path / "X.f32.zst").write_bytes(b"".join(frames))
    np.cumsum([0] + [len(f) for f in frames]).astype("<u8").tofile(tmp_path / "X.idx")
    frame[["match_id", "radiant_win"]].to_numpy(dtype="<i8").tofile(tmp_path / "meta.i64")
    (tmp_path / "matrix.json").write_text(json.dumps(
        {"n_rows": len(frame), "block_rows": size, "feature_columns": features, "meta_columns": ["match_id", "radiant_win"]}))
    matrix = MatrixStore(tmp_path).features(np.arange(len(frame)), mirrored=True)
    expected = mirrored_training_frame(frame)[features].astype("float32")
    pd.testing.assert_frame_equal(matrix, expected)
