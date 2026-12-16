import numpy as np
import pandas as pd
import pytest

from aggregate_wpa import bootstrap_interval, initial_probability_band, purchase_phase
from score_wpa import as_int, team_probability


@pytest.mark.parametrize("seconds,phase", [(0, "0-10m"), (599, "0-10m"), (600, "10-20m"),
                                           (1199, "10-20m"), (1200, "20-30m"), (1800, "30m+")])
def test_purchase_phase(seconds, phase):
    assert purchase_phase(seconds) == phase


@pytest.mark.parametrize("p,band", [(0.39, "losing"), (0.4, "even"), (0.6, "even"), (0.61, "favored")])
def test_probability_band(p, band):
    assert initial_probability_band(p) == band


def test_team_probability_flips_for_dire():
    assert team_probability("radiant", 0.7) == 0.7
    assert team_probability("dire", 0.7) == pytest.approx(0.3)
    with pytest.raises(ValueError):
        team_probability("Radiant", 0.7)


def test_bootstrap_interval_covers_the_mean_and_needs_two_matches():
    values = pd.Series(np.random.default_rng(1).normal(0.05, 0.2, 500))
    low, high = bootstrap_interval(values, 500, np.random.default_rng(2))
    assert low < values.mean() < high
    assert bootstrap_interval(pd.Series([0.1]), 500, np.random.default_rng(2)) == [None, None]


def test_as_int():
    assert as_int("12.0", "x") == 12 and as_int(3.0, "x") == 3 and as_int(np.int64(4), "x") == 4
    with pytest.raises(ValueError):
        as_int(1.5, "x")
