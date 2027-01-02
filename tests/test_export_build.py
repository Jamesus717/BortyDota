"""The 1st/2nd/3rd core item tables and timing curves (src/export_build.py), on a tiny made-up dataset."""

import json
import sys

import pandas as pd
import pytest

import export_build as eb


def buys(n, order, item="blink", hero=1, minute=12.0, dw=0.02, start=0):
    """n buys, one per match starting at match id `start`, Radiant, half of them won."""
    return pd.DataFrame({
        "action_id": [f"{start + i}:{order}:{item}" for i in range(n)], "match_id": range(start, start + n),
        "team": "radiant", "radiant_win": [1, 0] * (n // 2) + [1] * (n % 2), "hero_id": hero, "item_key": item,
        "purchase_time": minute * 60, "p_team_start": 0.5, "delta_w_5m": dw, "core_order": order})


@pytest.fixture
def frame():
    return eb.prepare(pd.concat([
        buys(40, 1, dw=0.02), buys(20, 2, dw=-0.01, start=100), buys(16, 3, dw=0.03, start=200),
        buys(10, 1, item="bfury", hero=2, start=300),        # under MIN_ROW_BUYS on hero 2
    ], ignore_index=True))


def test_orders_split_and_keep_the_row_shape(frame):
    tables = eb.order_tables(frame)
    assert set(tables) == {"1", "2", "3"}
    first = tables["1"]["by_hero"]["1"][0]
    assert set(first) == {"key", "dw", "lo", "hi", "wr", "w0", "n", "matches"}
    assert (first["key"], first["n"], first["dw"], first["wr"], first["w0"]) == ("blink", 40, 2.0, 50.0, 50.0)
    assert tables["2"]["by_hero"]["1"][0]["dw"] == -1.0
    assert tables["3"]["by_hero"]["1"][0]["n"] == 16


def test_thin_hero_rows_are_dropped_but_overall_keeps_them(frame):
    tables = eb.order_tables(frame)
    assert "2" not in tables["1"]["by_hero"]                 # 10 bfury buys < MIN_ROW_BUYS
    assert {r["key"] for r in tables["1"]["overall"]} == {"blink", "bfury"}


def test_constant_dw_has_a_zero_width_range(frame):
    row = eb.order_tables(frame)["1"]["overall"][0]
    assert row["lo"] == row["dw"] == row["hi"] == 2.0


def test_buys_without_a_5_minute_dw_are_left_out():
    raw = buys(4, 1)
    raw.loc[0, "delta_w_5m"] = float("nan")
    assert len(eb.prepare(raw)) == 3


def test_curve_needs_enough_buys_per_bin_and_enough_bins():
    n = eb.MIN_POINT_BUYS
    three = pd.concat([buys(n, 1, minute=11, dw=0.01), buys(n, 1, minute=13, dw=0.02, start=n),
                       buys(n, 1, minute=21, dw=-0.01, start=2 * n), buys(n - 1, 1, minute=31, start=3 * n)])
    points = eb.curve(eb.prepare(three))
    assert [p[0] for p in points] == [11.0, 13.0, 21.0]      # the 31-min bin is one buy short
    assert [p[1] for p in points] == [1.0, 2.0, -1.0]
    assert all(p[4] == n for p in points)
    assert eb.curve(eb.prepare(three.iloc[: 2 * n])) == []   # two bins is not a curve


def test_points_sit_at_the_median_minute_of_their_bin():
    n = eb.MIN_POINT_BUYS
    mixed = pd.concat([buys(n, 1, minute=10.2), buys(n, 1, minute=11.8, start=n),
                       buys(n, 1, minute=13, start=2 * n), buys(n, 1, minute=15, start=3 * n)])
    assert [p[0] for p in eb.curve(eb.prepare(mixed))][:1] == [11.0]   # 10-12 bin, median of 10.2 and 11.8


def test_main_adds_build_and_keeps_the_rest(tmp_path, monkeypatch):
    n = eb.MIN_POINT_BUYS
    raw = pd.concat([buys(n, 1, minute=m, start=i * n) for i, m in enumerate((11, 13, 15))]
                    + [buys(20, 2, item="rapier", start=500)])
    raw.drop(columns="core_order").to_csv(tmp_path / "scored.csv", index=False)
    raw.assign(player_slot=0)[["action_id", "match_id", "player_slot", "item_key", "purchase_time", "core_order"]].to_csv(
        tmp_path / "actions.csv", index=False)
    (tmp_path / "items.json").write_text(json.dumps({"blink": {"cost": 2250}, "rapier": {"cost": 5600}}))
    stats = tmp_path / "site.json"
    stats.write_text(json.dumps({"items": {"blink": {"name": "Blink"}}, "overall": ["kept"]}))
    monkeypatch.setattr(sys, "argv", ["x", "--scored", str(tmp_path / "scored.csv"),
                                      "--actions", str(tmp_path / "actions.csv"), "--site-stats", str(stats),
                                      "--constants", str(tmp_path / "items.json")])
    assert eb.main() == 0
    site = json.loads(stats.read_text())
    assert site["overall"] == ["kept"]
    build = site["build"]
    assert build["window"] == "5m" and build["buys"] == 3 * n + 20
    assert list(build["curves"]["item"]) == ["blink"] and list(build["curves"]["hero_item"]) == ["1:blink"]
    assert build["order"]["2"] == {"overall": [], "by_hero": {}}   # rapier isn't a site item
    assert build["rule"]["min_cost"] == 2000 and build["rule"]["moved"] == 0
    assert [r["key"] for r in build["first_item"]["overall"]] == ["blink"]
    assert "match_id" not in stats.read_text()


def test_core_items_that_were_never_first_get_a_name(tmp_path):
    (tmp_path / "items.json").write_text(json.dumps({
        "octarine_core": {"dname": "Octarine Core", "cost": 5100, "img": "/o.png?t=1"}, "rare": {"dname": "Rare"}, "odd": {}}))
    items = {"blink": {"name": "kept"}}
    rows = [{"key": k, "n": n} for k, n in (("blink", 99), ("octarine_core", 99), ("rare", 2), ("odd", 99))]
    eb.add_missing_items(items, rows, tmp_path / "items.json")
    assert items == {"blink": {"name": "kept"},
                     "octarine_core": {"name": "Octarine Core", "cost": 5100, "img": eb.CDN + "/o.png"}}


def test_curve_edges_follow_the_points_and_leave_them_alone():
    n = eb.MIN_POINT_BUYS
    f = eb.prepare(pd.concat([buys(n, 1, minute=m, start=i * n) for i, m in enumerate((5, 21, 70))]))
    build = eb.build(f)
    assert build["curves"]["item"]["blink"] == eb.curve(f) and all(len(p) == 5 for p in eb.curve(f))
    edges = [[0, 10], [20, 23], [60, None]]
    assert [e[0] for e in edges] == [v for v in eb.BIN_EDGES if v in (0, 20, 60)]
    assert build["curves"]["edges"] == {"item": {"blink": edges}, "hero_item": {"1:blink": edges}}
