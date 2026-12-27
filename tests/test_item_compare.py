"""Item compare: ranges decide the verdict, thin items get none, best hero obeys the min-games rule,
pairs are unique, pages work without JS and the shipped JSON holds aggregates only."""

import itertools
import json

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def heroes():
    return [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]


def fact(key, n, dw, lo, hi, best=None):
    row = {"key": key, "n": n, "dw": dw, "lo": lo, "hi": hi, "wr": 52.0, "w0": 50.0}
    return {"key": key, "name": key.title(), "row": row, "v": bs.verdict(row), "best": best}


def test_verdict_only_when_ranges_separate():
    a, b, c = fact("a", 5000, 3.0, 2.0, 4.0), fact("b", 5000, 0.0, -1.0, 1.0), fact("c", 5000, 3.5, 1.0, 6.0)
    assert "real difference" in bs.icompare_verdict(a, b)
    assert "real difference" in bs.icompare_verdict(b, a)
    assert "overlap" in bs.icompare_verdict(a, c)


def test_thin_item_gets_no_verdict_or_range():
    thin, ok = fact("t", 20, 9.0, None, None), fact("o", 5000, 1.0, 0.5, 1.5)
    assert thin["v"] == "thin"
    assert "no verdict" in bs.icompare_verdict(thin, ok)
    assert "Not enough games" in bs.icompare_cell(thin)


def test_pairs_are_unique_capped_and_skip_thin():
    facts = {k: fact(k, 1000 + i, 1.0, 0.5, 1.5) for i, k in enumerate("abcdefgh")}
    facts["z"] = fact("z", 5, 1.0, None, None)
    pairs = bs.icompare_pairs(facts, top=5)
    assert len(pairs) == 10 == len(list(itertools.combinations(range(5), 2)))
    assert len({(a["key"], b["key"]) for a, b in pairs}) == 10
    assert all("z" not in (a["key"], b["key"]) for a, b in pairs)


def test_best_hero_never_a_thin_hero():
    facts = bs.icompare_facts(heroes())
    assert facts
    for f in facts.values():
        if f["best"]:
            assert f["best"]["slug"] and isinstance(f["best"]["dw"], float)


def test_best_hero_skips_thin_rows(monkeypatch):
    hs = heroes()[:2]
    key = next(iter(bs.S["items"]))
    good = {"key": key, "n": 400, "dw": 1.0, "lo": 0.2, "hi": 1.8, "wr": 51.0, "w0": 50.0}
    thin = {"key": key, "n": 10, "dw": 9.0, "lo": None, "hi": None, "wr": 90.0, "w0": 50.0}
    monkeypatch.setattr(bs, "BUILD", None)
    monkeypatch.setattr(bs, "HB", None)  # the older export's path; the 7.42a one is tested in test_build_site
    monkeypatch.setattr(bs, "item_pages", lambda h, o=None: {key: [(hs[1], thin), (hs[0], good)]})
    monkeypatch.setattr(bs, "S", {**bs.S, "overall": [good]})
    best = bs.icompare_facts(hs)[key]["best"]
    assert best["slug"] == hs[0]["slug"] and best["dw"] == 1.0


def test_build_works_without_js_and_ships_no_raw_data(out):
    paths = bs.build_item_compare(heroes())
    assert paths[0] == bs.ICOMPARE_PATH and len(paths) > 1
    index = (out / "compare-items" / "index.html").read_text(encoding="utf-8")
    assert index.count('href="/compare-items/') >= len(paths) - 1       # every pair linked in plain HTML
    assert "hidden" in index                                            # picker stays hidden until JS runs
    pair = (out / paths[1].strip("/") / "index.html").read_text(encoding="utf-8")
    assert "<table>" in pair and "Best hero" in pair
    raw = (out / "assets" / "compare-items-data.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    assert data["items"] and all(len(v) == 6 for v in data["items"].values())
    assert "match_id" not in raw and len(raw) < 150_000  # holds each item's ready-made HTML


def test_index_lists_are_rows_with_item_icons(out):
    bs.build_item_compare(heroes())
    index = (out / "compare-items" / "index.html").read_text(encoding="utf-8")
    assert "plain-list" not in index and '<ul class="hrows names items">' in index
    assert 'width="44" height="32" loading="lazy">' in index


def test_named_pairs_are_listed_once_in_either_order():
    keys = [frozenset(p) for p in bs.icompare_named.__globals__["NAMED_PAIRS"]]
    assert len(set(keys)) == len(keys) and all(len(k) == 2 for k in keys)


def test_named_pairs_dedupe_and_skip_missing_or_thin_items(monkeypatch):
    facts = {k: fact(k, 5000, 1.0, 0.5, 1.5) for k in "ab"}
    facts["t"] = fact("t", 5, 1.0, None, None)
    monkeypatch.setitem(bs.icompare_named.__globals__, "NAMED_PAIRS", (("b", "a"), ("a", "b"), ("a", "gone"), ("t", "a")))
    assert [(a["key"], b["key"]) for a, b in bs.icompare_named(facts)] == [("a", "b")]


def test_named_pairs_get_a_page_links_and_search(out, monkeypatch):
    # CI's made-up stats need not hold the real items, so one pair comes from whatever the data has.
    have = sorted((k for k, f in bs.icompare_facts(heroes()).items() if f["v"] != "thin"), reverse=True)[:2]
    named = bs.icompare_named.__globals__["NAMED_PAIRS"]
    monkeypatch.setitem(bs.icompare_named.__globals__, "NAMED_PAIRS", (*named, tuple(have)))
    paths = bs.build_item_compare(heroes())
    assert len(paths) == len(set(paths)) and bs.NAMED_BUILT
    index = (out / "compare-items" / "index.html").read_text(encoding="utf-8")
    search = {r[1]: r for r in bs.search_index(heroes())}
    for a, b in bs.NAMED_BUILT:
        path = bs.icompare_path(a, b)
        assert path in paths and f'href="{path}"' in index and path in search
        assert (out / path.strip("/") / "index.html").exists()
        assert f'href="{path}"' in bs.icompare_links(a["key"]) and f'href="{path}"' in bs.icompare_links(b["key"])
    for a, b in bs.PAIRS_BUILT:
        path = bs.icompare_path(a, b)
        assert f'href="{path}"' in bs.icompare_links(a["key"]) and f'href="{path}"' in bs.icompare_links(b["key"])


def test_index_heading_says_how_the_list_is_ordered():
    assert "Items that clearly help, highest ΔW first" in bs.icompare_index_answer({})
