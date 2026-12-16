"""Audit split isolation, feature safety, and label-shuffle behavior."""

from __future__ import annotations

import os
import argparse
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.metrics import roc_auc_score

try:
    from .train_model import (
        DEFAULT_SPLIT_PLAN,
        mirrored_training_frame,
        remove_ability_features,
        sample_weights,
        split_matches,
    )
except ImportError:
    from train_model import (
        DEFAULT_SPLIT_PLAN,
        mirrored_training_frame,
        remove_ability_features,
        sample_weights,
        split_matches,
    )


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_SNAPSHOTS = DATA_DIR / "snapshots.csv"
DEFAULT_MODEL = DATA_DIR / "model" / "win_probability.joblib"
DEFAULT_OUTPUT = DATA_DIR / "model" / "audit.json"


def audit_invariants(
    frame: pd.DataFrame,
    split_ids: dict[str, object],
    feature_columns: list[str],
    split_plan: dict[str, Any],
) -> dict[str, Any]:
    train_ids = set(split_ids["train"])
    calibration_ids = set(split_ids["calibration"])
    test_ids = set(split_ids["test"])
    forbidden_patterns = (
        "radiant_win",
        "match_duration",
        "duration",
        "throw",
        "comeback",
        "stomp",
        "final",
        "outcome",
        "loss",
        "win",
        "kill",
        "death",
        "last_hit",
        "deny",
        "damage",
        "healing",
    )
    forbidden_features = [
        column
        for column in feature_columns
        if any(pattern in column.lower() for pattern in forbidden_patterns)
    ]

    duplicate_snapshot_rows = int(
        frame.duplicated(["match_id", "snapshot_time"]).sum()
    )
    inconsistent_labels = int(
        frame.groupby("match_id")["radiant_win"].nunique().gt(1).sum()
    )
    inventory_age_columns = [
        column for column in frame if column.startswith("inventory_age_")
    ]
    structure_columns = [
        column
        for column in frame
        if column.endswith("_towers_destroyed")
        or column.endswith("_barracks_destroyed")
        or column.endswith("_ancient_destroyed")
    ]
    monotonic_violations = 0
    for _, group in frame.sort_values("snapshot_time").groupby("match_id"):
        for column in structure_columns:
            if (group[column].diff().dropna() < 0).any():
                monotonic_violations += 1
                break

    min_test_key = min(
        (int(row.match_start_time), int(row.match_id))
        for row in frame[frame.match_id.isin(test_ids)]
        .drop_duplicates("match_id")
        .itertuples(index=False)
    )
    test_cutoff = tuple(split_plan["test_cutoff"])
    return {
        "split_overlap": bool(
            train_ids & calibration_ids
            or train_ids & test_ids
            or calibration_ids & test_ids
        ),
        "split_match_counts": {
            "train": len(train_ids),
            "calibration": len(calibration_ids),
            "test": len(test_ids),
        },
        "test_cutoff": list(test_cutoff),
        "minimum_test_match_key": list(min_test_key),
        "future_test_cutoff_respected": min_test_key >= test_cutoff,
        "duplicate_snapshot_rows": duplicate_snapshot_rows,
        "inconsistent_match_labels": inconsistent_labels,
        "forbidden_features": forbidden_features,
        "ability_features_used": [
            column
            for column in feature_columns
            if column.startswith("ability_")
        ],
        "negative_inventory_ages": int(
            (frame[inventory_age_columns] < 0).sum().sum()
        )
        if inventory_age_columns
        else 0,
        "structural_monotonicity_violations": monotonic_violations,
    }


def label_shuffle_audit(
    frame: pd.DataFrame,
    artifact: dict[str, Any],
    split_ids: dict[str, object],
    repeats: int,
) -> dict[str, Any]:
    train_frame = frame[frame.match_id.isin(split_ids["train"])].copy()
    test_frame = frame[frame.match_id.isin(split_ids["test"])].copy()
    feature_columns = artifact["feature_columns"]
    preprocessor = artifact["preprocessor"]
    x_test = preprocessor.transform(test_frame[feature_columns])
    original_labels = (
        train_frame.groupby("match_id")["radiant_win"].first()
    )
    test_labels = test_frame["radiant_win"].to_numpy(dtype=int)
    test_match_labels = test_frame.match_id.to_numpy()
    model_params = artifact["model"].get_params()
    model_params["verbosity"] = -1
    results: list[float] = []
    rng = np.random.default_rng(42)

    for _ in range(repeats):
        shuffled = rng.permutation(original_labels.to_numpy())
        label_map = dict(zip(original_labels.index, shuffled))
        shuffled_train = train_frame.copy()
        shuffled_train["radiant_win"] = shuffled_train["match_id"].map(
            label_map
        )
        shuffled_train = pd.concat(
            [shuffled_train, mirrored_training_frame(shuffled_train)],
            ignore_index=True,
        )
        x_train = preprocessor.transform(shuffled_train[feature_columns])
        model = LGBMClassifier(**model_params)
        model.fit(
            x_train,
            shuffled_train["radiant_win"].to_numpy(dtype=int),
            sample_weight=sample_weights(shuffled_train),
        )
        predictions = model.predict_proba(x_test)[:, 1]
        results.append(float(roc_auc_score(test_labels, predictions)))

    return {
        "repeats": repeats,
        "roc_auc": results,
        "mean_roc_auc": float(np.mean(results)),
        "expected_range": "near 0.5",
        "test_matches": int(len(np.unique(test_match_labels))),
    }


def audit(args: argparse.Namespace) -> int:
    frame = pd.read_csv(args.snapshots)
    frame, _ = remove_ability_features(frame)
    frame["radiant_win"] = frame["radiant_win"].astype(int)
    _, _, _, split_ids = split_matches(
        frame,
        split_plan_path=Path(args.split_plan),
    )
    artifact = joblib.load(args.model)
    plan = split_ids["plan"]
    report = {
        "invariants": audit_invariants(
            frame,
            split_ids,
            artifact["feature_columns"],
            plan,
        ),
        "label_shuffle": label_shuffle_audit(
            frame,
            artifact,
            split_ids,
            args.shuffle_repeats,
        ),
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit model evaluation and split isolation"
    )
    parser.add_argument("--snapshots", default=str(DEFAULT_SNAPSHOTS))
    parser.add_argument("--model", default=str(DEFAULT_MODEL))
    parser.add_argument("--split-plan", default=str(DEFAULT_SPLIT_PLAN))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--shuffle-repeats", type=int, default=3)
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(audit(parse_args()))
