import pandas as pd
import pytest

import wpa_breakdown as wb


def test_clustered_ci_widens_when_a_match_repeats_one_result():
    values = pd.Series([0.1, 0.1, -0.1, -0.1] * 25)
    independent = wb.clustered_ci(values, pd.Series(range(100)))
    clustered = wb.clustered_ci(values, pd.Series(range(100)) // 2)
    assert independent[0] == pytest.approx(0)
    assert clustered[2] - clustered[1] > independent[2] - independent[1]


def test_clustered_ci_empty():
    out = wb.clustered_ci(pd.Series([None], dtype=float), pd.Series([1]))
    assert all(pd.isna(v) for v in out)


@pytest.mark.parametrize("buys,expected", [(99, "too_few"), (100, "thin"), (299, "thin"), (300, "solid")])
def test_tier(buys, expected):
    assert wb.tier(buys) == expected


def scored(item, buys, dw, won):
    return pd.DataFrame({"match_id": range(buys), "item_key": item, "won": won, "p_team_start": 0.5,
                         "purchase_time": 600, "delta_w_5m": [dw + (i % 2) * 0.01 for i in range(buys)],
                         "delta_w_10m": dw, "delta_w": dw})


def test_overrated_and_underrated():
    frame = pd.concat([scored("flattered", 400, -0.03, 1.0), scored("hidden_gem", 400, 0.03, 0.0),
                       scored("fair", 400, 0.0, 0.5), scored("rare", 50, 0.2, 1.0)], ignore_index=True)
    table = wb.breakdown(frame, ["item_key"], "5m").set_index("item_key")
    assert table.loc["flattered", "perception"] == "overrated"
    assert table.loc["hidden_gem", "perception"] == "underrated"
    assert table.loc["rare", "perception"] == "too_few"
    assert table.loc["hidden_gem", "verdict"] == "helps"
