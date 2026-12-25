"""Low-memory training path: read the on-disk matrix written by
rust/snapshots `snap2mat` and train LightGBM from a streamed, binned Dataset.

The table never exists in memory. Rows are read from X.f32.zst in batches (one
decompressed block is held, so resident memory stays flat), mirrored on the fly,
pushed through the sklearn preprocessor, and handed to LightGBM, which keeps
only its uint8-binned copy. Bin edges come from LightGBM's own row sample.
Models and preprocessors are the same objects as the dense path produces, so
score_wpa.py and the rest of the pipeline load them unchanged.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier

from train_model import is_signed_column, mirror_sources

BATCH_ROWS = 20_000
PREPROCESSOR_SAMPLE_ROWS = 250_000


class MatrixStore:
    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        info = json.loads((self.dir / "matrix.json").read_text(encoding="utf-8"))
        self.n_rows: int = info["n_rows"]
        self.feature_columns: list[str] = info["feature_columns"]
        self.meta_columns: list[str] = info["meta_columns"]
        meta = np.fromfile(self.dir / "meta.i64", dtype="<i8").reshape(self.n_rows, -1)
        self.meta = pd.DataFrame(meta, columns=self.meta_columns)
        self.block_rows: int = info["block_rows"]
        self._offsets = np.fromfile(self.dir / "X.idx", dtype="<u8")
        self._x = open(self.dir / "X.f32.zst", "rb")
        self._cached = (-1, None)
        # Mirror recipe, same rules as train_model.mirrored_training_frame.
        names = self.feature_columns
        self._source = np.arange(len(names))
        self._sign = np.ones(len(names), dtype=np.float32)
        position = {c: i for i, c in enumerate(names)}
        for column, source in mirror_sources(names).items():
            self._source[position[column]] = position[source]
        for column in filter(is_signed_column, names):
            self._sign[position[column]] = -1.0

    def _block(self, number: int) -> np.ndarray:
        """One decompressed block of rows. The last one is kept: callers read in row order."""
        if self._cached[0] != number:
            begin, end = int(self._offsets[number]), int(self._offsets[number + 1])
            self._x.seek(begin)
            data = subprocess.run(["zstd", "-dcq"], input=self._x.read(end - begin),
                                  stdout=subprocess.PIPE, check=True).stdout
            rows = min(self.block_rows, self.n_rows - number * self.block_rows)
            block = np.frombuffer(data, dtype="<f4").reshape(rows, len(self.feature_columns))
            self._cached = (number, block)
        return self._cached[1]

    def raw(self, rows: np.ndarray) -> np.ndarray:
        """float32 rows (sorted or not) as written by snap2mat."""
        out = np.empty((len(rows), len(self.feature_columns)), dtype=np.float32)
        numbers, within = np.divmod(rows, self.block_rows)
        for number in np.unique(numbers):
            here = numbers == number
            out[here] = self._block(int(number))[within[here]]
        return out

    def features(self, rows: np.ndarray, mirrored: bool = False) -> pd.DataFrame:
        values = self.raw(rows)
        if mirrored:
            values = values[:, self._source] * self._sign
        return pd.DataFrame(values, columns=self.feature_columns)

    def frame(self, rows: np.ndarray) -> pd.DataFrame:
        """Like the rows of load_snapshots(): features as float32 plus the id columns."""
        out = self.features(rows)
        for column in self.meta_columns:
            out[column] = self.meta[column].to_numpy()[rows]
        return out


class _FitRows(lgb.Sequence):
    """Rows 0..n-1 = the fit rows, n..2n-1 = their mirror images, preprocessed."""

    def __init__(self, store: MatrixStore, rows: np.ndarray, preprocessor, feature_columns):
        self.store, self.rows, self.pre, self.cols = store, rows, preprocessor, feature_columns
        self.batch_size = BATCH_ROWS
        self._primed = (np.empty(0, dtype=np.int64), None)

    def prime(self, indices: np.ndarray) -> None:
        """LightGBM samples its bin-edge rows one at a time (~200k single-row
        calls); precompute exactly those rows in big batches instead."""
        indices = np.sort(np.asarray(indices, dtype=np.int64))
        parts = [np.asarray(self.pre.transform(self.frame(indices[i:i + BATCH_ROWS])), dtype=np.float32)
                 for i in range(0, len(indices), BATCH_ROWS)]
        self._primed = (indices, np.concatenate(parts))

    def __len__(self) -> int:
        return 2 * len(self.rows)

    def frame(self, positions: np.ndarray) -> pd.DataFrame:
        n = len(self.rows)
        parts = []
        for mirrored, mask in ((False, positions < n), (True, positions >= n)):
            if mask.any():
                parts.append((mask, self.store.features(self.rows[positions[mask] % n], mirrored)))
        out = parts[0][1] if len(parts) == 1 else None
        if out is None:
            out = pd.concat([p[1] for p in parts], ignore_index=True)
            order = np.argsort(np.concatenate([np.flatnonzero(m) for m, _ in parts]), kind="stable")
            out = out.iloc[order].reset_index(drop=True)
        return out[self.cols]

    def __getitem__(self, idx):
        if isinstance(idx, slice):
            positions = np.arange(*idx.indices(len(self)))
        elif isinstance(idx, (int, np.integer)):
            known, rows = self._primed
            at = int(np.searchsorted(known, idx))
            if at < len(known) and known[at] == idx:
                return rows[at].astype(np.float64)  # the sampler wants doubles
            return np.asarray(self.pre.transform(self.frame(np.array([idx]))), dtype=np.float32)[0]
        else:
            positions = np.asarray(idx, dtype=np.int64)
        return np.asarray(self.pre.transform(self.frame(positions)), dtype=np.float32)


def fit_binned(store: MatrixStore, rows: np.ndarray, preprocessor, feature_columns: list[str],
               weights: np.ndarray, trees: int, jobs: int) -> LGBMClassifier:
    """Fit the preprocessor on a sample of fit+mirror rows, then train the same
    LGBMClassifier settings as train_fold from a streamed Dataset."""
    seq = _FitRows(store, rows, preprocessor, feature_columns)
    total = len(seq)
    if total <= PREPROCESSOR_SAMPLE_ROWS:
        sample = np.arange(total)
    else:
        sample = np.sort(np.random.default_rng(42).choice(total, PREPROCESSOR_SAMPLE_ROWS, replace=False))
    preprocessor.fit(seq.frame(sample))
    labels = np.concatenate([store.meta["radiant_win"].to_numpy()[rows],
                             1 - store.meta["radiant_win"].to_numpy()[rows]]).astype(int)

    model = LGBMClassifier(objective="binary", n_estimators=trees, learning_rate=0.05,
                           num_leaves=31, min_child_samples=30, subsample=0.9,
                           colsample_bytree=0.9, reg_lambda=1.0, random_state=42,
                           n_jobs=jobs, verbosity=-1)
    width = len(preprocessor.transform(seq.frame(np.array([0]))).ravel())
    model.set_params(n_estimators=1)
    model.fit(np.random.default_rng(0).random((4, width)), [0, 1, 0, 1])  # sets the sklearn-side state
    params = model._process_params(stage="fit")
    dataset = lgb.Dataset(seq, label=labels, weight=np.tile(weights, 2), params=params)
    seq.prime(dataset._create_sample_indices(total_nrow=total))
    booster = lgb.train(params, dataset, num_boost_round=trees)
    model.set_params(n_estimators=trees)
    model._Booster = booster
    model._best_iteration = 0
    return model


def predict_raw(store: MatrixStore, rows: np.ndarray, preprocessor, feature_columns, model) -> np.ndarray:
    out = np.empty(len(rows))
    for start in range(0, len(rows), BATCH_ROWS):
        part = rows[start:start + BATCH_ROWS]
        x = np.asarray(preprocessor.transform(store.features(part)[feature_columns]), dtype=np.float32)
        out[start:start + len(part)] = model.predict_proba(x)[:, 1]
    return out
