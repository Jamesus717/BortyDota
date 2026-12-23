"""/proof/ is built from the tracked site.json + proof.json, and every section shows up with real numbers."""

import json
import re

import pytest

import build_site as bs
import proof_page


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def test_proof_json_is_tracked_and_sane():
    if bs.S.get("fixture"):
        pytest.skip("needs real numbers: checks the model's published scores")
    p = json.loads(bs.PROOF_JSON.read_text(encoding="utf-8"))
    m = p["model"]
    assert 50 < m["accuracy"] < 100 and 0.5 < m["auc"] < 1
    # The recomputed numbers must match the model's own cross-fit metrics.
    assert abs(m["check"]["accuracy"] - m["accuracy"]) < 0.5
    assert abs(m["check"]["auc"] - m["auc"]) < 0.01
    assert m["accuracy"] > m["baselines"]["nw_lead"] > m["baselines"]["coin"]
    assert sum(c["n"] for c in m["calibration"]) == m["rows"]


def test_build_proof_page(out):
    bs.build_proof()
    html = (out / "proof" / "index.html").read_text(encoding="utf-8")
    for anchor in ("model", "sanity", "winrate", "limits"):
        assert f'id="{anchor}"' in html
    assert "Meteor Hammer" in html and "Not cause and effect" in html
    assert not re.search(r"\bnan\b", html, re.I)
    assert html.count("<svg class=\"proof-chart\"") == 2
    assert 'href="/proof/"' in html  # in the nav


def test_sanity_rows_skip_missing_data():
    d = proof_page.Data({"items": {}, "heroes": [], "build": {}}, {})
    assert proof_page.sanity_rows(d) == []
    assert proof_page.body({"items": {}, "heroes": [], "build": {}, "totals": {"matches": 0}}, {}, "X") == ""
