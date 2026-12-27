"""Score validated item actions with out-of-sample team-perspective WPA."""

from __future__ import annotations

import os
import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import joblib
import numpy as np
import pandas as pd

try:
    from .build_snapshots import build_match_rows
    from .extract_item_actions import (
        DEFAULT_CONSTANTS_DIR,
        DEFAULT_MATCHES_DIR,
        load_target_constants,
        read_json,
    )
    from .train_model import (
        apply_time_bucket_calibrators,
        mirrored_training_frame,
        remove_ability_features,
    )
except ImportError:
    from build_snapshots import build_match_rows
    from extract_item_actions import (
        DEFAULT_CONSTANTS_DIR,
        DEFAULT_MATCHES_DIR,
        load_target_constants,
        read_json,
    )
    from train_model import (
        apply_time_bucket_calibrators,
        mirrored_training_frame,
        remove_ability_features,
    )


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_ACTIONS = DATA_DIR / "wpa" / "actions.csv"
DEFAULT_MODEL = DATA_DIR / "model" / "wpa_win_probability.joblib"
DEFAULT_OUTPUT = DATA_DIR / "wpa" / "scored_actions.csv"
DEFAULT_DIAGNOSTICS = DATA_DIR / "wpa" / "scoring_diagnostics.json"

SCORED_FIELDS = [
    "action_id",
    "source_path",
    "match_id",
    "match_start_time",
    "patch",
    "match_duration",
    "radiant_win",
    "player_slot",
    "team",
    "hero_id",
    "item_key",
    "item_id",
    "item_name",
    "purchase_log_index",
    "purchase_time",
    "inventory_first_seen_time",
    "inventory_last_seen_time",
    "start_state_time",
    "end_state_time",
    "end_reason",
    "action_quality",
    "candidate_status",
    "exclusion_reason",
    "split",
    "p_radiant_start",
    "p_radiant_end",
    "p_team_start",
    "p_team_end",
    "delta_w",
    "horizon_5m_state_time",
    "p_team_5m",
    "delta_w_5m",
    "horizon_10m_state_time",
    "p_team_10m",
    "delta_w_10m",
    "prediction_mode",
    "model_artifact",
]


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


def team_probability(team: str, radiant_probability: float) -> float:
    if team == "radiant":
        return radiant_probability
    if team == "dire":
        return 1.0 - radiant_probability
    raise ValueError(f"unknown action team: {team!r}")


def load_actions(path: Path, nrows: int | None = None) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype={"action_id": str, "source_path": str}, nrows=nrows)
    required = {
        "action_id",
        "candidate_status",
        "source_path",
        "split",
        "start_state_time",
        "end_state_time",
        "team",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"action table is missing columns: {missing}")
    return frame


def _calibrated_probabilities(
    frame: pd.DataFrame,
    artifact: dict[str, Any],
) -> np.ndarray:
    feature_columns = artifact.get("feature_columns")
    preprocessor = artifact.get("preprocessor")
    model = artifact.get("model")
    calibrator = artifact.get("calibrator")
    time_bucket_calibrators = artifact.get("time_bucket_calibrators")
    if not isinstance(feature_columns, list) or preprocessor is None:
        raise ValueError("model artifact has no usable feature schema")
    if model is None or calibrator is None:
        raise ValueError("model artifact has no model or calibrator")

    frame, _ = remove_ability_features(frame)
    missing = sorted(set(feature_columns) - set(frame.columns))
    if missing:
        raise ValueError(f"state rows are missing model features: {missing}")
    transformed = preprocessor.transform(frame[feature_columns])
    raw = model.predict_proba(transformed)[:, 1]
    if isinstance(time_bucket_calibrators, dict):
        return apply_time_bucket_calibrators(
            frame,
            raw,
            time_bucket_calibrators,
            calibrator,
        )
    return calibrator.predict_proba(
        np.log(np.clip(raw, 1e-6, 1 - 1e-6) / np.clip(1 - raw, 1e-6, 1 - 1e-6)).reshape(-1, 1)
    )[:, 1]


def calibrated_probabilities(
    frame: pd.DataFrame,
    artifact: dict[str, Any],
    *,
    enforce_symmetry: bool = True,
) -> np.ndarray:
    frame, _ = remove_ability_features(frame)
    probabilities = _calibrated_probabilities(frame, artifact)
    if not enforce_symmetry:
        return probabilities
    mirrored = mirrored_training_frame(frame, artifact.get("mirror_version", 1))
    mirrored_probabilities = _calibrated_probabilities(
        mirrored,
        artifact,
    )
    return (probabilities + (1.0 - mirrored_probabilities)) / 2.0


def action_state_times(actions: pd.DataFrame) -> set[int]:
    """Every second of one match whose state its actions need."""
    state_times = set()
    for row in actions.itertuples(index=False):
        state_times.add(as_int(row.start_state_time, "start_state_time"))
        state_times.add(as_int(row.end_state_time, "end_state_time"))
        purchase_time = as_int(row.purchase_time, "purchase_time")
        duration = as_int(row.match_duration, "match_duration")
        for horizon in (300, 600):
            horizon_time = purchase_time + horizon
            if horizon_time < duration:
                state_times.add(horizon_time)
    return state_times


def match_state_rows(
    match: dict[str, Any],
    actions: pd.DataFrame,
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
) -> list[dict[str, Any]]:
    """Snapshot rows for every state time one match's actions need."""
    return build_match_rows(
        match,
        current_patch=current_patch,
        ranked_lobby=ranked_lobby,
        ranked_game_mode=ranked_game_mode,
        timestamps=action_state_times(actions),
    )


def score_match_actions(
    match: dict[str, Any],
    actions: pd.DataFrame,
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
    artifact: dict[str, Any],
    model_artifact: str,
) -> list[dict[str, Any]]:
    rows = match_state_rows(match, actions, current_patch=current_patch,
                            ranked_lobby=ranked_lobby, ranked_game_mode=ranked_game_mode)
    state_frame = pd.DataFrame(rows)
    probabilities = calibrated_probabilities(state_frame, artifact)
    probability_by_time = {
        int(timestamp): float(probability)
        for timestamp, probability in zip(
            state_frame["snapshot_time"].to_numpy(),
            probabilities,
        )
    }
    return finish_match_actions(actions, probability_by_time, model_artifact)


def score_matches_batched(
    items: Iterable[tuple[Any, pd.DataFrame]],
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
    artifact: dict[str, Any],
    model_artifact: str,
    batch_rows: int = 5_000,
    state_rows: Any = None,
) -> list[dict[str, Any]]:
    """score_match_actions over many (match, actions) pairs, but the model runs
    once per ~batch_rows state rows instead of once per match. Every step of
    calibrated_probabilities is row-wise, so the numbers are the same; what goes
    away is the per-match preprocessor/LightGBM call overhead. `items` may be a
    generator (matches are loaded lazily and dropped after their rows are built).
    With state_rows (state_rows.StateRows, rows prebuilt in Rust) each item
    carries the match id instead of the match."""
    scored: list[dict[str, Any]] = []
    pending: list[tuple[pd.DataFrame, list[int]]] = []
    rows: list[Any] = []  # row dicts, or one CSV chunk per match (state_rows)
    buffered = 0

    def flush() -> None:
        nonlocal buffered
        if not rows:
            return
        frame = (state_rows.frame(rows, [t for _, times in pending for t in times])
                 if state_rows else pd.DataFrame(rows))
        probabilities = calibrated_probabilities(frame, artifact)
        start = 0
        for actions, times in pending:
            end = start + len(times)
            by_time = {t: float(p) for t, p in zip(times, probabilities[start:end])}
            scored.extend(finish_match_actions(actions, by_time, model_artifact))
            start = end
        pending.clear()
        rows.clear()
        buffered = 0

    for match, actions in items:
        if state_rows:
            times, chunk = state_rows.read(match)
            rows.append(chunk)
        else:
            match_rows = match_state_rows(
                match, actions, current_patch=current_patch,
                ranked_lobby=ranked_lobby, ranked_game_mode=ranked_game_mode)
            times = [int(r["snapshot_time"]) for r in match_rows]
            rows.extend(match_rows)
        pending.append((actions, times))
        buffered += len(times)
        if buffered >= batch_rows:
            flush()
    flush()
    return scored


def finish_match_actions(
    actions: pd.DataFrame,
    probability_by_time: dict[int, float],
    model_artifact: str,
) -> list[dict[str, Any]]:
    scored: list[dict[str, Any]] = []
    for row in actions.to_dict(orient="records"):
        start_time = as_int(row["start_state_time"], "start_state_time")
        end_time = as_int(row["end_state_time"], "end_state_time")
        if start_time >= end_time:
            raise ValueError(
                f"action {row['action_id']} does not have a positive state window"
            )
        if start_time not in probability_by_time or end_time not in probability_by_time:
            raise ValueError(
                f"action {row['action_id']} has no scored state at "
                f"{start_time} or {end_time}"
            )
        p_radiant_start = probability_by_time[start_time]
        p_radiant_end = probability_by_time[end_time]
        team = str(row["team"]).lower()
        p_team_start = team_probability(team, p_radiant_start)
        p_team_end = team_probability(team, p_radiant_end)
        row.update(
            {
                "p_radiant_start": p_radiant_start,
                "p_radiant_end": p_radiant_end,
                "p_team_start": p_team_start,
                "p_team_end": p_team_end,
                "delta_w": p_team_end - p_team_start,
                "horizon_5m_state_time": "",
                "p_team_5m": "",
                "delta_w_5m": "",
                "horizon_10m_state_time": "",
                "p_team_10m": "",
                "delta_w_10m": "",
                "prediction_mode": "out_of_sample",
                "model_artifact": model_artifact,
            }
        )
        purchase_time = as_int(row["purchase_time"], "purchase_time")
        duration = as_int(row["match_duration"], "match_duration")
        for horizon, suffix in ((300, "5m"), (600, "10m")):
            horizon_time = purchase_time + horizon
            if horizon_time >= duration:
                continue
            horizon_probability = probability_by_time[horizon_time]
            p_team_horizon = team_probability(team, horizon_probability)
            row[f"horizon_{suffix}_state_time"] = horizon_time
            row[f"p_team_{suffix}"] = p_team_horizon
            row[f"delta_w_{suffix}"] = p_team_horizon - p_team_start
        scored.append(row)
    return scored


def write_scored_actions(output: Path, records: list[dict[str, Any]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SCORED_FIELDS)
        writer.writeheader()
        writer.writerows(
            {
                field: record.get(field, "")
                for field in SCORED_FIELDS
            }
            for record in records
        )


def score(args: argparse.Namespace) -> int:
    actions_path = Path(args.actions)
    model_path = Path(args.model)
    matches_dir = Path(args.matches_dir)
    output = Path(args.output)
    diagnostics_path = Path(args.diagnostics)
    actions = load_actions(actions_path)
    actions = actions[actions["candidate_status"] == "accepted"].copy()
    if args.split != "all":
        actions = actions[actions["split"] == args.split].copy()
    if actions.empty:
        raise ValueError(f"no accepted actions available for split {args.split!r}")

    artifact = joblib.load(model_path)
    if not isinstance(artifact, dict):
        raise ValueError("model artifact is not a dictionary")
    if not artifact.get("action_blind"):
        raise ValueError(
            "WPA scoring requires an action-blind model artifact; "
            "train with --action-blind"
        )
    current_patch, ranked_lobby, ranked_game_mode = load_target_constants(
        Path(args.constants_dir)
    )
    grouped: dict[str, list[int]] = defaultdict(list)
    for index, value in actions["source_path"].items():
        grouped[str(value)].append(index)

    scored: list[dict[str, Any]] = []
    for source_path_string, indices in sorted(grouped.items()):
        source_path = Path(source_path_string)
        if not source_path.exists():
            source_path = matches_dir / f"{int(actions.loc[indices[0], 'match_id'])}.json"
        if not source_path.exists():
            raise FileNotFoundError(
                f"raw match file for actions is missing: {source_path_string}"
            )
        match = read_json(source_path)
        match_actions = actions.loc[indices]
        scored.extend(
            score_match_actions(
                match,
                match_actions,
                current_patch=current_patch,
                ranked_lobby=ranked_lobby,
                ranked_game_mode=ranked_game_mode,
                artifact=artifact,
                model_artifact=str(model_path),
            )
        )

    scored.sort(key=lambda record: str(record["action_id"]))
    write_scored_actions(output, scored)
    deltas = np.asarray([float(record["delta_w"]) for record in scored])
    horizon_diagnostics: dict[str, Any] = {}
    for suffix in ("5m", "10m"):
        values = [
            float(record[f"delta_w_{suffix}"])
            for record in scored
            if record[f"delta_w_{suffix}"] != ""
        ]
        horizon_diagnostics[suffix] = {
            "available_actions": len(values),
            "mean_delta_w": float(np.mean(values)) if values else None,
        }
    diagnostics = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "actions_path": str(actions_path),
        "model_path": str(model_path),
        "split": args.split,
        "prediction_mode": "out_of_sample",
        "action_blind": bool(artifact.get("action_blind")),
        "input_actions": int(len(actions)),
        "scored_actions": len(scored),
        "matches_scored": len(grouped),
        "delta_w": {
            "mean": float(np.mean(deltas)),
            "median": float(np.median(deltas)),
            "min": float(np.min(deltas)),
            "max": float(np.max(deltas)),
        },
        "fixed_horizons": horizon_diagnostics,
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
        description="Score validated item actions with calibrated WPA"
    )
    parser.add_argument("--actions", default=str(DEFAULT_ACTIONS))
    parser.add_argument("--model", default=str(DEFAULT_MODEL))
    parser.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    parser.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--diagnostics", default=str(DEFAULT_DIAGNOSTICS))
    parser.add_argument(
        "--split",
        choices=("train", "calibration", "test", "all"),
        default="test",
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(score(parse_args()))
