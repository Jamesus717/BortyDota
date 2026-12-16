"""Draft encoding: which heroes each team has, not which slot they sit in.

The original prototype's preprocessor one-hot encodes hero_r0..hero_d4 per slot, so Axe in
slot 0 and Axe in slot 3 are different features. With ~125 heroes x 10 slots
the model sees each (hero, slot) pair only a few dozen times in 5k matches and
barely learns the draft (53% accurate at minute 0).

The "bag" encoding replaces the ten slot columns with one column per hero:

    herobag_<id>_diff = +1 if Radiant has the hero, -1 if Dire has it, else 0

Each hero gets the whole dataset's worth of games. The name ends in `_diff`, so
train_model.mirrored_training_frame() sees it as a signed column, and swapping
Radiant/Dire (training mirror, scoring symmetry) negates it for free, because
the bag is rebuilt from the swapped hero_* columns.

It plugs in as the first step of the preprocessor, so score_wpa.py and
everything that calls artifact["preprocessor"].transform() works unchanged.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer, make_column_selector
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from train_model import build_preprocessor

RADIANT_SLOTS = [f"hero_r{i}" for i in range(5)]
DIRE_SLOTS = [f"hero_d{i}" for i in range(5)]
HERO_SLOTS = RADIANT_SLOTS + DIRE_SLOTS


def bag_column(hero_id: int) -> str:
    return f"herobag_{hero_id}_diff"


class HeroBag(BaseEstimator, TransformerMixin):
    """Swap the ten hero slot columns for one signed column per hero."""

    def fit(self, frame: pd.DataFrame, y=None) -> "HeroBag":
        values = pd.unique(frame[HERO_SLOTS].to_numpy().ravel())
        self.hero_ids_ = sorted(int(v) for v in values if pd.notna(v))
        return self

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        index = {hero: i for i, hero in enumerate(self.hero_ids_)}
        bag = np.zeros((len(frame), len(index)), dtype=np.float32)
        rows = np.arange(len(frame))
        for columns, sign in ((RADIANT_SLOTS, 1.0), (DIRE_SLOTS, -1.0)):
            for column in columns:
                cols = frame[column].map(index).to_numpy()
                known = ~pd.isna(cols)  # heroes unseen in training are dropped
                bag[rows[known], cols[known].astype(int)] += sign
        out = frame.drop(columns=HERO_SLOTS).reset_index(drop=True)
        return pd.concat([out, pd.DataFrame(
            bag, columns=[bag_column(h) for h in self.hero_ids_])], axis=1)


def build_bag_preprocessor(frame: pd.DataFrame, target: str, *, action_blind: bool = True):
    """Same feature set and numeric handling as train_model.build_preprocessor,
    with the draft as a hero bag. Returns (preprocessor, feature_columns,
    numeric, categorical) like the original."""
    _, feature_columns, numeric, categorical = build_preprocessor(
        frame, target, action_blind=action_blind)
    leftover = [c for c in categorical if c not in HERO_SLOTS]
    if leftover:
        raise ValueError(f"hero bag expects heroes as the only categorical features, got {leftover[:5]}")
    numeric_pipeline = Pipeline([
        ("impute", SimpleImputer(strategy="median", add_indicator=True)),
        ("scale", StandardScaler(with_mean=False)),
    ])
    preprocessor = Pipeline([
        ("herobag", HeroBag()),
        ("columns", ColumnTransformer(
            [("numeric", numeric_pipeline, make_column_selector(pattern=r"^(?!herobag_)")),
             ("herobag", "passthrough", make_column_selector(pattern=r"^herobag_"))],
            remainder="drop")),
    ])
    return preprocessor, feature_columns, numeric, ["herobag"]
