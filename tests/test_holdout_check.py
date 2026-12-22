"""holdout_check stops with a plain message when the live build shares no game with the data."""

import sys

import pytest

import holdout_check


def test_no_shared_matches_is_refused(tmp_path, monkeypatch):
    (tmp_path / "snapshots.csv").write_text("match_id,snapshot_time,radiant_win\n1,0,1\n2,0,0\n")
    (tmp_path / "live.csv").write_text("match_id\n99\n")
    monkeypatch.setattr(sys, "argv", ["holdout_check", "--snapshots", str(tmp_path / "snapshots.csv"),
                                      "--production-minutes", str(tmp_path / "live.csv"),
                                      "--out", str(tmp_path / "out.json")])
    with pytest.raises(SystemExit, match="shares no match"):
        holdout_check.main()
