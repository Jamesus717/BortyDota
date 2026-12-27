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


RANGES = {"above": (0.1, 0.4), "crossing": (-0.2, 0.3), "below": (-0.5, -0.1)}


def made_up(lo, hi, key):
    return {"key": key, "dw": (lo + hi) / 2, "lo": lo, "hi": hi, "n": 1000, "wr": 45.0, "w0": 46.0}


def claim_row(claim, any_rows=(), by_hero=None):
    d = proof_page.Data({"items": {}, "heroes": [], "build": {"any": list(any_rows), "order": {"1": {"by_hero": by_hero or {}}}}}, {})
    return next(r for r in proof_page.sanity_rows(d) if r[0].startswith(claim))


@pytest.mark.parametrize("case, says, agrees", [("above", "a small gain, close to 0.", False),
                                               ("crossing", "the range crosses 0.", True), ("below", "a small loss.", True)])
def test_midas_words_follow_the_range(case, says, agrees):
    _, what, _, _, ok = claim_row("Hand of Midas", [made_up(*RANGES[case], "hand_of_midas")])
    assert says in what and ok is agrees
    assert ("crosses 0" in what) is (case == "crossing")


@pytest.mark.parametrize("case, says", [("above", "it helps a little."), ("crossing", "it doesn't move the game."),
                                        ("below", "it doesn't save the game.")])
def test_rapier_words_follow_the_range(case, says):
    _, _, why, _, ok = claim_row("Divine Rapier", [made_up(*RANGES[case], "rapier")])
    assert why.endswith("On average " + says) and ok is True  # still bought from behind


@pytest.mark.parametrize("cases, why, every", [
    (("above",) * 4, "The heroes who farm with it all gain.", True),
    (("above", "above", "above", "below"), "Most of the heroes who farm with it gain.", False),
    (("above", "above", "crossing", "below"), "", False),
])
def test_battle_fury_keeps_every_hero(cases, why, every):
    heroes = {h: [made_up(*RANGES[c], "bfury")] for h, c in zip(("70", "8", "44", "1"), cases)}
    _, what, got, _, ok = claim_row("Battle Fury on its usual", by_hero=heroes)
    assert got == why and ok is every and ("every range above 0" in what) is every
    assert all(f"{h} " in what for h in heroes)  # no hero dropped


@pytest.mark.parametrize("w0, spot", [(46.0, "so it is often bought from a losing spot, which hides its value in the win rate."),
                                      (49.96, "bought it, an even spot."),
                                      (53.0, "so it is often bought from a winning spot.")])
def test_helm_spot_follows_the_number(w0, spot):
    helm = made_up(*RANGES["above"], "helm_of_the_dominator") | {"w0": w0}
    d = proof_page.Data({"items": {}, "heroes": [], "build": {"any": [helm], "order": {}}}, {})
    said = proof_page.surprises(d)
    assert spot + "</li>" in said and "even or losing" not in said


@pytest.mark.parametrize("w0, words", [(49.3, "because it's often bought from a losing spot (49.3% when bought)."),
                                       (49.96, "though it's often bought from an even spot (50.0% when bought)."),
                                       (53.0, "though it's often bought from a winning spot (53.0% when bought).")])
def test_radiance_spot_follows_the_number(w0, words):
    rows = [made_up(*RANGES["above"], k) for k in ("octarine_core", "radiance")]
    rows[1]["w0"] = w0
    d = proof_page.Data({"items": {}, "heroes": [], "build": {"any": rows, "order": {}}}, {})
    said = proof_page.winrate_section(d)
    assert words in said and "even or losing" not in said


@pytest.mark.parametrize("wr, words", [(47.4, "Its buyers win only 47.4%,"), (52.6, "Its buyers win 52.6%,"), (49.97, "Its buyers win 50.0%,")])
def test_radiance_only_follows_the_number(wr, words):
    rows = [made_up(*RANGES["above"], k) for k in ("octarine_core", "radiance")]
    rows[1]["wr"] = wr
    d = proof_page.Data({"items": {}, "heroes": [], "build": {"any": rows, "order": {}}}, {})
    assert words in proof_page.winrate_section(d)


@pytest.mark.parametrize("wr, words", [(47.4, "yet its buyers win only 47.4%"), (52.6, "and its buyers win 52.6%"), (49.97, "yet its buyers win 50.0%")])
def test_helm_only_follows_the_number(wr, words):
    helm = made_up(*RANGES["above"], "helm_of_the_dominator") | {"wr": wr}
    d = proof_page.Data({"items": {}, "heroes": [], "build": {"any": [helm], "order": {}}}, {})
    assert words in proof_page.surprises(d)


def test_how_it_works_draws_the_proof_charts(out):
    bs.build_how()
    page = (out / "how-it-works" / "index.html").read_text(encoding="utf-8")
    assert page.count('<svg class="proof-chart"') == 2
    assert "Model said (win chance)" in page and "Actually won" in page and "Game minute" in page
    assert ".proof-chart{" in page


def test_no_net_worth_key_without_its_line():
    assert "net worth" not in proof_page.minute_svg([{"m": 10, "acc": 60.0}]).split("proof-key")[1]


def test_claim_and_surprise_icons_link_and_the_page_ends_on_heroes(out):
    helm = made_up(*RANGES["above"], "helm_of_the_dominator")
    d = proof_page.Data({"items": {"helm_of_the_dominator": {"name": "Helm", "img": "h.png"}},
                         "heroes": [{"id": "77", "name": "Lycan", "slug": "lycan", "img": "l.png"}],
                         "build": {"any": [helm], "order": {"1": {"by_hero": {"77": [helm]}}}}}, {})
    said = proof_page.surprises(d)
    assert 'href="/items/helm-of-the-dominator/" aria-label="Helm"' in said
    assert 'href="/heroes/lycan/" aria-label="Lycan"' in said
    bs.build_proof()
    page = (out / "proof" / "index.html").read_text(encoding="utf-8")
    assert """<a class="btn primary" href="/heroes/">Find your hero's build</a>""" in page
    assert '<a href="/grade/">Grade a game</a>' in page
    assert re.search(r'<div class="method-table proof-table">.*?<span class="picons"><a href="/items/', page, re.S)


def test_proof_item_rows_are_the_item_files(tmp_path, monkeypatch):
    file = {"buys": 7, "dw5": -1.0, "lo": -2.0, "hi": 0.0, "wr": 50.3, "w0": 49.3}
    build = {"any": [made_up(*RANGES["above"], "rapier")]}
    monkeypatch.setattr(bs, "S", {"items": {"rapier": {}}, "build": build})
    monkeypatch.setattr(bs, "BUILD", build)
    monkeypatch.setattr(bs, "HB", type("Files", (), {"item_file": lambda self, key: file})())
    monkeypatch.setattr(proof_page, "body", lambda S, P, name: S["build"]["any"])
    (tmp_path / "proof.json").write_text("{}", encoding="utf-8")
    assert bs.proof_body.__wrapped__(tmp_path / "proof.json") == [
        {"key": "rapier", "n": 7, "dw": -1.0, "lo": -2.0, "hi": 0.0, "wr": 50.3, "w0": 49.3}]


def test_proof_hero_and_timing_rows_are_the_export_files(tmp_path, monkeypatch):
    bucket = {"from": 9, "to": 12, "n": 7, "dw5": 2.0, "lo": 1.0, "hi": 3.0}
    slot = {"order": 1, "n": 9, "dw5": -1.0, "lo": -2.0, "hi": 0.0}
    hero = {"positions": {"all": {"items": [{"key": "radiance", "by_order": [slot, {**slot, "order": 2, "n": 5}]}]}}}
    build = {"any": [], "order": {"1": {"by_hero": {"36": [made_up(*RANGES["above"], "radiance")]}}},
             "curves": {"item": {"bfury": [[11.5, 9.0, 8.0, 10.0, 100]]}}}
    monkeypatch.setattr(bs, "S", {"items": {}, "heroes": [{"id": "36"}], "build": build})
    monkeypatch.setattr(bs, "BUILD", build)
    monkeypatch.setattr(bs, "HB", type("Files", (), {"item_file": lambda self, key: {"timing": [bucket]},
                                                     "hero": lambda self, hid: hero})())
    monkeypatch.setattr(proof_page, "body", lambda S, P, name: proof_page.Data(S, P))
    (tmp_path / "proof.json").write_text("{}", encoding="utf-8")
    d = bs.proof_body.__wrapped__(tmp_path / "proof.json")
    assert d.first_row("36", "radiance") == {"key": "radiance", "n": 9, "dw": -1.0, "lo": -2.0, "hi": 0.0}
    assert d.curve("bfury", 9) == {**bucket, "dw": 2.0}


def test_heroes_list_says_games_count_all_roles(out):
    bs.build_heroes_index([h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])])
    assert "then games and win rate (all roles)." in (out / "heroes" / "index.html").read_text(encoding="utf-8")


def test_role_tag_page_says_games_count_all_roles(out):
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    roles = bs.site_roles(heroes)
    if not roles:
        pytest.skip("no role tags")
    bs.build_heroes_index(heroes)
    page = (out / "heroes" / "role" / bs.role_slug(roles[0]) / "index.html").read_text(encoding="utf-8")
    assert "the hero's games (all roles)." in page
    assert "games and win rate" not in page.split("<main", 1)[-1].split('class="grid"')[0]


def test_home_picker_and_more_heroes_say_games_count_all_roles(out):
    hero = {"name": "Sniper", "slug": "sniper", "img": "/x.png", "buys": 10}
    bs.build_home([hero])
    assert "games in our data (all roles)." in (out / "index.html").read_text(encoding="utf-8")
    assert "games (all roles)." in bs.more_grid([hero])


@pytest.mark.parametrize("bucket, says", [((9, 15), "9 to 15 min"), ((21, 24), "21 to 24 min"), ((75, 108), "75 to 108 min")])
def test_minutes_says_the_whole_bucket(bucket, says):
    assert proof_page.minutes({"from": bucket[0], "to": bucket[1]}) == says


@pytest.mark.parametrize("key, claim, starts, up", [("bfury", "A late Battle Fury", (9, 18), False),
                                                    ("radiance", "Radiance is a timing", (12, 21), False),
                                                    ("aeon_disk", "Aeon Disk", (30, 42), True)])
@pytest.mark.parametrize("second, says", [(3.0, "ΔW agrees"), (1.5, "leans that way"), (-1.0, "")])
def test_two_minute_claims_agree_only_when_the_ranges_are_apart(key, claim, starts, up, second, says):
    points = (1.0, 1.0 + second if up else 1.0 - second)  # second: how far it moves the claimed way
    rows = [{"from": m, "to": m + 3, "dw5": v, "lo": v - 1, "hi": v + 1, "n": 1000} for m, v in zip(starts, points)]
    d = proof_page.Data({"items": {}, "heroes": [], "build": {"timing": {key: rows}}}, {})
    html = proof_page.sanity_section(d)
    assert claim in html
    assert ("ΔW agrees" in html) is (says == "ΔW agrees")
    assert ("leans that way" in html) is (says == "leans that way")
