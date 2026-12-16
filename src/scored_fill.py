"""Fill the 5- and 10-minute dW of buys whose game ended before that horizon.

score_wpa.py (from the original prototype) leaves delta_w_5m / delta_w_10m empty when the game ends less than
5 / 10 minutes after the buy. Dropping those rows is survivorship bias against late items:
35-39% of Assault Cuirass, Scythe of Vyse and Satanic buys go, against 2-7% of Radiance and
Blink buys, and they are the games where the buy's team swung the result. On 14k 7.42a games
that halved AC's 5-minute dW (1.78 -> 0.89) and wiped out Scythe's (1.07 -> 0.03), which made
first items look like they mattered most (Borty, 2026-11-27).

The fill is the same rule export_v2.py uses: the horizon stops at the game's last snapshot, so
dW = p_team at the last snapshot minus p_team_start.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HORIZONS = (("delta_w_5m", "p_team_5m", 300), ("delta_w_10m", "p_team_10m", 600))


def last_snapshot(wp: pd.DataFrame) -> pd.DataFrame:
    """Radiant win % and time of each match's last minute snapshot, indexed by int match_id."""
    last = wp.sort_values("snapshot_time").groupby(wp["match_id"].astype("int64"))[["p_radiant", "snapshot_time"]].last()
    return last


def fill_game_end(scored: pd.DataFrame, wp: pd.DataFrame | Path | None) -> pd.DataFrame:
    """Copy of `scored` with empty 5/10-minute dW filled from the last snapshot. Needs match_id,
    team and p_team_start. Rows of matches missing from `wp` stay empty."""
    if isinstance(wp, Path):
        wp = pd.read_csv(wp, usecols=["match_id", "snapshot_time", "p_radiant"]) if wp.exists() else None
    out = scored.copy()
    if wp is None or wp.empty:
        return out
    last = last_snapshot(wp)
    mid = out["match_id"].astype("int64")
    p_rad, end_t = mid.map(last["p_radiant"]), mid.map(last["snapshot_time"])
    radiant = out["team"].astype(str).str.lower().eq("radiant")
    p_team = np.where(radiant, p_rad, 1 - p_rad)
    for dw_col, p_col, horizon in HORIZONS:
        if dw_col not in out:
            continue
        gap = out[dw_col].isna() & p_rad.notna()
        if "purchase_time" in out:  # only games that really ended inside the horizon
            gap &= (out["purchase_time"].clip(lower=0) + horizon > end_t).fillna(False)
        out.loc[gap, dw_col] = p_team[gap.to_numpy()] - out.loc[gap, "p_team_start"]
        if p_col in out:
            out.loc[gap, p_col] = p_team[gap.to_numpy()]
    return out
