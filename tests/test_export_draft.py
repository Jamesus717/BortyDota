"""The 5v5 draft numbers, worked by hand on a tiny dataset."""

import json
import sys

import numpy as np
import pandas as pd
import pytest

import export_draft as ed


@pytest.fixture
def draft(tmp_path, monkeypatch):
    # 20 matches: hero 1 (Radiant) buys "blink" once a match with dW +0.10; enemies are 6..10.
    scored = pd.DataFrame({
        "match_id": range(20), "team": "radiant", "hero_id": 1, "item_key": "blink", "delta_w_5m": 0.10,
        "radiant_win": [1, 0] * 10, "p_team_start": 0.5, "purchase_time": 600})
    snaps = pd.DataFrame([{"match_id": m, **{f"hero_r{i}": i + 1 for i in range(5)},
                           **{f"hero_d{i}": i + 6 for i in range(5)}} for m in range(20)])
    constants = tmp_path / "constants"
    constants.mkdir()
    (constants / "items.json").write_text(json.dumps({"blink": {"dname": "Blink", "img": "/b.png?t=1", "cost": 2250}}))
    (constants / "heroes.json").write_text(json.dumps({"1": {
        "id": 1, "localized_name": "Anti-Mage", "name": "npc_dota_hero_antimage", "img": "/a.png"}}))
    scored.to_csv(tmp_path / "scored.csv", index=False)
    snaps.to_csv(tmp_path / "snaps.csv", index=False)
    monkeypatch.setattr(ed, "CONSTANTS", constants)
    monkeypatch.setattr(sys, "argv", ["x", "--scored", str(tmp_path / "scored.csv"),
                                      "--snapshots", str(tmp_path / "snaps.csv"),
                                      "--site-stats", str(tmp_path / "none.json"),
                                      "--output", str(tmp_path / "draft.json")])
    assert ed.main() == 0
    return json.loads((tmp_path / "draft.json").read_text())


def test_shrinkage_by_hand(draft):
    item_prior = 2.0 / (20 + ed.K_ITEM)                     # sum of dW over (buys + K)
    base = (20 * 0.10 + ed.K_HERO * item_prior) / (20 + ed.K_HERO)
    row = draft["hero"]["1"]["blink"]
    assert draft["item_all"]["blink"] == [ed.tenths(item_prior), 20]
    assert row[:3] == [ed.tenths(base), 20, ed.tenths(0.10)]
    assert row[3:] == [50.0, 50.0, 10.0]                    # win rate, W at buy, minute

    assert draft["vs"]["blink"]["6"] == [0, 20]             # every buy left 0.10 - base over: no enemy's doing


def test_shrink_leftover_is_not_a_counter_effect(tmp_path, draft):
    # Hero 2's 40 buys at +0.30 sit far above its shrunk base; hero 1's 400 at 0 hardly move theirs.
    def run(swing):
        hero = np.repeat([1, 2], [400, 40])
        first = np.arange(440) % 2 == 0                     # even matches face 6..10, odd ones 11..15
        pd.DataFrame({
            "match_id": range(440), "team": "radiant", "hero_id": hero, "item_key": "blink",
            "delta_w_5m": np.where(hero == 2, 0.30, 0.0) + np.where(first, swing, -swing),
            "radiant_win": 1, "p_team_start": 0.5, "purchase_time": 600}).to_csv(tmp_path / "scored.csv", index=False)
        pd.DataFrame([{"match_id": m, **{f"hero_r{i}": i + 1 for i in range(5)},
                       **{f"hero_d{i}": i + (6 if m % 2 == 0 else 11) for i in range(5)}}
                      for m in range(440)]).to_csv(tmp_path / "snaps.csv", index=False)
        assert ed.main() == 0
        return {e: v for e, (v, _) in json.loads((tmp_path / "draft.json").read_text())["vs"]["blink"].items()}

    assert all(abs(v) <= 1 for v in run(0.0).values())      # enemies all alike
    got = run(0.05)
    want = ed.tenths(220 * 0.05 / (220 + ed.K_ENEMY))
    assert all(abs(got[str(e)] - want) <= 1 for e in range(6, 11))
    assert all(abs(got[str(e)] + want) <= 1 for e in range(11, 16))


def test_only_real_enemies_get_an_adjustment(draft):
    assert sorted(draft["vs"]["blink"], key=int) == ["6", "7", "8", "9", "10"]


def test_query_strings_are_stripped_and_totals_counted(draft):
    assert draft["items"]["blink"][1] == f"{ed.CDN}/b.png"
    assert draft["heroes"][0][2] == "antimage"
    assert draft["totals"] == {"matches": 20, "buys": 20}


def test_tenths():
    assert ed.tenths(0.0123) == 12 and ed.tenths(-0.0126) == -13


def test_enemy_adjustments_match_the_melted_table(tmp_path, monkeypatch, draft):
    # several items, both sides, missing heroes: same numbers as melting one row per (buy, enemy)
    rng = np.random.default_rng(1)
    n = 3000
    scored = pd.DataFrame({
        "match_id": rng.integers(0, 40, n), "team": rng.choice(["radiant", "dire"], n), "hero_id": rng.integers(1, 4, n),
        "item_key": rng.choice(["c", "a", "b"], n), "delta_w_5m": rng.random(n) - 0.5,
        "radiant_win": rng.integers(0, 2, n), "p_team_start": rng.random(n), "purchase_time": 600})
    snaps = pd.DataFrame([{"match_id": m, **{f"hero_{s}{i}": None if (m + i) % 9 == 0 else (m + i) % 7 + 1
                                             for s in "rd" for i in range(5)}} for m in range(40)])
    scored.to_csv(tmp_path / "scored.csv", index=False)
    snaps.to_csv(tmp_path / "snaps.csv", index=False)
    assert ed.main() == 0
    got = json.loads((tmp_path / "draft.json").read_text())["vs"]

    scored = pd.read_csv(tmp_path / "scored.csv")
    stats = scored.groupby("item_key")["delta_w_5m"].agg(["sum", "size"])
    group = scored.groupby(["hero_id", "item_key"])["delta_w_5m"]
    prior = stats["sum"] / (stats["size"] + ed.K_ITEM)
    base = ((group.sum() + ed.K_HERO * prior.reindex(group.sum().index, level="item_key"))
            / (group.size() + ed.K_HERO))
    scored["resid"] = scored["delta_w_5m"] - base.reindex(
        pd.MultiIndex.from_frame(scored[["hero_id", "item_key"]])).to_numpy()
    rows = scored.join(pd.read_csv(tmp_path / "snaps.csv").set_index("match_id"), on="match_id")
    long = pd.concat([rows[rows["team"] == side].melt(
        id_vars=["item_key", "resid"], value_vars=[f"hero_{e}{i}" for i in range(5)], value_name="enemy")
        for side, e in (("radiant", "d"), ("dire", "r"))]).dropna(subset=["enemy"])
    long["resid"] -= long.groupby("item_key")["resid"].transform("mean")
    want: dict = {}
    for (item, enemy), r in long.groupby(["item_key", "enemy"])["resid"]:
        if len(r) >= ed.MIN_ENEMY_BUYS:
            want.setdefault(item, {})[str(int(enemy))] = [ed.tenths(r.sum() / (len(r) + ed.K_ENEMY)), len(r)]
    assert want and got == want
