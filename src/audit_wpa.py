"""Audit WPA action integrity, model symmetry, and shuffled-label behavior."""

from __future__ import annotations

import os
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

try:
    from .build_snapshots import metadata_players
    from .extract_item_actions import (
        DEFAULT_CONSTANTS_DIR,
        DEFAULT_MATCHES_DIR,
        item_count,
        load_item_constants,
        read_json,
        sorted_inventory_snapshots,
    )
    from .score_wpa import calibrated_probabilities
    from .train_model import mirrored_training_frame, remove_ability_features
except ImportError:
    from build_snapshots import metadata_players
    from extract_item_actions import (
        DEFAULT_CONSTANTS_DIR,
        DEFAULT_MATCHES_DIR,
        item_count,
        load_item_constants,
        read_json,
        sorted_inventory_snapshots,
    )
    from score_wpa import calibrated_probabilities
    from train_model import mirrored_training_frame, remove_ability_features


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_ACTIONS = DATA_DIR / "wpa" / "actions.csv"
DEFAULT_SCORED_ACTIONS = DATA_DIR / "wpa" / "scored_actions.csv"
DEFAULT_MODEL = DATA_DIR / "model" / "wpa_win_probability.joblib"
DEFAULT_SNAPSHOTS = DATA_DIR / "snapshots.csv"
DEFAULT_MATCHES_DIR = DATA_DIR / "matches"
DEFAULT_OUTPUT = DATA_DIR / "wpa" / "audit.json"


def as_int(value: Any, field: str) -> int:
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return int(value)
    if isinstance(value, str) and value.strip():
        parsed = float(value)
        if parsed.is_integer():
            return int(parsed)
    raise ValueError(f"{field} is not an integer: {value!r}")


def load_table(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"missing WPA table: {path}")
    return pd.read_csv(path)


def action_table_audit(actions: pd.DataFrame) -> dict[str, Any]:
    accepted = actions[actions["candidate_status"] == "accepted"].copy()
    player_match = accepted.groupby(["match_id", "player_slot"]).size()
    split_sets = {
        str(split): set(
            int(match_id)
            for match_id in accepted.loc[
                accepted["split"] == split, "match_id"
            ].unique()
        )
        for split in ("train", "calibration", "test")
    }
    return {
        "candidate_rows": int(len(actions)),
        "accepted_rows": int(len(accepted)),
        "duplicate_action_ids": int(actions["action_id"].duplicated().sum()),
        "duplicate_accepted_player_matches": int((player_match > 1).sum()),
        "accepted_missing_item_ids": int(accepted["item_id"].isna().sum()),
        "accepted_missing_item_keys": int(accepted["item_key"].isna().sum()),
        "split_overlap": bool(
            split_sets["train"] & split_sets["calibration"]
            or split_sets["train"] & split_sets["test"]
            or split_sets["calibration"] & split_sets["test"]
        ),
        "accepted_split_counts": {
            split: int((accepted["split"] == split).sum())
            for split in ("train", "calibration", "test")
        },
    }


def raw_inventory_audit(
    actions: pd.DataFrame,
    *,
    matches_dir: Path,
    items_path: Path,
) -> dict[str, Any]:
    accepted = actions[actions["candidate_status"] == "accepted"].copy()
    _, items_by_id = load_item_constants(items_path)
    grouped: dict[str, list[int]] = defaultdict(list)
    for index, source_path in accepted["source_path"].items():
        grouped[str(source_path)].append(index)

    errors: list[str] = []
    checked = 0
    for source_path_string, indices in sorted(grouped.items()):
        source_path = Path(source_path_string)
        if not source_path.exists():
            source_path = matches_dir / f"{int(accepted.loc[indices[0], 'match_id'])}.json"
        match = read_json(source_path)
        metadata = metadata_players(match)
        for index in indices:
            row = accepted.loc[index]
            checked += 1
            slot = as_int(row["player_slot"], "player_slot")
            item_id = as_int(row["item_id"], "item_id")
            if item_id not in items_by_id:
                errors.append(f"{row['action_id']}:unknown_item_id")
                continue
            metadata_player = metadata.get(slot)
            if metadata_player is None:
                errors.append(f"{row['action_id']}:missing_metadata_player")
                continue
            snapshots = sorted_inventory_snapshots(metadata_player)
            purchase_time = as_int(row["purchase_time"], "purchase_time")
            first_seen = as_int(
                row["inventory_first_seen_time"],
                "inventory_first_seen_time",
            )
            last_seen = as_int(
                row["inventory_last_seen_time"],
                "inventory_last_seen_time",
            )
            duration = as_int(row["match_duration"], "match_duration")
            before = [
                snapshot
                for snapshot in snapshots
                if int(snapshot["game_time"]) < purchase_time
            ]
            if before and item_count(before[-1], item_id) > 0:
                errors.append(f"{row['action_id']}:item_present_before_purchase")
            actual_first = next(
                (
                    int(snapshot["game_time"])
                    for snapshot in snapshots
                    if int(snapshot["game_time"]) >= purchase_time
                    and item_count(snapshot, item_id) > 0
                ),
                None,
            )
            if actual_first != first_seen:
                errors.append(f"{row['action_id']}:first_seen_mismatch")
            last_snapshot = next(
                (
                    snapshot
                    for snapshot in snapshots
                    if int(snapshot["game_time"]) == last_seen
                ),
                None,
            )
            if last_snapshot is None or item_count(last_snapshot, item_id) == 0:
                errors.append(f"{row['action_id']}:last_seen_not_held")
            if not 0 <= first_seen < duration:
                errors.append(f"{row['action_id']}:invalid_first_seen_time")
            if not 0 <= last_seen < duration:
                errors.append(f"{row['action_id']}:invalid_last_seen_time")
    return {
        "checked_actions": checked,
        "error_count": len(errors),
        "errors": errors[:50],
        "truncated_errors": max(0, len(errors) - 50),
    }


def scored_action_audit(scored: pd.DataFrame) -> dict[str, Any]:
    numeric = [
        "purchase_time",
        "start_state_time",
        "end_state_time",
        "match_duration",
        "p_radiant_start",
        "p_radiant_end",
        "p_team_start",
        "p_team_end",
        "delta_w",
    ]
    for column in numeric:
        scored[column] = pd.to_numeric(scored[column], errors="raise")
    invalid_window = (
        (scored["start_state_time"] >= scored["purchase_time"])
        | (scored["start_state_time"] >= scored["end_state_time"])
        | (scored["end_state_time"] >= scored["match_duration"])
        | (scored["purchase_time"] <= 0)
        | (scored["purchase_time"] >= scored["match_duration"])
    )
    p_columns = [
        "p_radiant_start",
        "p_radiant_end",
        "p_team_start",
        "p_team_end",
    ]
    invalid_probability = (
        (scored[p_columns] < 0).any(axis=1)
        | (scored[p_columns] > 1).any(axis=1)
    )
    expected_delta = scored["p_team_end"] - scored["p_team_start"]
    delta_mismatch = ~np.isclose(
        scored["delta_w"],
        expected_delta,
        atol=1e-9,
        rtol=1e-9,
    )
    invalid_team_conversion = (
        (
            (scored["team"].str.lower() == "radiant")
            & ~np.isclose(
                scored["p_team_start"],
                scored["p_radiant_start"],
            )
        )
        | (
            (scored["team"].str.lower() == "dire")
            & ~np.isclose(
                scored["p_team_start"],
                1 - scored["p_radiant_start"],
            )
        )
    )
    return {
        "scored_rows": int(len(scored)),
        "duplicate_action_ids": int(scored["action_id"].duplicated().sum()),
        "invalid_windows": int(invalid_window.sum()),
        "invalid_probabilities": int(invalid_probability.sum()),
        "delta_mismatches": int(delta_mismatch.sum()),
        "invalid_team_conversions": int(invalid_team_conversion.sum()),
        "prediction_modes": {
            str(key): int(value)
            for key, value in scored["prediction_mode"].value_counts().items()
        },
    }


def item_label_shuffle_audit(
    scored: pd.DataFrame,
    *,
    repetitions: int,
    minimum_actions: int,
    seed: int,
) -> dict[str, Any]:
    frame = scored.copy()
    frame["delta_w"] = pd.to_numeric(frame["delta_w"], errors="raise")
    strata = ["hero_id", "purchase_phase", "initial_probability_band"]
    if not set(strata).issubset(frame.columns):
        frame["purchase_phase"] = (
            pd.to_numeric(frame["purchase_time"], errors="raise") // 600
        )
        frame["initial_probability_band"] = pd.cut(
            pd.to_numeric(frame["p_team_start"], errors="raise"),
            bins=[-np.inf, 0.4, 0.6, np.inf],
            labels=["losing", "even", "favored"],
            include_lowest=True,
        ).astype(str)
    grouped = frame.groupby("item_key")["delta_w"]
    supported = grouped.size()
    supported_items = supported[supported >= minimum_actions].index
    if len(supported_items) < 2:
        return {
            "repetitions": repetitions,
            "supported_items": int(len(supported_items)),
            "status": "insufficient_support",
        }

    def spread(values: pd.Series) -> float:
        means = values.groupby(frame.loc[values.index, "item_key"]).mean()
        means = means[means.index.isin(supported_items)]
        return float((means - values.mean()).abs().max())

    observed = spread(frame["delta_w"])
    rng = np.random.default_rng(seed)
    labels = frame["item_key"].to_numpy(dtype=object)
    shuffled_spreads: list[float] = []
    for _ in range(repetitions):
        shuffled = labels.copy()
        for _, indices in frame.groupby(strata, sort=False).groups.items():
            positions = np.asarray(list(indices), dtype=int)
            shuffled[positions] = rng.permutation(shuffled[positions])
        permuted = frame["delta_w"].copy()
        permuted_frame = frame.copy()
        permuted_frame["item_key"] = shuffled
        means = permuted_frame.groupby("item_key")["delta_w"].mean()
        means = means[means.index.isin(supported_items)]
        shuffled_spreads.append(float((means - permuted.mean()).abs().max()))
    return {
        "repetitions": repetitions,
        "supported_items": int(len(supported_items)),
        "observed_max_abs_item_mean_delta": observed,
        "shuffle_mean_max_abs_item_mean_delta": float(np.mean(shuffled_spreads)),
        "shuffle_95th_percentile": float(np.percentile(shuffled_spreads, 95)),
        "empirical_exceedance_rate": float(
            np.mean(np.asarray(shuffled_spreads) >= observed)
        ),
        "status": "informational",
    }


def symmetry_audit(
    snapshots_path: Path,
    artifact: dict[str, Any],
    *,
    rows: int,
    seed: int,
) -> dict[str, Any]:
    frame = pd.read_csv(snapshots_path)
    if len(frame) > rows:
        frame = frame.sample(rows, random_state=seed)
    frame, _ = remove_ability_features(frame)
    mirrored = mirrored_training_frame(frame, artifact.get("mirror_version", 1))
    original_probabilities = calibrated_probabilities(frame, artifact)
    mirrored_probabilities = calibrated_probabilities(mirrored, artifact)
    errors = np.abs(mirrored_probabilities - (1 - original_probabilities))
    return {
        "rows": int(len(frame)),
        "mean_absolute_error": float(np.mean(errors)),
        "max_absolute_error": float(np.max(errors)),
        "passes_threshold": bool(
            np.mean(errors) <= 0.02 and np.max(errors) <= 0.15
        ),
    }


def audit(args: argparse.Namespace) -> int:
    actions = load_table(Path(args.actions))
    scored = load_table(Path(args.scored_actions))
    artifact = joblib.load(Path(args.model))
    if not isinstance(artifact, dict):
        raise ValueError("WPA model artifact is not a dictionary")
    feature_columns = artifact.get("feature_columns", [])
    action_features = [
        column
        for column in feature_columns
        if str(column).startswith(("item_", "backpack_", "neutral_"))
    ]
    action_table = action_table_audit(actions)
    raw_inventory = raw_inventory_audit(
        actions,
        matches_dir=Path(args.matches_dir),
        items_path=Path(args.constants_dir) / "items.json",
    )
    scored_metrics = scored_action_audit(scored)
    symmetry = symmetry_audit(
        Path(args.snapshots),
        artifact,
        rows=args.symmetry_rows,
        seed=args.seed,
    )
    shuffle = item_label_shuffle_audit(
        scored,
        repetitions=args.shuffle_repetitions,
        minimum_actions=args.shuffle_min_actions,
        seed=args.seed,
    )
    failures = {
        "duplicate_action_ids": action_table["duplicate_action_ids"],
        "duplicate_accepted_player_matches": action_table[
            "duplicate_accepted_player_matches"
        ],
        "accepted_missing_item_ids": action_table["accepted_missing_item_ids"],
        "accepted_missing_item_keys": action_table["accepted_missing_item_keys"],
        "split_overlap": int(action_table["split_overlap"]),
        "raw_inventory_errors": raw_inventory["error_count"],
        "scored_duplicate_action_ids": scored_metrics["duplicate_action_ids"],
        "invalid_windows": scored_metrics["invalid_windows"],
        "invalid_probabilities": scored_metrics["invalid_probabilities"],
        "delta_mismatches": scored_metrics["delta_mismatches"],
        "invalid_team_conversions": scored_metrics["invalid_team_conversions"],
        "action_blind_artifact": int(not artifact.get("action_blind")),
        "action_identity_features": len(action_features),
        "symmetry": int(not symmetry["passes_threshold"]),
    }
    hard_failures = {key: value for key, value in failures.items() if value}
    report = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "actions": action_table,
        "raw_inventory": raw_inventory,
        "scored_actions": scored_metrics,
        "model": {
            "action_blind": bool(artifact.get("action_blind")),
            "action_identity_features": action_features,
        },
        "symmetry": symmetry,
        "item_label_shuffle": shuffle,
        "failures": failures,
        "passes": not hard_failures,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2))
    if hard_failures:
        raise RuntimeError(f"WPA audit failed: {hard_failures}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit WPA extraction and scoring")
    parser.add_argument("--actions", default=str(DEFAULT_ACTIONS))
    parser.add_argument("--scored-actions", default=str(DEFAULT_SCORED_ACTIONS))
    parser.add_argument("--model", default=str(DEFAULT_MODEL))
    parser.add_argument("--snapshots", default=str(DEFAULT_SNAPSHOTS))
    parser.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    parser.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--symmetry-rows", type=int, default=1000)
    parser.add_argument("--shuffle-repetitions", type=int, default=100)
    parser.add_argument("--shuffle-min-actions", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(audit(parse_args()))
