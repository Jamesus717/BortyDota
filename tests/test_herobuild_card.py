"""Hero page build card: fixture tests (no mock needed) plus a loop over the mock when it exists."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))

from herobuild import card, data  # noqa: E402


class FakeStats(data.Stats):
    def __init__(self, hero: dict):
        self.meta = {"patch": "7.42a", "rank_floor": "Ancient 2+"}
        self.const = {
            "items": {k: {"name": k.replace("_", " ").title(), "img": f"/i/{k}.png", "cost": 1, "is_core": k in CORE}
                      for k in ["tango", "branches", "magic_wand", "power_treads", "bf", "manta", "abyss", "bkb", "mkb", "sb"]},
            "abilities": {"q": {"name": "Blade Fury", "img": "/a/q.png"}, "w": {"name": "Ward", "img": "/a/w.png"},
                          "t1": {"name": "+10 Armor", "img": ""}},
            "heroes": {"1": {"name": "Juggernaut", "slug": "juggernaut", "img": "/h/jug.png"},
                       "2": {"name": "Axe", "slug": "axe", "img": ""}},
        }
        self._hero = hero
        self._new = set()

    def hero(self, hero_id):
        return self._hero


CORE = {"bf", "manta", "abyss", "bkb", "mkb", "sb"}


def ctx(b, e, a):
    return [{"state": s, "n": 200, "dw5": v, "lo": v - 1, "hi": v + 1} for s, v in (("behind", b), ("even", e), ("ahead", a))]


def block(**over):
    b = {
        "games": 1000, "share": 100.0, "facets": [],
        "starting_items": {"sets": [{"items": ["tango", "branches", "branches"], "n": 400, "share": 40.0, "wr": 51.0,
                                     "lane_dw": 1.2}]},
        "skill_builds": {"orders": [{"levels": ["q", "w", "q", "w", "q", "w", "q", "w", "q", "talent"]}],
                         "talents": [{"level": 10, "options": [{"ability": "t1", "share": 60.0, "dw5": None},
                                                               {"ability": "q", "share": 40.0, "dw5": None}]}],
                         "max_order": [{"order": ["q", "w"]}]},
        "boots": [{"key": "power_treads", "n": 500, "avg_min": 9.0, "dw5": 0.4, "lo": 0.1, "hi": 0.7}],
        "early": [{"key": "magic_wand", "n": 300, "avg_min": 5.0, "dw5": 0.2, "lo": -0.1, "hi": 0.5}],
        "core_builds": [
            {"path": ["bf", "manta", "abyss"], "n": 900, "wr": 50.0, "avg_min": [13, 20, 28], "dw5": [0.1, 0.1, 0.1],
             "dw5_lo": [0, 0, 0], "dw5_hi": [1, 1, 1]},
            {"path": ["bf", "bkb", "abyss"], "n": 150, "wr": 55.0, "avg_min": [13, 21, 29], "dw5": [1.4, 1.0, 0.5],
             "dw5_lo": [1, 0.5, 0], "dw5_hi": [2, 2, 1]},
        ],
        "items": [
            {"key": "bf", "n": 800, "avg_min": 13.0, "dw5": 1.4, "lo": 1.0, "hi": 1.8, "timing": [{"from": 10}],
             "good_window": {"from": 10, "to": 15}, "context": ctx(6.7, 1.0, 0.5)},
            {"key": "manta", "n": 200, "avg_min": 20.0, "dw5": 0.3, "lo": 0.0, "hi": 0.6},
            {"key": "mkb", "n": 120, "buy_rate": 12.0, "avg_min": 35.0, "dw5": 0.9, "lo": 0.4, "hi": 1.4, "context": ctx(0, 0, 0)},
            {"key": "sb", "n": 120, "buy_rate": 12.0, "avg_min": 20.0, "dw5": 0.5, "lo": 0.1, "hi": 0.9, "context": ctx(3.0, 0, 0.5)},
        ],
    }
    b.update(over)
    return b


def hero(**over):
    return {"hero": "1", "positions": {"all": block(**over),
                                       "1": block(share=85.0), "3": block(share=15.0)}}


def html(h=None, pos="all"):
    h = h or hero()
    return card.render(FakeStats(h), "1", pos)


def test_pos_href():
    assert card.pos_href("axe", "3", "3") == "/heroes/axe/"
    assert card.pos_href("axe", "all", "3") == "/heroes/axe/all/"
    assert card.pos_href("axe", "1", "all") == "/heroes/axe/pos-1/"
    assert card.pos_href("axe", "all", "all") == "/heroes/axe/"


def test_best_path_shows_first_and_toggle_when_different():
    out = html()
    assert out.index("Best-supported path") < out.index("Most played")
    assert out.count("data-show=") == 2
    # best path (bkb) is visible, most played (manta) is hidden
    best = out.split('id="hbp-1-all-best"')[1].split('id="hbp-1-all-most"')[0]
    assert "Bkb" in best and "hidden" not in best.split(">")[0]
    most_tag = out.split('id="hbp-1-all-most"')[1].split(">")[0]
    assert "hidden" in most_tag


def test_no_toggle_when_same_path():
    only = [{"path": ["bf", "manta", "abyss"], "n": 900, "wr": 50.0, "avg_min": [1, 2, 3], "dw5": [1, 1, 1],
             "dw5_lo": [0, 0, 0], "dw5_hi": [2, 2, 2]}]
    out = html(hero(core_builds=only))
    assert "data-show=" not in out
    assert "Most played and best-supported" in out


def test_facets_hidden_when_empty_and_shown_when_present():
    assert "hbfacets" not in html()
    out = html(hero(facets=[{"id": 1, "share": 60.0}]))
    assert "hbfacets" in out and "Facet 1" in out


def test_thin_data_pill():
    thin = [{"path": ["bf", "manta"], "n": 60, "wr": 50.0, "avg_min": [1, 2], "dw5": [1, 1],
             "dw5_lo": [0, 0], "dw5_hi": [2, 2]}]
    assert "Thin data" in html(hero(core_builds=thin))
    assert "Thin data" not in html()


def test_timing_links_only_when_row_has_timing():
    out = html()
    assert 'href="#timing-bf"' in out
    assert 'href="#timing-manta"' not in out
    assert 'href="#items"' in out


def test_dw_before_win_rate_in_core_block():
    core = html().split('id="hbp-1-all-best"')[1].split('id="hbp-1-all-most"')[0]
    assert core.index("dwchip") < core.index("% win")
    step = core.split('class="hbstep"')[1]
    assert step.index("dwchip") < step.index('class="sub')


def test_summary_and_reasons():
    out = html()
    assert "Bf first, done by 13 min avg in games with this core order (+1.4% ΔW in this build)." in out  # 150-game path: its own step ΔW
    assert "Across all builds: it clearly helps when bought while behind (+6.7%)." in out
    assert "Clearly helps when bought between 10 and 15 min." in out
    assert "best when you are behind" in out  # sb: 3.0 >= 0.5 + 1.5
    assert "late-game buy" in out  # mkb: avg_min 35, flat context


def test_summary_drops_clauses_without_data():
    out = html(hero(items=[{"key": "bf", "n": 800, "avg_min": 13.0, "dw5": 1.4, "lo": 1.0, "hi": 1.8}]))
    assert "clearly helps when" not in out and "Clearly helps when bought" not in out


def test_tabs_and_header():
    out = html(pos="1")
    assert out.count("<h1>") == 1 and "Juggernaut build" in out
    assert "Patch 7.42a · Ancient 2+ · 1,000 games" in out or "Patch 7.42a · Ancient 2+ · 850 games" in out
    assert 'aria-label="Position"' in out
    assert "Carry 85%" in out and "All roles" in out
    assert out.count('aria-current="page"') == 1


def test_empty_blocks_omitted_and_escaping():
    h = hero(boots=[], early=[], skill_builds={}, starting_items={}, core_builds=[], items=[])
    out = html(h)
    for title in ("Boots", "Early", "Skills", "Talents", "Start", "Core"):
        assert f"<h3>{title}</h3>" not in out
    h2 = hero()
    s = FakeStats(h2)
    s.const["heroes"]["1"]["name"] = "<b>X</b>"
    assert "<b>X</b>" not in card.render(s, "1", "all")


MOCK = data.MOCK


@pytest.mark.skipif(not (MOCK / "meta.json").exists(), reason="mock stats not generated")
def test_render_every_mock_hero_and_position():
    stats = data.Stats(MOCK)
    n = 0
    for entry in stats.index["heroes"]:
        hid = entry["id"]
        h = stats.hero(str(hid))
        if not h:
            continue
        for pos, _ in data.positions(h):
            assert card.render(stats, str(hid), pos)
            n += 1
    assert n > 0


def test_card_shows_pick_share_and_skips_rare_situational():
    """Pick rate is shown on the core path; items bought in under 5% of games stay out of "Then, if…"."""
    out = html()
    assert "picked in <b>" in out and "of games" in out
    assert "Mkb" in out.split("After the core")[1]  # bought in 12% of games: shown
    b = block()
    next(r for r in b["items"] if r["key"] == "mkb")["buy_rate"] = 2.0  # same item, rare: hidden
    then = html({"hero": "1", "positions": {"all": b}}).split("After the core")
    assert len(then) == 1 or "Mkb" not in then[1]


# --- v1.2 skill build ----------------------------------------------------------
def _skill_hero(games=1000, tl=None, levels=None):
    lv = levels or (["q", "w", "q", "w", "q", "w", "q", "w", "q", "w", "q", "w", "q", "w",
                     "special_bonus_t15", "special_bonus_attributes"])
    sb = {"orders": [{"levels": lv}], "max_order": [{"order": ["q", "w"]}],
          "talent_levels": tl if tl is not None else [
              {"level": 10, "ability": 58.0, "talent": 38.0, "attributes": 4.0, "n": 500},
              {"level": 15, "ability": 20.0, "talent": 70.0, "attributes": 10.0, "n": 400},
              {"level": 20, "ability": 50.0, "talent": 40.0, "attributes": 10.0, "n": 50}]}
    return hero(games=games, skill_builds=sb)


def _skill_html(h, pos="all"):
    s = FakeStats(h)
    s.const["abilities"]["special_bonus_t15"] = {"name": "+25 Damage <x>", "img": "", "is_talent": True}
    s.const["abilities"]["special_bonus_attributes"] = {"name": "Attributes", "img": "", "is_talent": False}
    return card.render(s, "1", pos)


def _skill_block(out):
    return out.split('hbphase skills')[1].split("</ol>")[0]


def test_skill_markers_in_words():
    out = _skill_html(_skill_hero())
    strip = _skill_block(out)
    assert strip.count('<li class="hblvl') == 16
    assert ">skill instead</span>" in strip and "Gold boxes are talent levels" in out  # level 10
    assert "+25 Damage &lt;x&gt;" in strip and "+25 Damage <x>" not in out  # talent name, escaped
    assert ">+Stats</span>" in strip  # level 16 chip


def test_talent_level_lines_bold_biggest():
    out = _skill_html(_skill_hero())
    assert "Level 10: <b>ability 58%</b> · talent 38% · stats 4%" in out
    assert "Level 15: ability 20% · <b>talent 70%</b> · stats 10%" in out
    assert "Level 20" not in out  # n < 100 hides 20/25


def test_talent_level_20_shown_with_enough_players():
    tl = [{"level": 20, "ability": 50.0, "talent": 40.0, "attributes": 10.0, "n": 150}]
    assert "Level 20: <b>ability 50%</b>" in _skill_html(_skill_hero(tl=tl))


def test_skill_row_before_then_and_empty_talent_levels():
    out = _skill_html(_skill_hero())
    assert out.index("Skill build") < out.index("After the core")
    assert out.index("Core") < out.index("Skill build")
    empty = _skill_html(_skill_hero(tl=[]))
    assert "hbtlvs" not in empty and "Max first:" in empty and "Blade Fury" in empty


def test_short_order_falls_back():
    out = _skill_html(_skill_hero(levels=["q", "w", "q", "w", "q", "w", "q", "w", "q", "special_bonus_t15"]))
    assert _skill_block(out).count('<li class="hblvl') == 10


def test_early_data_line():
    thin = _skill_html(_skill_hero(games=120))
    assert "Early data: 120 games so far." in thin
    assert "hbearly" not in _skill_html(_skill_hero(games=300))
    assert thin.index("hbearly") < thin.index("hbpos")


def test_thin_core_lists_most_bought_items_and_modal_skills():
    """Early data: no path with 30+ games -> no made-up headline build; no exact order -> per-level picks."""
    b = block()
    for p in b["core_builds"]:
        p["n"] = 5
    b["skill_builds"]["orders"] = []
    b["skill_builds"]["by_level"] = [{"level": 1, "picks": [{"ability": "q", "kind": "ability", "n": 50, "share": 80.0}]}]
    out = html({"hero": "1", "positions": {"all": b}})
    assert "Not enough games for a full core build yet" in out
    assert "Most common pick at each level" in out


def test_core_steps_solid_path_shows_this_order_and_never_sums_them():
    only = [{"path": ["bf", "manta", "abyss"], "n": 900, "wr": 50.0, "avg_min": [13, 20, 28], "dw5": [0.1, 0.2, 0.3],
             "dw5_lo": [0, 0, 0], "dw5_hi": [1, 1, 1]}]
    out = html(hero(core_builds=only))
    core = out.split('class="hbsteps hbcore"')[1].split("</ol>")[0]
    assert ">+0.2%<" in core and ">+0.3%<" in core  # manta's own row is +0.3 at slot 2; this order says +0.2
    assert "win chance for this core" not in out and ">+0.6<" not in out  # step ΔWs are never added up
    assert "games with this exact order" in out


def test_core_steps_thin_path_uses_each_items_own_row_and_no_total():
    only = [{"path": ["bf", "manta", "abyss"], "n": 60, "wr": 50.0, "avg_min": [13, 20, 28], "dw5": [0.1, 0.1, 0.1],
             "dw5_lo": [0, 0, 0], "dw5_hi": [1, 1, 1]}]
    out = html(hero(core_builds=only))
    core = out.split('class="hbsteps hbcore"')[1].split("</ol>")[0]
    assert "+0.3" in core and core.count(">+0.1%<") == 1  # abyss has no row: falls back to the path value
    assert "too few games for this exact order" in out and "win chance for this core" not in out


def test_early_chip_uses_items_own_row():
    # early row says +0.2 (early-buy sample); the item's own row says +2.5 clearly helps -> the card shows +2.5
    items = block()["items"] + [{"key": "magic_wand", "n": 400, "avg_min": 6.0, "dw5": 2.5, "lo": 1.0, "hi": 4.0}]
    out = html(hero(items=items))
    early = out[out.index('class="hbphase early"'):].split("</ul>")[0]
    assert "+2.5" in early and "+0.2" not in early


def test_parts_note_only_when_export_collapses_parts():
    assert data.parts_note({}) == ""
    note = data.parts_note({"collapse_parts": {"within_s": 180, "rule": "no other item bought in between"}})
    assert "within 3 minutes" in note and "Sange right before Sange and Yasha" in note
    assert "within 90 seconds" in data.parts_note({"collapse_parts": {"within_s": 90}})
    s = FakeStats(hero())
    assert "Parts built straight into" not in card.render(s, "1", "all")
    s.meta["collapse_parts"] = {"within_s": 180}
    out = card.render(s, "1", "all")
    assert out.index('class="hbphase core"') < out.index("Parts built straight into a bigger item")


# --- the quick guide at the top of the overview ---------------------------------
def parts(h=None, pos="all", **kw):
    return card.render_parts(FakeStats(h or hero()), "1", pos, "", **kw)


def test_quick_guide_order_words_and_links():
    both = parts(pages={"bf", "bkb"})
    out, top = both["quick"], both["answer"]  # the build details, and the rail above them
    assert out.index("Start") < out.index("Core 1") < out.index("Core 2") < out.index("Late: pick one")
    assert "~13 min" in top and "Clearly helps" in top and '<span class="hbq-likely">likely </span>+1.0% to +2.0%' in out and "150 games" in out
    assert 'href="/items/bf/?from=juggernaut/all"' in out
    assert 'href="/items/abyss/' not in out  # no item page: no dead link
    assert "win chance for this core" not in out
    assert "Best-supported path" in out and "not a combined score" in out and "Most bought" in out and "/how-dw-works/" in top
    best, most = out.split('-most" hidden>')
    assert "not a combined score" in best and "not a combined score" not in most
    assert "Most bought: the core order used in the most games" in most
    # said once: the rail has the record and why it runs high, the details only the share
    best = out.split('id="hbp-1-all-best"')[1].split('id="hbp-1-all-most"')[0]
    assert "of games used this exact order." in best and "so that win rate runs high" not in best
    assert "Won with this order" in top and "runs high" in top


def test_quick_guide_back_link_keeps_the_role():
    assert '?from=juggernaut"' in parts(pos="1")["quick"]          # the default role: the hero's own page
    assert '?from=juggernaut/pos-3"' in parts(pos="3")["quick"]


def test_quick_guide_header_has_role_sample_and_date():
    head = parts(updated="2026-12-08")["head"]
    assert "All roles · Patch 7.42a · Ancient 2+ · 1,000 games · Updated 2026-12-08" in head


def test_situational_only_when_ranges_do_not_overlap():
    items = block()["items"] + [
        {"key": "abyss", "n": 400, "buy_rate": 20.0, "avg_min": 30.0, "dw5": 1.0, "lo": 0.5, "hi": 1.5,
         "context": ctx(5.0, 1.0, 0.5)},
        {"key": "bkb", "n": 400, "buy_rate": 20.0, "avg_min": 30.0, "dw5": 1.0, "lo": 0.5, "hi": 1.5,
         "context": ctx(2.0, 1.0, 0.5)}]
    only = [{"path": ["bf", "manta"], "n": 900, "wr": 50.0, "avg_min": [13, 20], "dw5": [1, 1],
             "dw5_lo": [0.5, 0.5], "dw5_hi": [2, 2]}]
    stats = FakeStats(hero(items=items, core_builds=only))
    rows = card.split_rows(stats, block(items=items), "behind", "ahead", set())
    assert [r["key"] for r, _, _ in rows if r["key"] in ("abyss", "bkb")] == ["abyss"]  # bkb's ranges overlap
    flat = [dict(r, context=ctx(1.0, 1.0, 1.0)) for r in items]
    assert card.situational(FakeStats(hero(items=flat)), block(items=flat), "juggernaut") == ""


def test_quick_guide_thin_hero_says_so():
    thin = [{"path": ["bf", "manta"], "n": 12, "wr": 50.0, "avg_min": [13, 20], "dw5": [1, 1],
             "dw5_lo": [0, 0], "dw5_hi": [2, 2]}]
    out = parts(hero(core_builds=thin))["quick"]
    assert "Not enough games for a full core build yet" in out and "Late: pick one" not in out


def test_sub_page_header_names_the_page_and_links_the_quick_guide():
    head = card.render_parts(FakeStats(hero()), "1", "all", "skills/", "2026-12-08")["head"]
    assert "<h1>Juggernaut skill build, all roles</h1>" in head
    assert "Patch 7.42a · Ancient 2+ · 1,000 games · Updated 2026-12-08" in head
    assert "Quick build: <b>" in head and "(~13 min avg)" in head and "games with this core order" in head
    assert 'See the quick guide' in head and "core order from" not in head


def test_dw_unit_is_percent_points():
    d = card.data
    assert d.dwp(1.84) == "+1.8%" and d.dwp(None) == "–" and d.dwp(-0.5) == "−0.5%"
    assert d.dw_range(0.9, 2.5) == "+0.9% to +2.5%" and d.dw_range(0.04, 4.2) == "+0.04% to +4.2%"
    assert ">+1.0%<" in d.dw_chip({"n": 500, "dw5": 1.0, "lo": 0.5, "hi": 1.5})


def test_dw_example_uses_the_chips_rounded_value():
    """The ΔW example under the quick build quotes the chip's number, never one 0.1 off (+3.85 shows as +3.9%)."""
    for v in (3.85, 3.849, 1.05, 0.25, 2.0):
        shown = data.dw_shown(v)
        assert data.dwp(shown) == data.dwp(v)
        assert f"{50 + shown:.1f}" == f"{50 + float(data.dwp(v)[1:-1]):.1f}"


def test_meta_line_hides_likely_on_wide_screens_only():
    out = card._range({"n": 7750, "dw5": 2.6, "lo": 2.2, "hi": 3.0}, "games")
    assert '<span class="hbq-likely">likely </span>+2.2% to +3.0% · 7,750 games' in out
    assert "likely" not in card._range({"n": 20, "dw5": 2.6, "lo": 2.2, "hi": 3.0}, "games")


def _alt_items():
    """bf/manta/abyss/bkb are path items; mkb/sb are late picks; magic_wand hurts, branches is thin, tango has no core buys."""
    base = block()["items"]
    os_ = {"bf": {"1": 90.0}, "manta": {"2": 80.0}, "abyss": {"3": 70.0}, "mkb": {"2": 60.0}, "sb": {"2": 50.0}}
    for r in base:
        r["order_share"] = os_.get(r["key"], {})
    return base + [
        {"key": "bkb", "n": 700, "avg_min": 21.0, "dw5": 1.0, "lo": 0.5, "hi": 1.5, "order_share": {"2": 90.0}},
        {"key": "magic_wand", "n": 400, "avg_min": 19.0, "dw5": -1.6, "lo": -2.4, "hi": -0.8, "order_share": {"2": 40.0, "3": 10.0}},
        {"key": "branches", "n": 30, "avg_min": 22.0, "dw5": 4.4, "lo": -3.0, "hi": 11.0, "order_share": {"1": 90.0}},
        {"key": "tango", "n": 900, "avg_min": 1.0, "dw5": 0.1, "lo": 0.0, "hi": 0.2, "order_share": {}},
        {"key": "power_treads", "n": 500, "avg_min": 9.0, "dw5": 0.4, "lo": 0.1, "hi": 0.7, "order_share": {"1": 20.0}},
    ]


def test_slot_alts_skip_shown_items_and_keep_bad_or_thin_ones():
    b = block(items=_alt_items())
    got = [r["key"] for r in card.slot_alts(b, 2, {"bf", "manta", "abyss", "bkb", "mkb", "sb"})]
    assert got == ["magic_wand"]                         # tango has no core buys; path + late items left out
    assert [r["key"] for r in card.slot_alts(b, 1, {"bf"})] == ["power_treads", "branches"]  # 500×20 > 30×90
    assert card.slot_alts(b, 4, set()) == []


def test_also_bought_here_shows_honest_states_once_each():
    out = parts(hero(items=_alt_items()))["quick"]
    best = out.split('id="hbp-1-all-best"')[1].split('id="hbp-1-all-most"')[0]
    assert best.count('class="hbq-alt"') >= 2 and "Also bought here" in best
    alts = "".join(re.findall(r'<div class="hbq-alt">.*?</ul></div>', best, re.S))
    assert "Clearly hurts" in alts and "v-hurts" in alts      # a bad runner-up says so, in the hurts colour
    assert "Too few games" in alts                           # a thin one too
    assert "~19 min avg · 400 buys" in alts
    names = re.findall(r'class="hbq-name">([^<]+)<', alts)
    assert len(names) == len(set(names))                     # no item twice on the strip
    assert not {"Bf", "Bkb", "Abyss", "Mkb", "Sb"} & set(names)


def test_start_shows_the_next_starts_with_games_and_win():
    sets = [{"items": ["tango", "branches"], "n": 400, "wr": 51.0},
            {"items": ["tango", "magic_wand"], "n": 250, "wr": 49.5},
            {"items": ["branches"], "n": 90, "wr": 55.0},
            {"items": ["magic_wand"], "n": 10, "wr": 40.0}]
    out = parts(hero(starting_items={"sets": sets}))["quick"]
    start = out.split('hbq-start')[1].split("</li></ul></div></li>")[0]
    assert "Other starts" in start and "250 games · 49.5% win" in start and "90 games · 55.0% win" in start
    assert "10 games" not in start


def test_dw_example_sits_in_each_panel_and_quotes_that_panels_chip():
    paths = [{"path": ["bf", "manta", "abyss"], "n": 900, "wr": 50.0, "avg_min": [13, 20, 28], "dw5": [3.0, 0.1, 0.1],
              "dw5_lo": [2.0, 0, 0], "dw5_hi": [4.0, 1, 1]},
             {"path": ["bf", "bkb", "abyss"], "n": 850, "wr": 55.0, "avg_min": [13, 21, 29], "dw5": [3.94, 3.0, 2.0],
              "dw5_lo": [2.0, 2.0, 1.0], "dw5_hi": [5.0, 4.0, 3.0]}]
    both = parts(hero(core_builds=paths))
    out, top = both["quick"], both["answer"]
    assert out.count('class="hbq-dw"') == 2
    for pid in ("best", "most"):
        panel = out.split(f'id="hbp-1-all-{pid}"')[1].split('<div id="hbp-1-all-')[0].split("</section>")[0]
        m = re.search(r'Example: (\w+) shows <b class="num">([^<]+)</b>.*?about <b class="num">([^<]+)</b>', panel)
        assert m, pid
        name, val, res = m.groups()
        # the best order's chips are in the rail above; the other order's are in its own panel
        where, cls = (top, "r-n") if pid == "best" else (panel, "hbq-name")
        chips = re.findall(rf'{cls}">{name}</span></a>.*?<b class="num">([^<]+)</b>', where)
        assert val == chips[0] and res == f"{50 + float(val[1:-1]):.1f}%"
    assert "+3.9%" in out.split('id="hbp-1-all-most"')[0] and "+3.0%" in out.split('id="hbp-1-all-most"')[1]


def test_page_without_role_tabs_still_names_itself():
    head = card.render_parts(FakeStats(hero()), "1", "all", None, "2026-12-08", title="matchups")["head"]
    assert "<h1>Juggernaut matchups</h1>" in head


# --- thin roles (all-roles option B) ---------------------------------------------
def thin_stats(h=None, index_pos=None):
    s = FakeStats(h or hero())
    s.index = {"heroes": [{"id": "1", "positions": index_pos or {"1": 850, "3": 1000, "4": 0, "5": 65}}]}
    return s


def test_missing_role_gets_a_muted_tab_and_zero_game_roles_get_none():
    s = thin_stats()
    assert data.missing_roles(s, "1", s.hero("1")) == [("5", 65)]
    head = card.render_parts(s, "1", "1", "")["head"]
    assert 'class="hbpos-thin" href="/heroes/juggernaut/pos-5/"' in head and "Hard support · 65 games" in head
    assert "pos-4" not in head  # 0 games: no tab
    sub = card.render_parts(s, "1", "1", "items/")["head"]
    assert 'href="/heroes/juggernaut/pos-5/"' in sub and "pos-5/items/" not in sub  # no sub-pages for it


def test_thin_role_page_says_whose_numbers_it_shows():
    s = thin_stats()
    out = card.render_thin(s, "1", "5", 65, "2026-12-08", {"bf", "bkb"})
    assert "Hard support · Patch 7.42a · Ancient 2+ · 65 games" in out["head"]  # the role's own count, not all roles'
    assert "Few games in this role: numbers are rough." in out["head"] and "65 games as hard support" in out["head"]
    assert 'href="/heroes/juggernaut/pos-5/" aria-current="page">Hard support · 65 games' in out["head"]
    assert "All roles combined: not specific to pos 5 (hard support)" in out["quick"]
    assert 'href="/items/bf/?from=juggernaut/all"' in out["quick"]  # item links come back to the all-roles page
    assert out["all_href"] == "/heroes/juggernaut/all/"


def test_exported_thin_role_never_names_an_order():
    """Option A (a lower export threshold) lands here: thin styling, one banner, no path from Too-few-games steps."""
    h = hero()
    h["positions"]["3"] = block(share=10.0, games=120)
    s = thin_stats(h)
    parts = card.render_parts(s, "1", "3", "")
    assert "Few games in this role: numbers are rough." in parts["head"] and "Early data" not in parts["head"]
    assert 'class="hbpos-thin" href="/heroes/juggernaut/pos-3/" aria-current="page"' in parts["head"]
    assert "Not enough games for a build yet. Most bought core items so far:" in parts["quick"]
    assert "Best-supported path" not in parts["quick"] and "Late: pick one" not in parts["quick"]
    assert "800 buys" in parts["quick"]  # most bought items with counts


def test_home_preview_keeps_the_rail_and_the_caveats():
    h = hero()
    out = card.preview(FakeStats(h), h["positions"]["all"], "all", "juggernaut")
    assert "rail" in out and "Games, this order" in out and "7.42a" in out and "Confidence" in out


def test_home_preview_is_empty_without_an_order_to_show():
    h = hero()
    assert card.preview(FakeStats(h), block(core_builds=[]), "all", "juggernaut") == ""
    thin = [dict(c, n=data.SHOWN - 1) for c in block()["core_builds"]]
    assert card.preview(FakeStats(h), block(core_builds=thin), "all", "juggernaut") == ""


def _said(behind, even, ahead):
    rows = [{"state": s, "n": 200, "dw5": v, "lo": v - 0.4, "hi": v + 0.4}
            for s, v in (("behind", behind), ("even", even), ("ahead", ahead))]
    return card._states({"context": rows})


def test_adds_the_most_only_above_every_other_judged_state():
    assert "Adds the most when bought while behind." in _said(3.0, 1.0, 0.5)
    some = _said(2.2, 2.1, 0.5)  # behind clears ahead only
    assert "Adds the most" not in some and " top" not in some
    assert "Adds more behind than ahead." in some
    assert "Adds more when even than ahead." in _said(2.1, 2.2, 0.5)
    assert "The ranges overlap" in _said(2.2, 2.1, 2.0)


def _tagged(*rows):
    """rows: (key, buys, dw5, lo); the list shows the two most bought plus the best choice."""
    items = [{"key": k, "n": n, "avg_min": 9.0, "dw5": v, "lo": lo, "hi": v + 0.5} for k, n, v, lo in rows]
    return card._simple_list(FakeStats(hero()), {"items": items}, items, "early", "Early", 2, False).count("Best ΔW")


def test_best_tag_needs_a_clear_help_and_no_higher_shown_row():
    assert _tagged(("tango", 900, 1.0, 0.5), ("branches", 800, 0.4, 0.1)) == 1
    assert _tagged(("tango", 900, -0.7, -1.2), ("branches", 800, -0.9, -1.4)) == 0  # clearly hurts
    assert _tagged(("tango", 900, 0.2, -0.3), ("branches", 800, 0.1, -0.4)) == 0  # not sure yet
    # a shown row under the "best" share floor, with enough buys for a number, is higher
    assert _tagged(("tango", 9000, 3.9, 3.4), ("magic_wand", 8000, 1.0, 0.5)) == 1
    assert _tagged(("tango", 9000, 3.9, 3.4), ("branches", 150, 5.0, 4.5), ("magic_wand", 8000, 1.0, 0.5)) == 0
    # a higher number on a "too few games" row does not count
    assert _tagged(("tango", 900, 1.0, 0.5), ("branches", 90, 5.0, 4.5), ("magic_wand", 800, 0.4, 0.1)) == 1
