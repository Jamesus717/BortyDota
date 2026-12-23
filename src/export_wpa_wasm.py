"""Export the trained WPA model for the browser (Rust -> WASM calculator).

Writes, from one wpa_win_probability.joblib:
  wpa-model.txt   LightGBM text model (what rust/wpa-wasm parses)
  wpa-spec.json   how the page builds a feature row: scale/default of the inputs, calibration

Usage: python src/export_wpa_wasm.py <model.joblib> <out_dir>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np

# Calculator inputs -> model columns. snapshot_time is seconds; the *_diff columns are Radiant minus Dire.
INPUT_COLUMNS = [
    "snapshot_time", "networth_total_diff", "networth_mean_diff", "radiant_gold_adv_api",
    "xp_total_diff", "xp_mean_diff", "radiant_xp_adv_api", "level_total_diff", "level_mean_diff",
    "radiant_towers_destroyed", "dire_towers_destroyed",
]


def export(joblib_path: Path, out_dir: Path) -> None:
    bundle = joblib.load(joblib_path)
    pre, booster = bundle["preprocessor"], bundle["model"].booster_
    out_dir.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(out_dir / "wpa-model.txt"), num_iteration=-1)

    names = list(pre.get_feature_names_out())
    num = pre.named_transformers_["numeric"]
    scale = dict(zip(bundle["numeric_columns"], num.named_steps["scale"].scale_))
    median = dict(zip(bundle["numeric_columns"], num.named_steps["impute"].statistics_))
    default = np.zeros(len(names))
    for col in bundle["numeric_columns"]:  # the median row in model space; heroes/items stay 0 (unknown)
        default[names.index(f"numeric__{col}")] = median[col] / scale[col]
    cal = {
        "global": [float(bundle["calibrator"].coef_[0][0]), float(bundle["calibrator"].intercept_[0])],
        "buckets": {str(k): [float(c.coef_[0][0]), float(c.intercept_[0])]
                    for k, c in bundle["time_bucket_calibrators"].items()},
    }
    spec = {
        "n_features": len(names),
        "default": [[i, float(v)] for i, v in enumerate(default) if v != 0.0],
        "inputs": {c: [names.index(f"numeric__{c}"), float(scale[c])] for c in INPUT_COLUMNS},
        "bucket_seconds": int(bundle["time_bucket_seconds"]),
        "calibration": cal,
    }
    (out_dir / "wpa-spec.json").write_text(json.dumps(spec, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {out_dir / 'wpa-model.txt'} and wpa-spec.json ({len(names)} features)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    export(Path(sys.argv[1]), Path(sys.argv[2]))
