# WPA calculator in the browser (Rust to WASM)

Labs page `/lab/wpa-calculator/` runs the trained LightGBM win-probability model in the browser. No Python and no server call at serve time.

## Pieces
- `src/export_wpa_wasm.py`: from `wpa_win_probability.joblib` writes `site/static/wpa-model.txt` (LightGBM text model) and `wpa-spec.json` (per-feature scale, median row, time-bucket calibration).
- `rust/wpa-wasm`: no-dependency evaluator. Walks the trees like LightGBM (numerical splits, categorical bitsets, missing type None/Zero/NaN, default_left, the 1e-35 zero rule), sums leaves, applies the binary sigmoid. Plain `extern "C"` exports, no wasm-bindgen.
- `site/static/wpa-calc.js` builds the 1667-value row from the page inputs (value / scale, other features at the training median, heroes at 0), calls the WASM, then applies the calibration from the spec.
- `site/wpa_page.py` is the page; `build_site.py` copies the assets and skips the page if they are missing.
- Not in the nav and `noindex`: it is a Labs page.

## Rebuild
```
python src/export_wpa_wasm.py <model dir>/wpa_win_probability.joblib site/static
cd rust/wpa-wasm
cargo build --release -j 2 --lib --target wasm32-unknown-unknown   # rustup target add wasm32-unknown-unknown
cp target/wasm32-unknown-unknown/release/wpa_wasm.wasm ../../site/static/wpa.wasm
```
Re-export the model and rebuild together; the page checks the spec's feature count against the model.

## Parity
`python src/check_wpa_wasm_parity.py site/static/wpa-model.txt` builds the native Rust binary and compares it with `booster.predict` on 1,000 synthetic rows (made from the model's own thresholds: exact, one ulp either side, uniform, 0, 2% NaN). No match data is used.
Result on the 3k-game slice model (50 trees): max abs diff 0.0 (limit 1e-6). `tests/test_wpa_wasm_parity.py` runs it and skips when the model or cargo is missing.
The categorical-split branch follows LightGBM's rules but this model has none (heroes are one-hot), so it is not exercised.
rust-anything was not used: it is built for porting an app's functions with PyO3/wasm-bindgen bridges, which is heavier than this one evaluator; the parity script is the recorded-behaviour check.

## Sizes
`wpa.wasm` 71 KB (36 KB gzip), `wpa-model.txt` 224 KB (82 KB gzip), `wpa-spec.json` 3.6 KB.

## Limits
The calculator sets time, net worth, XP, level and tower inputs. Every other feature stays at the training median and heroes are unknown, so it shows how leads move the model, not a real game's chance. The shipped model is the small 3k-game slice model: swap in the full retrain (`docs/retrain-111k.md`) before promoting beyond Labs. The model file is derived from match data, so confirm publishing it is fine.
