"""Hero vs hero win rates, worked by hand on a tiny dataset."""

import json

import pandas as pd

import export_matchups as em


def drafts(rows):
    """rows: (radiant_win, [radiant heroes], [dire heroes])."""
    return pd.DataFrame([{"match_id": i, "radiant_win": rw,
                          **{f"hero_r{k}": h for k, h in enumerate(r)}, **{f"hero_d{k}": h for k, h in enumerate(d)}}
                         for i, (rw, r, d) in enumerate(rows)])


def test_counts_by_hand():
    # Hero 1 (Radiant) beats hero 6 in 3 of 4 games, and loses the one game it is on Dire.
    d = drafts([(1, [1, 2, 3, 4, 5], [6, 7, 8, 9, 10])] * 3
               + [(0, [1, 2, 3, 4, 5], [6, 7, 8, 9, 10])]
               + [(1, [6, 7, 8, 9, 10], [1, 2, 3, 4, 5])])
    out = em.build(d, min_support=5)
    one = out["hero"]["1"]
    assert one["all"] == [5, 60.0]                    # 3 wins in 5 games
    assert one["vs"]["6"][:2] == [5, 60.0]            # all 5 games had hero 6 on the other team
    assert "2" not in one["vs"]                       # a teammate is not an enemy
    assert out["hero"]["6"]["vs"]["1"][:2] == [5, 40.0]


def test_thin_pairs_are_dropped_and_totals_counted():
    d = drafts([(1, [1, 2, 3, 4, 5], [6, 7, 8, 9, 10])] * 4)
    out = em.build(d, min_support=5)
    assert out["hero"] == {} and out["totals"] == {"matches": 4, "min_support": 5}


def test_wilson_range_brackets_the_rate_and_narrows_with_games():
    lo, hi = em.wilson(30, 60)
    assert lo < 0.5 < hi
    lo2, hi2 = em.wilson(300, 600)
    assert hi2 - lo2 < hi - lo
    assert em.wilson(0, 0) == (0.0, 1.0)
    assert 0.0 <= em.wilson(1, 1)[0] <= em.wilson(1, 1)[1] <= 1.0


def test_exports_aggregates_only(tmp_path, monkeypatch):
    d = drafts([(1, [1, 2, 3, 4, 5], [6, 7, 8, 9, 10])] * 6)
    d.to_csv(tmp_path / "snaps.csv", index=False)
    monkeypatch.setattr("sys.argv", ["x", "--snapshots", str(tmp_path / "snaps.csv"),
                                     "--site-stats", str(tmp_path / "none.json"),
                                     "--output", str(tmp_path / "m.json")])
    assert em.main() == 0
    text = (tmp_path / "m.json").read_text()
    assert "match_id" not in text
    assert json.loads(text)["totals"]["min_support"] == em.DEFAULT_MIN


def test_tracked_file_is_small_and_has_no_raw_data():
    path = em.OUTPUT
    # Build-time input only (site/build_site.py; not copied into the site). At 111k games ~11.8k of the
    # ~16k hero pairs clear min support (313 KB); every pair would be ~430 KB. Raw rows would be far bigger.
    assert path.stat().st_size < 500_000
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"generated", "scope", "totals", "method", "hero"}
    assert all(v["vs"] for v in data["hero"].values())
