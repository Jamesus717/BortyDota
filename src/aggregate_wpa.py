"""Aggregate scored item actions into support-aware WPA result tables."""

from __future__ import annotations

import os
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_INPUT = DATA_DIR / "wpa" / "scored_actions.csv"
DEFAULT_OUTPUT = DATA_DIR / "wpa" / "results.json"
DEFAULT_DIAGNOSTICS = DATA_DIR / "wpa" / "aggregation_diagnostics.json"


def purchase_phase(value: float) -> str:
    minutes = int(value) // 60
    if minutes < 10:
        return "0-10m"
    if minutes < 20:
        return "10-20m"
    if minutes < 30:
        return "20-30m"
    return "30m+"


def initial_probability_band(value: float) -> str:
    if value < 0.4:
        return "losing"
    if value <= 0.6:
        return "even"
    return "favored"


def bootstrap_interval(
    match_means: pd.Series,
    repetitions: int,
    rng: np.random.Generator,
) -> list[float | None]:
    values = match_means.to_numpy(dtype=float)
    if len(values) < 2:
        return [None, None]
    sampled = rng.choice(values, size=(repetitions, len(values)), replace=True)
    percentiles = np.percentile(sampled.mean(axis=1), [2.5, 97.5])
    return [float(percentiles[0]), float(percentiles[1])]


def to_int(value: Any) -> int | None:
    if pd.isna(value):
        return None
    return int(value)


def aggregate_group(
    group: pd.DataFrame,
    *,
    min_actions: int,
    rng: np.random.Generator,
    bootstrap_repetitions: int,
) -> dict[str, Any]:
    match_groups = group.groupby("match_id", sort=False)
    match_delta = match_groups["delta_w"].mean()
    match_initial = match_groups["p_team_start"].mean()
    match_end = match_groups["p_team_end"].mean()
    match_win_rate = match_groups["buyer_win"].mean()
    sample_size = int(len(group))
    match_count = int(len(match_delta))
    supported = sample_size >= min_actions
    return {
        "hero_id": to_int(group["hero_id"].iloc[0]),
        "item_id": to_int(group["item_id"].iloc[0]),
        "item_key": str(group["item_key"].iloc[0]),
        "item_name": str(group["item_name"].iloc[0]),
        "sample_size": sample_size,
        "match_count": match_count,
        "supported": supported,
        "support_status": "supported" if supported else "exploratory",
        "mean_initial_win_probability": float(group["p_team_start"].mean()),
        "mean_end_win_probability": float(group["p_team_end"].mean()),
        "mean_delta_w": float(group["delta_w"].mean()),
        "median_delta_w": float(group["delta_w"].median()),
        "delta_w_std": float(group["delta_w"].std(ddof=1))
        if sample_size > 1
        else None,
        "match_balanced_initial_win_probability": float(match_initial.mean()),
        "match_balanced_end_win_probability": float(match_end.mean()),
        "match_balanced_delta_w": float(match_delta.mean()),
        "win_rate": float(group["buyer_win"].mean()),
        "match_balanced_win_rate": float(match_win_rate.mean()),
        "delta_w_bootstrap_95_ci": bootstrap_interval(
            match_delta,
            bootstrap_repetitions,
            rng,
        ),
        "end_reason_counts": {
            str(key): int(value)
            for key, value in group["end_reason"].value_counts().items()
        },
    }


def add_ranks(
    records: list[dict[str, Any]],
    *,
    partition_columns: list[str],
) -> None:
    partitions: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for record in records:
        partition = tuple(record.get(column) for column in partition_columns)
        partitions.setdefault(partition, []).append(record)
    for partition_records in partitions.values():
        eligible = [
            record
            for record in partition_records
            if record["supported"] and record["match_count"] >= 2
        ]
        eligible.sort(
            key=lambda record: (
                -float(record["match_balanced_delta_w"]),
                -float(record["mean_delta_w"]),
                str(record["item_key"]),
            )
        )
        ranks = {
            id(record): rank for rank, record in enumerate(eligible, start=1)
        }
        for record in partition_records:
            record["rank"] = ranks.get(id(record))


def aggregate_records(
    frame: pd.DataFrame,
    *,
    group_columns: list[str],
    min_actions: int,
    rng: np.random.Generator,
    bootstrap_repetitions: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for _, group in frame.groupby(group_columns, dropna=False, sort=False):
        record = aggregate_group(
            group,
            min_actions=min_actions,
            rng=rng,
            bootstrap_repetitions=bootstrap_repetitions,
        )
        if "hero_id" not in group_columns:
            record["hero_id"] = None
        records.append(record)
    add_ranks(
        records,
        partition_columns=["hero_id"] if "hero_id" in group_columns else [],
    )
    return records


def context_records(
    frame: pd.DataFrame,
    *,
    min_actions: int,
    rng: np.random.Generator,
    bootstrap_repetitions: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for context_type, context_column in (
        ("purchase_phase", "purchase_phase"),
        ("initial_probability_band", "initial_probability_band"),
    ):
        group_columns = [
            "hero_id",
            "item_id",
            "item_key",
            "item_name",
            context_column,
        ]
        for _, group in frame.groupby(group_columns, dropna=False, sort=False):
            record = aggregate_group(
                group,
                min_actions=min_actions,
                rng=rng,
                bootstrap_repetitions=bootstrap_repetitions,
            )
            record["context_type"] = context_type
            record["context_value"] = str(group[context_column].iloc[0])
            records.append(record)
    add_ranks(
        records,
        partition_columns=["hero_id", "context_type", "context_value"],
    )
    return records


def aggregate(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    output_path = Path(args.output)
    diagnostics_path = Path(args.diagnostics)
    required = {
        "action_id",
        "match_id",
        "hero_id",
        "item_id",
        "item_key",
        "item_name",
        "purchase_time",
        "end_reason",
        "p_team_start",
        "p_team_end",
        "delta_w",
        "radiant_win",
        "team",
    }
    # Only these columns: the whole scored table does not fit in RAM with every buy (8.4M rows).
    frame = pd.read_csv(input_path, usecols=lambda column: column in required)
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"scored action table is missing columns: {missing}")
    if frame.empty:
        raise ValueError("scored action table is empty")

    numeric_columns = [
        "match_id",
        "hero_id",
        "item_id",
        "purchase_time",
        "p_team_start",
        "p_team_end",
        "delta_w",
        "radiant_win",
    ]
    for column in numeric_columns:
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    frame["buyer_win"] = np.where(
        frame["team"].str.lower() == "radiant",
        frame["radiant_win"],
        1 - frame["radiant_win"],
    )
    frame["purchase_phase"] = frame["purchase_time"].map(purchase_phase)
    frame["initial_probability_band"] = frame["p_team_start"].map(
        initial_probability_band
    )

    # A hero is one player in a match, so a repeated pair means later core buys are in too.
    later_buys = frame.duplicated(["match_id", "hero_id"]).any()
    rng = np.random.default_rng(args.seed)
    by_item = aggregate_records(
        frame,
        group_columns=["item_id", "item_key", "item_name"],
        min_actions=args.min_actions,
        rng=rng,
        bootstrap_repetitions=args.bootstrap_repetitions,
    )
    by_hero = aggregate_records(
        frame,
        group_columns=["hero_id", "item_id", "item_key", "item_name"],
        min_actions=args.min_actions,
        rng=rng,
        bootstrap_repetitions=args.bootstrap_repetitions,
    )
    contexts = context_records(
        frame,
        min_actions=args.min_actions,
        rng=rng,
        bootstrap_repetitions=args.bootstrap_repetitions,
    )
    result = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input": str(input_path),
        "prediction_mode": "out_of_sample",
        "action_scope": "all_core_item_purchases" if later_buys else "first_core_item",
        "minimum_actions": args.min_actions,
        "bootstrap_repetitions": args.bootstrap_repetitions,
        "action_count": int(len(frame)),
        "match_count": int(frame["match_id"].nunique()),
        "hero_count": int(frame["hero_id"].nunique()),
        "item_count": int(frame["item_id"].nunique()),
        "overall": by_item,
        "by_hero": by_hero,
        "by_context": contexts,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    diagnostics = {
        "schema_version": 1,
        "generated_at": result["generated_at"],
        "input": str(input_path),
        "output": str(output_path),
        "action_count": result["action_count"],
        "match_count": result["match_count"],
        "supported_overall_items": sum(
            bool(record["supported"]) for record in by_item
        ),
        "supported_hero_items": sum(
            bool(record["supported"]) for record in by_hero
        ),
        "end_reason_counts": {
            str(key): int(value)
            for key, value in frame["end_reason"].value_counts().items()
        },
        "purchase_phase_counts": {
            str(key): int(value)
            for key, value in frame["purchase_phase"].value_counts().items()
        },
        "initial_probability_band_counts": {
            str(key): int(value)
            for key, value in frame[
                "initial_probability_band"
            ].value_counts().items()
        },
    }
    diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
    diagnostics_path.write_text(
        json.dumps(diagnostics, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    print(json.dumps(diagnostics, indent=2))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Aggregate scored WPA actions"
    )
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--diagnostics", default=str(DEFAULT_DIAGNOSTICS))
    parser.add_argument("--min-actions", type=int, default=100)
    parser.add_argument("--bootstrap-repetitions", type=int, default=500)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(aggregate(parse_args()))
