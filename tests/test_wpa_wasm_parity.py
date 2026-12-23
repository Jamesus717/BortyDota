"""Rust (native) vs LightGBM on 1,000 synthetic rows. Skipped without the model, lightgbm or cargo."""

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
MODEL = ROOT / "site" / "static" / "wpa-model.txt"


@pytest.mark.skipif(not MODEL.exists(), reason="no exported model (src/export_wpa_wasm.py)")
@pytest.mark.skipif(shutil.which("cargo") is None, reason="no cargo")
def test_rust_matches_lightgbm():
    pytest.importorskip("lightgbm")
    import check_wpa_wasm_parity as parity

    assert parity.main(MODEL, 1000, 7) <= parity.TOLERANCE


def test_lab_page_has_the_ids_the_script_uses():
    sys.path.insert(0, str(ROOT / "site"))
    import wpa_page

    html = wpa_page.body("X")
    js = (ROOT / "site" / "static" / "wpa-calc.js").read_text(encoding="utf-8")
    for k in ("minute", "nw", "xp", "lv", "tr", "td"):
        assert f'id="wpa-{k}"' in html and f'id="wpa-{k}-r"' in html
    for k in ("wpa-out", "wpa-bar", "wpa-note", "wpa-side"):
        assert f'id="{k}"' in html and k in js
    assert "Labs" in html
