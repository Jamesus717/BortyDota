"""Data contract checker: the mock passes, and broken rows are caught."""
import os
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONST = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data") / "constants"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cc = _load("contract_check", "site/contract_check.py")


def test_tier_must_match_n():
    c = cc.Checker()
    c.tier({"tier": "solid", "n": 40}, "x")
    c.tier({"tier": "thin", "n": 40}, "y")
    assert len(c.problems) == 1 and "x" in c.problems[0]


def test_value_outside_range_flagged():
    c = cc.Checker()
    c.rng({"dw5": 3.0, "lo": -1.0, "hi": 2.0}, "row", "dw5")
    assert c.problems


def test_timing_buckets_in_order():
    c = cc.Checker()
    b = {"n": 120, "wr": 50, "wr_lo": 45, "wr_hi": 55, "w0": 49, "dw5": 1, "lo": 0, "hi": 2, "tier": "solid"}
    c.timing([{**b, "from": 10, "to": 13}, {**b, "from": 12, "to": 15}], "t")
    assert any("overlap" in p for p in c.problems)


def test_missing_folder_fails(tmp_path):
    assert cc.check(tmp_path)


@pytest.mark.skipif(not (ROOT / "web/public/stats/site.json").exists() or not CONST.exists(),
                    reason="needs local site.json and OpenDota constants")
def test_mock_passes_contract(tmp_path, monkeypatch):
    mm = _load("make_mock", "site/mock/make_mock.py")
    out = tmp_path / "742a" / "all"
    monkeypatch.setattr(sys, "argv", ["make_mock", "--out", str(out), "--constants", str(CONST)])
    mm.main()
    assert cc.check(out) == []
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert meta["mock"] is True


def test_vs_entries_checked_for_shape_tier_and_side():
    c = cc.Checker()
    c.vs({"best": [{"hero": "5", "n": 120, "adj": 0.8, "tier": "solid"}],
          "worst": [{"hero": "6", "n": 40, "adj": -0.3, "tier": "thin"}]}, "ok")
    assert c.problems == []
    c.vs({"best": [{"hero": "5", "n": 40, "adj": -0.8, "tier": "solid"}], "worst": [{"hero": 6, "n": 50, "adj": -1}]}, "bad")
    assert any("wrong list" in p for p in c.problems)          # negative adj in best
    assert any("tier 'solid'" in p for p in c.problems)        # 40 buys is thin
    assert any("'hero' should be" in p for p in c.problems)    # hero ids are strings


def test_role_floor_and_sample_follow_meta_positions():
    block = {"games": 150, "sample": "thin"}
    c = cc.Checker()
    c.hero({"hero": "1", "bracket": "all", "positions": {"all": {}, "1": block}, "matchups": {}}, "1.json", set(), set(),
           floor=100, solid=300)
    assert not any("floor" in p or "sample" in p for p in c.problems)
    c = cc.Checker()
    c.hero({"hero": "1", "bracket": "all", "positions": {"all": {}, "1": {**block, "sample": "solid"}}, "matchups": {}},
           "1.json", set(), set())                              # old exports: 300-game floor
    assert any("below the 300-game position floor" in p for p in c.problems)
    assert any("does not match games=150" in p for p in c.problems)
