"""Per-item breakdown of scored purchases: the numbers players would act on.

For each item (all heroes, optionally split by core-item order) it reports:
- buys, raw win rate, and W (team win % at purchase, i.e. how far ahead buyers were)
- dW over three windows: 5 min, 10 min, and until sold/upgraded/game end
- a 95% interval per window (match-clustered, so one game can't count 10 times)
- a confidence tier for colouring: solid / thin / too_few
- "overrated" / "underrated": high win rate but dW <= 0, or low win rate but dW > 0

    python src/wpa_breakdown.py                       # every item, all orders
    python src/wpa_breakdown.py --by-order            # 1st, 2nd, 3rd+ core item
    python src/wpa_breakdown.py --scored data/_compare_slot/scored_actions.csv
"""

from __future__ import annotations

import os
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scored_fill import fill_game_end

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
WINDOWS = {"5m": "delta_w_5m", "10m": "delta_w_10m", "end": "delta_w"}
SOLID_BUYS = 300
MIN_BUYS = 100


def clustered_ci(values: pd.Series, matches: pd.Series) -> tuple[float, float, float]:
    """Mean and 95% interval, treating each match as one independent unit."""
    frame = pd.DataFrame({"v": values.to_numpy(), "m": matches.to_numpy()}).dropna()
    if frame.empty:
        return np.nan, np.nan, np.nan
    mean = frame["v"].mean()
    per_match = frame.assign(r=frame["v"] - mean).groupby("m")["r"].sum()
    se = np.sqrt((per_match ** 2).sum()) / len(frame)
    return mean, mean - 1.96 * se, mean + 1.96 * se


def tier(buys: int) -> str:
    if buys < MIN_BUYS:
        return "too_few"
    if buys < SOLID_BUYS:
        return "thin"
    return "solid"


def verdict(low: float, high: float) -> str:
    if low > 0:
        return "helps"
    if high < 0:
        return "hurts"
    return "unclear"


def breakdown(scored: pd.DataFrame, group_cols: list[str], headline: str) -> pd.DataFrame:
    rows = []
    for key, g in scored.groupby(group_cols, dropna=False):
        key = key if isinstance(key, tuple) else (key,)
        row = dict(zip(group_cols, key))
        row["buys"] = len(g)
        row["matches"] = g["match_id"].nunique()
        row["win_rate"] = g["won"].mean()
        row["w_at_buy"] = g["p_team_start"].mean()
        row["purchase_min"] = g["purchase_time"].median() / 60
        for name, col in WINDOWS.items():
            mean, low, high = clustered_ci(pd.to_numeric(g[col], errors="coerce"), g["match_id"])
            row[f"dw_{name}"], row[f"dw_{name}_low"], row[f"dw_{name}_high"] = mean, low, high
        low, high = row[f"dw_{headline}_low"], row[f"dw_{headline}_high"]
        row["tier"] = tier(row["buys"])
        row["verdict"] = verdict(low, high) if row["tier"] != "too_few" else "too_few"
        rows.append(row)
    out = pd.DataFrame(rows)
    # Over/underrated: what the win rate says vs what dW says.
    overall_wr = scored["won"].mean()
    out["perception"] = "fair"
    out.loc[(out["win_rate"] > overall_wr + 0.02) & (out["verdict"].isin(["hurts", "unclear"]))
            & (out[f"dw_{headline}"] <= 0), "perception"] = "overrated"
    out.loc[(out["win_rate"] < overall_wr - 0.02) & (out["verdict"] == "helps"), "perception"] = "underrated"
    out.loc[out["tier"] == "too_few", "perception"] = "too_few"
    return out.sort_values(f"dw_{headline}", ascending=False)


def load(scored_path: Path, actions_path: Path) -> pd.DataFrame:
    scored = pd.read_csv(scored_path, dtype={"action_id": str})
    scored = fill_game_end(scored, scored_path.parent / "minute_wp.csv")   # games that ended inside 5/10 min
    if "core_order" not in scored.columns and actions_path.exists():
        actions = pd.read_csv(actions_path, dtype={"action_id": str}, usecols=lambda c: c in ("action_id", "core_order"))
        if "core_order" in actions.columns:
            scored = scored.merge(actions, on="action_id", how="left")
    radiant = scored["team"].str.lower().eq("radiant")
    scored["won"] = np.where(radiant, scored["radiant_win"], 1 - scored["radiant_win"]).astype(float)
    return scored


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scored", default=str(DATA_DIR / "wpa" / "scored_actions.csv"))
    ap.add_argument("--actions", default=str(DATA_DIR / "wpa" / "actions.csv"))
    ap.add_argument("--by-order", action="store_true", help="split by 1st / 2nd / 3rd+ core item")
    ap.add_argument("--hero", type=int, help="only this hero_id")
    ap.add_argument("--headline", choices=list(WINDOWS), default="5m")
    ap.add_argument("--output", help="write the table as JSON here")
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args()

    scored = load(Path(args.scored), Path(args.actions))
    if args.hero:
        scored = scored[scored["hero_id"] == args.hero]
    group = ["item_key"]
    if args.by_order and "core_order" in scored.columns:
        scored["order"] = scored["core_order"].clip(upper=3).map({1: "1st", 2: "2nd", 3: "3rd+"})
        group = ["order", "item_key"]
    table = breakdown(scored, group, args.headline)
    if args.output:
        Path(args.output).write_text(table.to_json(orient="records", indent=1), encoding="utf-8")

    shown = table[table["tier"] != "too_few"]
    cols = group + ["buys", "win_rate", "w_at_buy", "dw_5m", "dw_10m", "dw_end", "tier", "verdict", "perception"]
    with pd.option_context("display.width", 200, "display.max_rows", 500):
        fmt = shown[cols].copy()
        for c in ["win_rate", "w_at_buy", "dw_5m", "dw_10m", "dw_end"]:
            fmt[c] = (100 * fmt[c]).round(1)
        print(f"{len(scored)} buys, {scored['match_id'].nunique()} matches; "
              f"{len(shown)} groups with {MIN_BUYS}+ buys (headline window: {args.headline})")
        print(fmt.head(args.top).to_string(index=False))
        print("...")
        print(fmt.tail(min(args.top, 10)).to_string(index=False))
        print("\nOverrated (high win rate, dW not positive):",
              ", ".join(shown[shown.perception == "overrated"]["item_key"].astype(str).head(15)))
        print("Underrated (low win rate, dW positive):",
              ", ".join(shown[shown.perception == "underrated"]["item_key"].astype(str).head(15)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
