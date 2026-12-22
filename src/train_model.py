"""Train and evaluate calibrated current-state win-probability models."""

from __future__ import annotations

import os
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_SNAPSHOTS = DATA_DIR / "snapshots.csv"
DEFAULT_MODEL_DIR = DATA_DIR / "model"
DEFAULT_SPLIT_PLAN = ROOT / "evaluation_split.json"


TIME_BUCKET_SECONDS = 600
# Fewer calibration matches than this in a 10-minute bucket: use the global calibrator.
MIN_BUCKET_CALIBRATION_MATCHES = 30
ACTION_IDENTITY_PREFIXES = ("item_", "backpack_", "neutral_")
# Saved in every model file; a file without it was trained with version 1.
MIRROR_VERSION = 2
TEAM_WORD = re.compile(r"(?<![^_])(radiant|dire|r|d)(?=\d*(?:_|$))")
OTHER_TEAM = {"r": "d", "d": "r", "radiant": "dire", "dire": "radiant"}


def remove_ability_features(
    frame: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str]]:
    columns = [
        column
        for column in frame.columns
        if column.startswith("ability_state_")
        or column.startswith("ability_quality_")
    ]
    return frame.drop(columns=columns), columns


def make_one_hot_encoder() -> OneHotEncoder:
    try:
        return OneHotEncoder(
            handle_unknown="ignore",
            sparse_output=True,
        )
    except TypeError:
        return OneHotEncoder(
            handle_unknown="ignore",
            sparse=True,
        )


def action_identity_columns(columns: list[str]) -> list[str]:
    return [
        column
        for column in columns
        if column.startswith(ACTION_IDENTITY_PREFIXES)
    ]


def split_matches(
    frame: pd.DataFrame,
    split_plan_path: Path = DEFAULT_SPLIT_PLAN,
    reset_split_plan: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, object]]:
    ordered = (
        frame[["match_id", "match_start_time"]]
        .drop_duplicates("match_id")
        .sort_values(["match_start_time", "match_id"])
    )
    ordered_keys = [
        (int(row.match_start_time), int(row.match_id))
        for row in ordered.itertuples(index=False)
    ]
    if len(ordered_keys) < 6:
        raise ValueError(
            f"Need at least 6 matches for train/calibration/test splits; "
            f"found {len(ordered_keys)}"
        )

    plan: dict[str, object]
    if split_plan_path.exists() and not reset_split_plan:
        plan = json.loads(split_plan_path.read_text(encoding="utf-8"))
        calibration_cutoff = tuple(plan["calibration_cutoff"])
        test_cutoff = tuple(plan["test_cutoff"])
    else:
        train_count = max(2, int(len(ordered_keys) * 0.70))
        calibration_count = max(1, int(len(ordered_keys) * 0.15))
        if train_count + calibration_count >= len(ordered_keys):
            train_count = len(ordered_keys) - 2
            calibration_count = 1
        calibration_cutoff = ordered_keys[train_count]
        test_cutoff = ordered_keys[train_count + calibration_count]
        plan = {
            "version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "calibration_cutoff": list(calibration_cutoff),
            "test_cutoff": list(test_cutoff),
            "initial_match_count": len(ordered_keys),
        }
        split_plan_path.parent.mkdir(parents=True, exist_ok=True)
        split_plan_path.write_text(
            json.dumps(plan, indent=2, ensure_ascii=True),
            encoding="utf-8",
        )

    train_ids = [
        match_id
        for start_time, match_id in ordered_keys
        if (start_time, match_id) < calibration_cutoff
    ]
    calibration_ids = [
        match_id
        for start_time, match_id in ordered_keys
        if calibration_cutoff <= (start_time, match_id) < test_cutoff
    ]
    test_ids = [
        match_id
        for start_time, match_id in ordered_keys
        if (start_time, match_id) >= test_cutoff
    ]
    if not train_ids or not calibration_ids or not test_ids:
        raise ValueError(
            "Persisted chronological split plan does not produce "
            "non-empty train, calibration, and test sets"
        )
    split_sets = {
        "train": set(train_ids),
        "calibration": set(calibration_ids),
        "test": set(test_ids),
    }
    if (
        split_sets["train"] & split_sets["calibration"]
        or split_sets["train"] & split_sets["test"]
        or split_sets["calibration"] & split_sets["test"]
    ):
        raise RuntimeError("Match leakage detected between dataset splits")

    train = frame[frame["match_id"].isin(train_ids)].copy()
    calibration = frame[frame["match_id"].isin(calibration_ids)].copy()
    test = frame[frame["match_id"].isin(test_ids)].copy()
    return train, calibration, test, {
        "train": train_ids,
        "calibration": calibration_ids,
        "test": test_ids,
        "plan": plan,
    }


def build_preprocessor(
    frame: pd.DataFrame,
    target: str,
    *,
    action_blind: bool = False,
) -> tuple[ColumnTransformer, list[str], list[str], list[str]]:
    excluded = {
        target,
        "match_id",
        "match_start_time",
        "patch",
        "match_duration",
    }
    if action_blind:
        excluded.update(action_identity_columns(list(frame.columns)))
    categorical = [
        column
        for column in frame.columns
        if (
            column.startswith("hero_")
            or column.startswith("item_")
            or column.startswith("backpack_")
            or column.startswith("neutral_")
        )
        and column not in excluded
    ]
    feature_columns = [
        column
        for column in frame.columns
        if column not in excluded
    ]
    numeric = [
        column for column in feature_columns if column not in categorical
    ]

    numeric_pipeline = Pipeline(
        [
            ("impute", SimpleImputer(strategy="median", add_indicator=True)),
            ("scale", StandardScaler(with_mean=False)),
        ]
    )
    categorical_pipeline = Pipeline(
        [
            ("impute", SimpleImputer(strategy="most_frequent")),
            ("encode", make_one_hot_encoder()),
        ]
    )
    preprocessor = ColumnTransformer(
        [
            ("numeric", numeric_pipeline, numeric),
            ("categorical", categorical_pipeline, categorical),
        ],
        remainder="drop",
        sparse_threshold=0.3,
    )
    return preprocessor, feature_columns, numeric, categorical


def sample_weights(frame: pd.DataFrame) -> np.ndarray:
    counts = frame.groupby("match_id")["match_id"].transform("count")
    weights = 1.0 / counts.to_numpy(dtype=float)
    return weights / weights.mean()


def is_signed_column(column: str) -> bool:
    """Radiant-minus-Dire columns: mirroring negates them instead of swapping."""
    return column.endswith("_diff") or column in {"radiant_gold_adv_api", "radiant_xp_adv_api"}


def mirror_column_name(column: str) -> str:
    """The other team's column: a whole r, d, r<n>, d<n>, radiant or dire word swapped."""
    if column == "radiant_win" or is_signed_column(column):
        return column
    return TEAM_WORD.sub(lambda match: OTHER_TEAM[match.group()], column)


def mirror_sources(columns: list[str], version: int = MIRROR_VERSION) -> dict[str, str]:
    """column -> the column its mirrored value is read from.

    Version 1 is the old rule, kept so models trained with it score as before:
    it replaced every "_r"/"_d" and silently left the `_recent_` columns unswapped."""
    names = set(columns)
    sources = {}
    for column in columns:
        source = mirror_column_name(column)
        if version < 2 and not column.endswith("_destroyed"):
            source = column.replace("_r", "__TEAM__").replace("_d", "_r").replace("__TEAM__", "_d")
        if source in names:
            sources[column] = source
        elif version >= 2:
            raise ValueError(f"team column {column!r} has no partner {source!r}")
    return sources


def mirrored_training_frame(frame: pd.DataFrame, version: int = MIRROR_VERSION) -> pd.DataFrame:
    mirrored = frame.copy()
    for column, source in mirror_sources(list(frame.columns), version).items():
        mirrored[column] = frame[source]
    for column in filter(is_signed_column, frame.columns):
        mirrored[column] = -frame[column]
    mirrored["radiant_win"] = 1 - frame["radiant_win"]
    return mirrored


def logit(probabilities: np.ndarray) -> np.ndarray:
    clipped = np.clip(probabilities, 1e-6, 1 - 1e-6)
    return np.log(clipped / (1 - clipped))


def fit_sigmoid_calibrator(
    probabilities: np.ndarray,
    labels: np.ndarray,
    weights: np.ndarray,
) -> LogisticRegression:
    calibrator = LogisticRegression(
        C=1e6,
        max_iter=1000,
        solver="lbfgs",
        random_state=42,
    )
    calibrator.fit(
        logit(probabilities).reshape(-1, 1),
        labels,
        sample_weight=weights,
    )
    return calibrator


def time_bucket(value: int | float) -> int:
    return int(value) // TIME_BUCKET_SECONDS


def fit_time_bucket_calibrators(
    frame: pd.DataFrame,
    probabilities: np.ndarray,
    labels: np.ndarray,
    weights: np.ndarray,
    global_calibrator: LogisticRegression,
) -> dict[int, LogisticRegression]:
    calibrators: dict[int, LogisticRegression] = {}
    buckets = frame["snapshot_time"].map(time_bucket).to_numpy()
    for bucket in sorted(np.unique(buckets)):
        selected = buckets == bucket
        if (
            selected.sum() < 20
            or frame.loc[selected, "match_id"].nunique() < MIN_BUCKET_CALIBRATION_MATCHES
            or len(np.unique(labels[selected])) < 2
        ):
            calibrators[int(bucket)] = global_calibrator
            continue
        calibrator = fit_sigmoid_calibrator(
            probabilities[selected],
            labels[selected],
            weights[selected],
        )
        # A slope <= 0 would turn high raw probabilities into low ones for the
        # whole bucket (seen with small calibration sets). Fall back instead.
        if float(calibrator.coef_[0][0]) <= 0:
            print(
                f"Time bucket {int(bucket)}: calibrator slope "
                f"{float(calibrator.coef_[0][0]):.3f} <= 0, using the global calibrator",
                flush=True,
            )
            calibrator = global_calibrator
        calibrators[int(bucket)] = calibrator
    return calibrators


def apply_time_bucket_calibrators(
    frame: pd.DataFrame,
    probabilities: np.ndarray,
    calibrators: dict[int, LogisticRegression],
    global_calibrator: LogisticRegression,
) -> np.ndarray:
    buckets = frame["snapshot_time"].map(time_bucket).to_numpy()
    calibrated = np.empty(len(frame), dtype=float)
    for bucket in np.unique(buckets):
        selected = buckets == bucket
        calibrator = calibrators.get(int(bucket), global_calibrator)
        calibrated[selected] = calibrator.predict_proba(
            logit(probabilities[selected]).reshape(-1, 1)
        )[:, 1]
    return calibrated


def expected_calibration_error(
    labels: np.ndarray,
    probabilities: np.ndarray,
    bins: int = 20,
    sample_weight: np.ndarray | None = None,
) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    weights = (
        np.ones(len(labels), dtype=float)
        if sample_weight is None
        else sample_weight.astype(float)
    )
    total = weights.sum()
    if total == 0:
        return float("nan")
    error = 0.0
    for index in range(bins):
        lower = edges[index]
        upper = edges[index + 1]
        if index == bins - 1:
            selected = (probabilities >= lower) & (probabilities <= upper)
        else:
            selected = (probabilities >= lower) & (probabilities < upper)
        if not np.any(selected):
            continue
        confidence = np.average(
            probabilities[selected], weights=weights[selected]
        )
        accuracy = np.average(labels[selected], weights=weights[selected])
        error += (
            weights[selected].sum() / total
            * abs(confidence - accuracy)
        )
    return float(error)


def score_predictions(
    labels: np.ndarray,
    probabilities: np.ndarray,
    sample_weight: np.ndarray | None = None,
) -> dict[str, float | None]:
    result: dict[str, float | None] = {
        "log_loss": float(
            log_loss(
                labels,
                probabilities,
                labels=[0, 1],
                sample_weight=sample_weight,
            )
        ),
        "brier_score": float(
            brier_score_loss(
                labels,
                probabilities,
                sample_weight=sample_weight,
            )
        ),
        "accuracy": float(
            accuracy_score(
                labels,
                probabilities >= 0.5,
                sample_weight=sample_weight,
            )
        ),
        "ece_20": expected_calibration_error(
            labels,
            probabilities,
            sample_weight=sample_weight,
        ),
    }
    result["roc_auc"] = (
        float(
            roc_auc_score(
                labels,
                probabilities,
                sample_weight=sample_weight,
            )
        )
        if len(np.unique(labels)) == 2
        else None
    )
    return result


def metric_breakdown_by_minute(
    frame: pd.DataFrame,
    labels: np.ndarray,
    probabilities: np.ndarray,
    *,
    match_balanced: bool = False,
) -> list[dict[str, int | float | None]]:
    if len(frame) != len(labels) or len(labels) != len(probabilities):
        raise ValueError(
            "Frame, labels, and probabilities must have the same length"
        )
    snapshot_times = pd.to_numeric(
        frame["snapshot_time"],
        errors="raise",
    ).to_numpy(dtype=float)
    if not np.all(np.isfinite(snapshot_times)):
        raise ValueError("snapshot_time contains non-finite values")
    minutes = np.floor(snapshot_times / 60).astype(int)

    breakdown: list[dict[str, int | float | None]] = []
    for minute in np.unique(minutes):
        selected = np.flatnonzero(minutes == minute)
        minute_frame = frame.iloc[selected]
        weights = (
            sample_weights(minute_frame)
            if match_balanced
            else None
        )
        record: dict[str, int | float | None] = {
            "minute": int(minute),
            "rows": int(len(selected)),
            "matches": int(minute_frame["match_id"].nunique()),
        }
        record.update(
            score_predictions(
                labels[selected],
                probabilities[selected],
                sample_weight=weights,
            )
        )
        breakdown.append(record)
    return breakdown


def bootstrap_match_ci(
    frame: pd.DataFrame,
    labels: np.ndarray,
    probabilities: np.ndarray,
    repetitions: int = 500,
) -> dict[str, list[float | None]]:
    match_values = frame["match_id"].to_numpy()
    matches = np.unique(match_values)
    rng = np.random.default_rng(42)
    scores: list[dict[str, float | None]] = []
    for _ in range(repetitions):
        sampled_matches = rng.choice(matches, size=len(matches), replace=True)
        indices: list[int] = []
        weights: list[float] = []
        for match_id in sampled_matches:
            match_indices = np.flatnonzero(match_values == match_id)
            indices.extend(match_indices.tolist())
            weights.extend([1.0 / len(match_indices)] * len(match_indices))
        selected = np.asarray(indices, dtype=int)
        score = score_predictions(
            labels[selected],
            probabilities[selected],
            np.asarray(weights, dtype=float),
        )
        scores.append(score)

    intervals: dict[str, list[float]] = {}
    for name in ("log_loss", "brier_score", "accuracy", "roc_auc", "ece_20"):
        values = [
            float(score[name])
            for score in scores
            if score[name] is not None
        ]
        intervals[name] = (
            [
                float(np.percentile(values, 2.5)),
                float(np.percentile(values, 97.5)),
            ]
            if values
            else [None, None]
        )
    return intervals


def train(args: argparse.Namespace) -> int:
    print("TRAIN_PROGRESS 5 Loading snapshots", flush=True)
    frame = pd.read_csv(args.snapshots)
    if frame.empty:
        raise ValueError("Snapshot table is empty")
    print("TRAIN_PROGRESS 15 Removing ability-state features", flush=True)
    frame, ability_removed = remove_ability_features(frame)
    frame["radiant_win"] = frame["radiant_win"].astype(int)

    print("TRAIN_PROGRESS 25 Creating match-level splits", flush=True)
    train_frame, calibration_frame, test_frame, split_ids = split_matches(
        frame,
        split_plan_path=Path(args.split_plan),
        reset_split_plan=args.reset_split_plan,
    )
    original_train_rows = len(train_frame)
    mirrored = mirrored_training_frame(train_frame)
    train_frame = pd.concat([train_frame, mirrored], ignore_index=True)
    print("TRAIN_PROGRESS 30 Adding mirrored training perspectives", flush=True)
    target = "radiant_win"
    preprocessor, feature_columns, numeric_columns, categorical_columns = (
        build_preprocessor(
            frame,
            target,
            action_blind=args.action_blind,
        )
    )
    action_features_removed = (
        action_identity_columns(list(frame.columns))
        if args.action_blind
        else []
    )

    print("TRAIN_PROGRESS 40 Preprocessing features", flush=True)
    x_train = preprocessor.fit_transform(train_frame[feature_columns])
    x_calibration = preprocessor.transform(calibration_frame[feature_columns])
    x_test = preprocessor.transform(test_frame[feature_columns])
    y_train = train_frame[target].to_numpy(dtype=int)
    y_calibration = calibration_frame[target].to_numpy(dtype=int)
    y_test = test_frame[target].to_numpy(dtype=int)
    if len(np.unique(y_train)) != 2:
        raise ValueError("Training split contains only one outcome class")
    if len(np.unique(y_calibration)) != 2:
        raise ValueError("Calibration split contains only one outcome class")
    train_weight = sample_weights(train_frame)
    calibration_weight = sample_weights(calibration_frame)
    test_weight = sample_weights(test_frame)

    lightgbm = LGBMClassifier(
        objective="binary",
        n_estimators=args.trees,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=30,
        subsample=0.9,
        colsample_bytree=0.9,
        reg_lambda=1.0,
        random_state=42,
        n_jobs=args.jobs,
        verbosity=-1,
    )
    lightgbm.fit(x_train, y_train, sample_weight=train_weight)
    print("TRAIN_PROGRESS 65 Fitting LightGBM and logistic baseline", flush=True)

    logistic = LogisticRegression(
        max_iter=1000,
        solver="liblinear",
        random_state=42,
    )
    logistic.fit(x_train, y_train, sample_weight=train_weight)

    raw_calibration = lightgbm.predict_proba(x_calibration)[:, 1]
    raw_test = lightgbm.predict_proba(x_test)[:, 1]
    global_calibrator = fit_sigmoid_calibrator(
        raw_calibration,
        y_calibration,
        calibration_weight,
    )
    time_bucket_calibrators = fit_time_bucket_calibrators(
        calibration_frame,
        raw_calibration,
        y_calibration,
        calibration_weight,
        global_calibrator,
    )
    print("TRAIN_PROGRESS 80 Calibrating probabilities", flush=True)
    calibrated_global_test = global_calibrator.predict_proba(
        logit(raw_test).reshape(-1, 1)
    )[:, 1]
    calibrated_time_bucket_test = apply_time_bucket_calibrators(
        test_frame,
        raw_test,
        time_bucket_calibrators,
        global_calibrator,
    )
    if args.action_blind:
        mirrored_test = mirrored_training_frame(test_frame)
        x_mirrored_test = preprocessor.transform(
            mirrored_test[feature_columns]
        )
        raw_mirrored_test = lightgbm.predict_proba(
            x_mirrored_test
        )[:, 1]
        mirrored_global_test = global_calibrator.predict_proba(
            logit(raw_mirrored_test).reshape(-1, 1)
        )[:, 1]
        mirrored_time_bucket_test = apply_time_bucket_calibrators(
            mirrored_test,
            raw_mirrored_test,
            time_bucket_calibrators,
            global_calibrator,
        )
        calibrated_global_test = (
            calibrated_global_test + (1.0 - mirrored_global_test)
        ) / 2.0
        calibrated_time_bucket_test = (
            calibrated_time_bucket_test
            + (1.0 - mirrored_time_bucket_test)
        ) / 2.0
    logistic_test = logistic.predict_proba(x_test)[:, 1]
    model_predictions = {
        "logistic_baseline": logistic_test,
        "lightgbm_raw": raw_test,
        "lightgbm_calibrated_global": calibrated_global_test,
        "lightgbm_calibrated_time_bucket": calibrated_time_bucket_test,
    }
    row_metrics = {
        name: score_predictions(y_test, predictions)
        for name, predictions in model_predictions.items()
    }
    match_balanced_metrics = {
        name: score_predictions(
            y_test,
            predictions,
            sample_weight=test_weight,
        )
        for name, predictions in model_predictions.items()
    }
    bootstrap_intervals = {
        name: bootstrap_match_ci(test_frame, y_test, predictions)
        for name, predictions in model_predictions.items()
    }
    minute_metrics = {
        name: metric_breakdown_by_minute(
            test_frame,
            y_test,
            predictions,
        )
        for name, predictions in model_predictions.items()
    }
    match_balanced_minute_metrics = {
        name: metric_breakdown_by_minute(
            test_frame,
            y_test,
            predictions,
            match_balanced=True,
        )
        for name, predictions in model_predictions.items()
    }
    split_match_ids = {
        key: [int(match_id) for match_id in split_ids[key]]
        for key in ("train", "calibration", "test")
    }

    metrics = {
        "split_plan": split_ids["plan"],
        "split_matches": split_match_ids,
        "split_rows": {
            "train_original": int(original_train_rows),
            "train_after_mirroring": int(len(train_frame)),
            "calibration": int(len(calibration_frame)),
            "test": int(len(test_frame)),
        },
        "split_outcome_classes": {
            "train": sorted(int(value) for value in np.unique(y_train)),
            "calibration": sorted(
                int(value) for value in np.unique(y_calibration)
            ),
            "test": sorted(int(value) for value in np.unique(y_test)),
        },
        "features": {
            "numeric": numeric_columns,
            "categorical": categorical_columns,
            "ability_removed": ability_removed,
            "action_blind": args.action_blind,
            "action_features_removed": action_features_removed,
            "symmetry_enforced": args.action_blind,
        },
        "metrics": row_metrics,
        "match_balanced_metrics": match_balanced_metrics,
        "match_bootstrap_95_ci": bootstrap_intervals,
        "evaluation_minute_seconds": 60,
        "metrics_by_minute": minute_metrics,
        "match_balanced_metrics_by_minute": match_balanced_minute_metrics,
    }

    model_dir = Path(args.model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    model_name = args.model_name or (
        "wpa_win_probability" if args.action_blind else "win_probability"
    )
    joblib.dump(
        {
            "preprocessor": preprocessor,
            "model": lightgbm,
            "calibrator": global_calibrator,
            "time_bucket_calibrators": time_bucket_calibrators,
            "time_bucket_seconds": TIME_BUCKET_SECONDS,
            "feature_columns": feature_columns,
            "numeric_columns": numeric_columns,
            "categorical_columns": categorical_columns,
            "ability_removed": ability_removed,
            "action_blind": args.action_blind,
            "action_features_removed": action_features_removed,
            "symmetry_enforced": args.action_blind,
            "mirror_version": MIRROR_VERSION,
        },
        model_dir / f"{model_name}.joblib",
    )
    metrics_path = (
        model_dir / "wpa_metrics.json"
        if args.action_blind and args.model_name is None
        else model_dir / f"{model_name}_metrics.json"
    )
    if not args.action_blind and args.model_name is None:
        metrics_path = model_dir / "metrics.json"
    metrics_path.write_text(
        json.dumps(metrics, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    print(
        f"TRAIN_PROGRESS 100 Metrics and model written to "
        f"{model_dir / f'{model_name}.joblib'}",
        flush=True,
    )
    print(json.dumps(metrics["metrics"], indent=2))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train calibrated LightGBM win-probability model"
    )
    parser.add_argument("--snapshots", default=str(DEFAULT_SNAPSHOTS))
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    parser.add_argument("--split-plan", default=str(DEFAULT_SPLIT_PLAN))
    parser.add_argument("--reset-split-plan", action="store_true")
    parser.add_argument("--trees", type=int, default=300)
    parser.add_argument("--jobs", type=int, default=-1)
    parser.add_argument(
        "--action-blind",
        action="store_true",
        help="Exclude item, backpack, and neutral identity features for WPA",
    )
    parser.add_argument(
        "--model-name",
        help="Artifact filename stem; defaults to win_probability or wpa_win_probability",
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(train(parse_args()))
