"""Verdicts are judged on the numbers shown. verdict_edges.json is shared with verdict_rounding.test.mjs."""

import json
from pathlib import Path

import build_site as bs

EDGES = json.loads((Path(__file__).parent / "verdict_edges.json").read_text(encoding="utf-8"))


def test_counter_edge_values():
    for c in EDGES["counter"]:
        vs = {str(i): [300, *r] for i, r in enumerate(c["rows"])}
        r = bs.counter_scores(list(vs), {"hero": {"a": {"all": [5000, c["base"]], "vs": vs}}}, 100)[0]
        assert [r[k] for k in ("edge", "lo", "hi", "v")] == [c[k] for k in ("edge", "lo", "hi", "v")], c["name"]


def test_item_pair_edge_values():
    def fact(key, lo, hi):
        row = {"key": key, "n": 5000, "dw": lo, "lo": lo, "hi": hi, "wr": 52.0, "w0": 50.0}
        return {"key": key, "name": key, "row": row, "v": bs.verdict(row), "best": None}

    for c in EDGES["ranges"]:
        a, b = fact("a", *c["a"]), fact("b", *c["b"])
        for x, y in ((a, b), (b, a)):
            assert ("real difference" in bs.icompare_verdict(x, y)) == c["above"], c["name"]
        # The picker (site.js) compares the ends it is given: they must be the printed ones.
        items = bs.icompare_data({"a": a, "b": b}, lambda key: "")["items"]
        assert (items["a"][2][1] > items["b"][2][2]) == c["above"], c["name"]
