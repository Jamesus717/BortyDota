"""Answer-first boxes on the tier, compare and counter pages: only clear results are named, numbers match the
tables they sum up, most bought is never shown as best, and every box links the ΔW explainer."""

import re

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def heroes(n=None):
    hs = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    return hs[:n] if n else hs


def qa(html):
    m = re.search(r'<div class="qa".*?</div>', html, re.S)
    assert m, "no answer box"
    return m.group(0)


def set_matchups(monkeypatch, alls, vs=None):
    """alls: {hero_id: [games, win rate]}; vs: {(hero_id, enemy_id): [games, wr, lo, hi]}."""
    m = {i: {"all": a, "vs": {}} for i, a in alls.items()}
    for (i, j), row in (vs or {}).items():
        m[i]["vs"][j] = row
    monkeypatch.setattr(bs, "HB", None)  # hero numbers from these matchup rows, not the export
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": m})
    return {"hero": m}


# --- tiers ---------------------------------------------------------------

def tier_row(name, tier, wr, n=5000, hid="x"):
    return {"hero": {"id": hid, "name": name, "slug": name.lower(), "img": ""}, "n": n, "wr": wr,
            "lo": None if tier == "thin" else wr - 1, "hi": None if tier == "thin" else wr + 1, "tier": tier}


def test_tier_picks_name_only_clearly_above_heroes_by_win_rate():
    rows = [tier_row("A", "above", 53.0), tier_row("B", "above", 55.0), tier_row("C", "avg", 58.0),
            tier_row("D", "thin", 80.0), tier_row("E", "below", 45.0)]
    assert [r["hero"]["name"] for r in bs.tier_picks(rows, 3)] == ["B", "A"]   # never filled from avg or thin
    assert bs.tier_picks([tier_row("C", "avg", 58.0)], 3) == []


def test_role_with_no_clear_hero_says_so(monkeypatch):
    a, b = heroes(2)
    monkeypatch.setattr(bs, "hero_roles", lambda hid: ["Carry"] if hid == a["id"] else ["Support"])
    rows = [dict(tier_row(a["name"], "above", 54.0), hero=a), dict(tier_row(b["name"], "avg", 51.0), hero=b)]
    picks = dict(bs.tier_role_picks(rows, ["Carry", "Support"]))
    assert [r["hero"]["id"] for r in picks["Carry"]] == [a["id"]] and picks["Support"] == []
    box = bs.tier_answer(rows, "", "All", ["Carry", "Support"])
    assert "No hero is clearly above average yet" in box and bs.e(a["name"]) in box and bs.e(b["name"]) not in box


def test_tier_page_leads_with_the_answer_and_its_numbers_match_the_table(out, monkeypatch):
    ids = [h["id"] for h in heroes(4)]
    monkeypatch.setattr(bs, "hero_roles", lambda hid: ["Carry"])
    set_matchups(monkeypatch, {ids[0]: [5000, 56.0], ids[1]: [5000, 45.0], ids[2]: [150, 53.0], ids[3]: [60, 80.0]})
    bs.build_tiers()
    page = (out / "tiers" / "index.html").read_text(encoding="utf-8")
    box = qa(page)
    assert page.index('class="qa"') < page.index("<table")
    assert "Strongest picks right now by role" in box and 'href="/how-dw-works/"' in box and "not ΔW" in box
    top = next(r for r in bs.tier_rows() if r["hero"]["id"] == ids[0])
    rng = f"{top['lo']:.1f}% to {top['hi']:.1f}%"
    assert "56.0%" in box and rng in box and "5,000 games" in box and "Clearly above 50%" in box
    table = page.split("<table", 1)[1]
    assert "56.0%" in table and rng in table          # same numbers as the table, not hand-made ones
    assert "80.0%" not in box and "45.0%" not in box  # thin and below are never named


def test_role_page_answer_is_top_three_for_that_role(out, monkeypatch):
    hs = heroes(6)
    monkeypatch.setattr(bs, "hero_roles", lambda hid: ["Carry"])
    set_matchups(monkeypatch, {h["id"]: [8000, 52.0 + i] for i, h in enumerate(hs)})
    bs.build_tiers()
    box = qa((out / "tiers" / "role" / "carry" / "index.html").read_text(encoding="utf-8"))
    assert "Strongest Carry picks right now" in box
    assert box.count("<li>") == bs.TIER_PICKS_SUB
    assert bs.e(hs[-1]["name"]) in box and bs.e(hs[0]["name"]) not in box   # highest win rates, not the first listed


# --- counter picks -----------------------------------------------------------

def fake_vs(vs, overall=None):
    ids = set(vs) | {e for v in vs.values() for e in v}
    return {"hero": {h: {"all": (overall or {}).get(h, [5000, 50.0]), "vs": vs.get(h, {})} for h in ids}}


def test_counter_scores_count_games_over_the_enemies_used():
    m = fake_vs({"a": {"x": [300, 56.0, 52.0, 60.0], "y": [200, 54.0, 50.0, 58.0], "z": [50, 90.0, 80.0, 99.0]}})
    r = bs.counter_scores(["x", "y", "z"], m, 100)[0]
    assert r["k"] == 2 and r["n"] == 500        # z is under the minimum: its 50 games are not counted


def test_top_counters_are_clear_distinct_and_biggest_first():
    m = fake_vs({"a": {"x": [300, 58.0, 54.0, 62.0], "y": [300, 57.0, 53.0, 61.0]},
                 "b": {"x": [300, 57.5, 53.5, 61.5], "z": [300, 52.0, 48.0, 56.0]},
                 "c": {"w": [300, 60.0, 49.0, 71.0], "v": [400, 54.0, 51.0, 57.0]}})
    tops = bs.top_counters(m, 100, 3)
    assert [(r["id"], r["enemy"]) for r in tops] == [("a", "x"), ("c", "v")]   # b vs x: x already named; b vs z and c vs w unclear
    assert bs.top_counters(fake_vs({"s": {"x": [120, 70.0, 51.0, 89.0]}, "t": {"y": [3000, 56.0, 54.0, 58.0]}}), 100, 3)[0]["id"] == "t"   # solid beats big-but-noisy
    assert all(r["v"] == "helps" for r in tops) and tops[0]["edge"] == 8.0 and tops[0]["n"] == 300


def test_counter_page_leads_with_top_counters(out, monkeypatch):
    a, b, c = heroes(3)
    set_matchups(monkeypatch, {a["id"]: [5000, 50.0], b["id"]: [5000, 50.0], c["id"]: [5000, 50.0]},
                 {(a["id"], b["id"]): [900, 56.0, 52.7, 59.2]})
    bs.build_counter([a, b, c])
    page = (out / "counter" / "index.html").read_text(encoding="utf-8")
    box = qa(page)
    assert page.index("data-counter hidden") < page.index('class="qa"') < page.index("How we combine them")
    assert bs.e(a["name"]) in box and "+6.0" in box and "+2.7 to +9.2" in box and "900 games" in box and "Clearly good" in box
    assert 'href="/how-dw-works/"' in box


def test_counter_page_without_clear_counters_says_so(out, monkeypatch):
    a, b = heroes(2)
    set_matchups(monkeypatch, {a["id"]: [5000, 50.0], b["id"]: [5000, 50.0]}, {(a["id"], b["id"]): [900, 51.0, 47.0, 55.0]})
    bs.build_counter([a, b])
    assert "No hero has a clear one-on-one edge" in qa((out / "counter" / "index.html").read_text(encoding="utf-8"))


# --- compare heroes ---------------------------------------------------------

def test_compare_pair_page_leads_with_verdict_and_says_most_bought(out, monkeypatch):
    a, b = sorted(heroes(2), key=lambda h: h["slug"])
    set_matchups(monkeypatch, {a["id"]: [20000, 55.0], b["id"]: [20000, 45.0]},
                 {(a["id"], b["id"]): [800, 57.0, 53.6, 60.4], (b["id"], a["id"]): [800, 43.0, 39.6, 46.4]})
    bs.build_compare([a, b])
    page = (out / bs.compare_path(a, b).strip("/") / "index.html").read_text(encoding="utf-8")
    box = page[page.index('class="qa qa-pair'):page.index("data-pair-copy")]
    fa = bs.compare_facts(a)
    assert page.index('class="qa qa-pair') < page.index("<table")
    assert "real difference" in box and f"{fa['wr']:.1f}%" in box and f"{fa['lo']:.1f}% to {fa['hi']:.1f}%" in box
    assert "20,000 games" in box and "57.0%" in box
    assert box.count('<img ') == 2 and box.count('class="bar"') == 2 and box.index("real difference") < box.index("<ol")
    assert f'class="btn primary" href="{bs.GRADE_PATH}"' in page
    assert "Most-bought core items" in page and "Top core items" not in page and "not the best" in page
    assert 'href="/how-dw-works/"' in page
    index = qa((out / "compare" / "index.html").read_text(encoding="utf-8"))
    assert "Most-played matchups" in index and "800 games" in index and "clearly ahead" in index


# --- compare items ----------------------------------------------------------

def fact(key, n, dw, lo, hi):
    row = {"key": key, "n": n, "dw": dw, "lo": lo, "hi": hi, "wr": 52.0, "w0": 50.0}
    return {"key": key, "name": key.title(), "row": row, "v": bs.verdict(row), "best": None}


def test_item_answer_ranks_clear_helpers_by_dw_not_buys():
    facts = {f["key"]: f for f in (fact("popular", 90000, 0.5, 0.2, 0.8), fact("strong", 3000, 2.5, 1.0, 4.0),
                                   fact("unsure", 50000, 3.0, -1.0, 7.0), fact("thin", 10, 9.0, None, None),
                                   fact("mid", 8000, 1.2, 0.4, 2.0))}
    assert [f["key"] for f in bs.icompare_top(facts, 3)] == ["strong", "mid", "popular"]
    box = bs.icompare_index_answer(facts)
    assert "Unsure" not in box and "Thin" not in box and "3,000 buys" in box and 'href="/how-dw-works/"' in box


def test_item_pair_answer_has_both_sides_with_range_and_buys():
    a, b = fact("a", 5000, 3.0, 2.0, 4.0), fact("b", 20, 1.0, None, None)
    box = bs.icompare_answer(a, b)
    assert "ΔW +3.0%" in box and "+2.0% to +4.0%" in box and "5,000 buys" in box and "Clearly helps" in box
    assert "Too few buys" in box and "no verdict" in box
    assert box.count('class="bar"') == 1 and box.index("no verdict") < box.index("<ol")  # thin item: no bar


def test_all_page_groups_roles_by_hero_so_one_hero_is_listed_once(monkeypatch):
    a, b, c = heroes(3)
    roles = {a["id"]: ["Carry", "Nuker"], b["id"]: ["Carry", "Nuker", "Support"], c["id"]: ["Support"]}
    monkeypatch.setattr(bs, "hero_roles", lambda hid: roles.get(hid, []))
    rows = [dict(tier_row(a["name"], "above", 56.0), hero=a), dict(tier_row(b["name"], "above", 54.0), hero=b),
            dict(tier_row(c["name"], "avg", 58.0), hero=c)]
    lines, empty = bs.tier_role_lines(rows, ["Carry", "Nuker", "Support", "Pusher"])
    assert len(lines) == 2 and empty == ["Pusher"]
    assert "Highest win rate for Carry, Nuker" in lines[0] and bs.e(a["name"]) in lines[0]
    assert "Highest win rate for Support" in lines[1] and "2nd highest for Carry, Nuker" in lines[1]
    assert not any(bs.e(c["name"]) in x for x in lines)


def test_dw_range_never_looks_zero_width():
    assert bs.dw_range(1.76, 1.84) == "+1.76% to +1.84%"
    assert bs.dw_range(1.3, 1.5) == "+1.3% to +1.5%"
    assert "+1.76% to +1.84%" in bs.icompare_answer(fact("a", 400000, 1.8, 1.76, 1.84), fact("b", 5000, 1.0, 0.5, 1.5))
