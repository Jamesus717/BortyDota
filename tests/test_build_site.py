"""Hero and item pages built from the tracked site.json: the 5-minute headline,
the 2nd/3rd core item tables and the timing curves."""

import json as _json
import re
import sys as _sys
from datetime import date
from pathlib import Path as _Path

import pytest

import build_site as bs

_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "web" / "scripts"))
import export_data as ed  # noqa: E402


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def hero_with_everything():
    """A hero with 2nd and 3rd item rows and a curve for their most bought first item."""
    for h in sorted(bs.S["heroes"], key=lambda h: -h["buys"]):
        rows = bs.order_rows("1", h["id"])
        main = max(rows, key=lambda r: r["n"])
        if bs.order_rows("2", h["id"]) and bs.order_rows("3", h["id"]) and f"{h['id']}:{main['key']}" in bs.BUILD["curves"]["hero_item"]:
            return h
    raise AssertionError("no hero has every block")


def test_hero_page_leads_with_5_minutes_and_shows_later_items_and_a_curve(out):
    h = hero_with_everything()
    bs.build_hero(h, {}, [h])
    page = (out / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")
    assert "In the 5 minutes after the buy it changes win chance by" in page
    assert "Counted until it's sold or the game ends" in page
    for anchor in ('id="first"', 'id="order-2"', 'id="order-3"', 'id="timing"'):
        assert anchor in page
    assert page.count('<svg class="curve"') >= 1 and f"On {h['name']}" in page
    assert page.count(">ΔW 5 min</th>") == 4                 # 1st (core and first-bought views), 2nd and 3rd item tables
    assert 'data-tools="hero-table-2"' in page and 'data-tools="hero-table-3"' in page


def test_item_page_has_the_order_summary_curve_and_folded_hero_tables(out, monkeypatch):
    monkeypatch.setattr(bs, "HB", None)  # the old-data sections, shown only when there is no 7.42a item file
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    first, later = bs.item_pages(heroes, "1"), {o: bs.item_pages(heroes, o) for o in ("2", "3")}
    key = "black_king_bar"
    overall = next(s for s in bs.S["overall"] if s["key"] == key)
    bs.build_item(key, first[key], overall, later)
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    assert "in the 5 minutes after the buy" in page
    assert ">Bought as</th>" in page
    assert all(f"{o} core item</span>" in page for o in ("1st", "2nd", "3rd"))
    assert '<svg class="curve"' in page and 'id="timing"' in page
    assert '<details class="more-table" id="order-2">' in page and '<details class="more-table" id="order-3">' in page


def test_item_page_falls_back_to_game_end_numbers_without_build_data(out, monkeypatch):
    monkeypatch.setattr(bs, "HB", None)  # old-data page; the 7.42a section is tested in test_herobuild_itempage
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    key = "black_king_bar"
    overall = next(s for s in bs.S["overall"] if s["key"] == key)
    bs.build_item(key, bs.item_pages(heroes).get(key, []), overall)
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    main = page.split('<main id="main">')[1].split("</main>")[0]  # the shell has the logo svg on every page
    assert "5 minutes" not in main and "<svg" not in main and ">ΔW</th>" in main


def test_svg_curve_scales_points_inside_the_box():
    points = [[11.6, 3.1, 1.3, 4.9, 225], [13.2, 2.0, 1.1, 3.0, 1066], [18.6, -0.6, -3.7, 2.4, 84]]
    svg = bs.svg_curve(points, "test")
    assert svg.startswith('<svg class="curve" viewBox="0 0 420 230"')
    coords = [tuple(map(float, xy.split(","))) for xy in re.search(r'polyline class="mean" points="([^"]+)"', svg)[1].split()]
    assert len(coords) == 3 and all(40 <= x <= 408 and 12 <= y <= 196 for x, y in coords)
    assert coords[0][1] < coords[2][1]                       # higher dW draws higher up
    assert svg.count("<circle") == 3 and 'class="helps"' in svg and 'class="unsure"' in svg
    assert 'class="zero"' in svg                             # the 0 line is always in range


def test_hero_page_toggles_between_core_items_and_first_item_bought(out):
    h = next(h for h in bs.S["heroes"] if h["slug"] == "nevermore")
    bs.build_hero(h, {}, [h])
    page = (out / "heroes" / "nevermore" / "index.html").read_text(encoding="utf-8")
    assert "data-view-toggle hidden" in page                    # shown by site.js, so no-JS pages show both views
    assert 'data-show="core" aria-pressed="true"' in page and 'data-show="first" aria-pressed="false"' in page
    assert 'data-view="core"' in page and 'data-view="first"' in page
    assert 'data-tools="hero-table-first"' in page and "2,000+ gold" in page
    core = page.split('data-view="core"')[1].split('data-view="first"')[0]
    old = page.split('data-view="first"')[1].split("</section>")[0]
    cheap = [f'{bs.e(it["name"])}</a>' for k, it in bs.S["items"].items() if bs.under_core_cost(k)]
    rows = [r for r in cheap if r in old]                        # table rows, not the note
    if not rows:
        pytest.skip("no item under the core cost on this hero's old table")
    assert all(r not in core for r in rows)                     # under the core cost: the rule drops them


def test_grade_follows_the_range_and_size():
    def s(dw, lo, hi, n=5000):
        return {"dw": dw, "lo": lo, "hi": hi, "n": n}
    assert bs.grade(s(2.0, 1.5, 2.5)) == "A"
    assert bs.grade(s(0.6, 0.2, 1.0)) == "B"
    assert bs.grade(s(0.1, -0.3, 0.5)) == "C"
    assert bs.grade(s(-0.5, -0.9, -0.1)) == "D"
    assert bs.grade(s(-2.0, -2.5, -1.5)) == "F"
    assert bs.grade(s(3.0, 2.0, 4.0, n=bs.MIN - 1)) == "?"


def test_item_page_has_a_report_card(out):
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    first, later = bs.item_pages(heroes, "1"), {o: bs.item_pages(heroes, o) for o in ("2", "3")}
    key = "black_king_bar"
    bs.build_item(key, first[key], next(s for s in bs.S["overall"] if s["key"] == key), later)
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    card = page.split('id="report-card"')[1].split("</section>")[0]
    assert "Report card" in card and "Any core slot" in card and "Best as" in card and "Strongest bin" in card
    assert re.search(r'class="grade g-[abcdfq]"><b>[ABCDF?]</b>', card)
    assert "Helps most" in card and "Hurts most" in card


def test_item_page_takes_one_answer_from_the_7_42a_file(out):
    if not bs.HB:
        pytest.skip("needs the 7.42a stats")
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    first, later = bs.item_pages(heroes, "1"), {o: bs.item_pages(heroes, o) for o in ("2", "3")}
    key = "black_king_bar"
    f = bs.HB.item_file(key)
    bs.build_item(key, first[key], next(s for s in bs.S["overall"] if s["key"] == key), later)
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    assert 'id="when"' in page and 'id="top-heroes"' not in page and 'id="orders"' not in page
    assert 'id="order-2"' not in page and 'Every buy, at any time in the game' in page
    solid = [r for r in bs.HB.item_heroes(key) if r["n"] >= bs.hb.SOLID and r.get("dw5") is not None]
    often = {r["hero"] for r in bs.hb.common_rows(solid)[0]}  # the list's own buy-rate filter
    top = next(p for p in bs.hero_pairs_now(key) if str(p[0]["id"]) in often)
    assert bs.HB.item_file(key)['heroes']['best'][0]['dw5'] == top[1]['dw']
    card = page.split('id="report-card"')[1].split("</section>")[0]
    assert f"{f['buys']:,} buys, range" in card
    facts = bs.card_facts(key)
    assert facts["grade"] == bs.grade({"n": f["buys"], "dw": f["dw5"], "lo": f["lo"], "hi": f["hi"]})


def _cheap(rows):
    """An item from rows that costs under the core rule (only in the old first-item view), from whichever data is loaded."""
    key = next((r["key"] for r in rows if bs.under_core_cost(r["key"])), None)
    if key is None:
        pytest.skip("no item under the core cost in this data")
    return key


def test_items_under_the_core_cost_keep_old_numbers_and_say_why(out):
    key = _cheap(bs.S["overall"])
    assert not bs.under_core_cost("black_king_bar")
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    bs.build_item(key, bs.item_pages(heroes).get(key, []), next(s for s in bs.S["overall"] if s["key"] == key),
                  None, not_core=True)
    page = (out / bs.item_url(key).strip("/") / "index.html").read_text(encoding="utf-8")
    assert 'id="not-core"' in page and "costs under 2,000 gold" in page
    assert 'id="report-card"' not in page and "Too few games on any one hero yet" not in page


def test_items_list_and_compare_use_the_item_pages_numbers(out):
    if not bs.HB:
        pytest.skip("needs the 7.42a stats")
    bs.build_items()
    page = (out / "items" / "index.html").read_text(encoding="utf-8")
    assert "data-view-toggle" not in page and 'class="gchip g-' in page
    f = bs.HB.item_file("soul_booster")
    row = next(r for r in page.split("<tr ")[1:] if "/items/soul-booster/" in r)
    assert f'data-n="{f["buys"]}"' in row and f'data-dw="{f["dw5"]}"' in row
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    facts = bs.icompare_facts(heroes)["soul_booster"]
    assert (facts["row"]["n"], facts["row"]["dw"]) == (f["buys"], f["dw5"])


def test_items_list_toggles_between_core_items_and_first_item_bought(out, monkeypatch):
    monkeypatch.setattr(bs, "HB", None)  # the older export's two views, shown only without the 7.42a items
    bs.build_items()
    page = (out / "items" / "index.html").read_text(encoding="utf-8")
    assert "data-view-toggle hidden" in page
    assert 'data-tools="items-table"' in page and 'data-tools="items-table-first"' in page
    core = page.split('data-view="core"')[1].split('data-view="first"')[0]
    old = page.split('data-view="first"')[1].split("</section>")[0]
    first = bs.BUILD["first_item"]["overall"]
    row = f'{bs.e(bs.S["items"][_cheap(first)]["name"])}</a>'
    assert row in old and row not in core                       # under 2,000 gold: only in the old view
    assert core.count("<tr ") == len(bs.order_rows("1"))        # ranked as the 1st core item, 5 minutes
    assert ">ΔW 5 min</th>" in core and ">ΔW 5 min</th>" in old
    assert "gchip" not in core and "gchip" not in old           # a letter for another slot read as a contradiction


def test_grade_cut_offs_come_from_config(tmp_path):
    cfg = tmp_path / "core_items.json"
    cfg.write_text('{"min_cost": 2000, "grades": {"a_min_dw": 0.5, "f_max_dw": -0.4, "min_buys": 10}}', encoding="utf-8")
    cut = bs.grade_cutoffs(cfg)
    assert cut == {"a_min_dw": 0.5, "f_max_dw": -0.4, "min_buys": 10}
    s = {"dw": 0.6, "lo": 0.2, "hi": 1.0, "n": max(50, bs.MIN)}
    assert bs.grade(s) == "B" and bs.grade(s, cut) == "A"        # same item, looser A
    assert bs.grade({"dw": -0.5, "lo": -0.9, "hi": -0.1, "n": 50}, cut) == "F"
    assert bs.grade({**s, "n": 9}, cut) == "?"
    cfg.write_text('{"min_cost": 2000}', encoding="utf-8")       # no grades block: the defaults
    assert bs.grade_cutoffs(cfg) == {"a_min_dw": 1.5, "f_max_dw": -1.5, "min_buys": bs.MIN}
    cfg.write_text('{"grades": {"a_min_dw": -1}}', encoding="utf-8")
    with pytest.raises(SystemExit):
        bs.grade_cutoffs(cfg)


def test_repo_config_grades_match_the_doc():
    cut = bs.grade_cutoffs()
    doc = (bs.ROOT / "docs" / "report-card-grades.md").read_text(encoding="utf-8")
    assert f'"a_min_dw": {cut["a_min_dw"]}' in doc and f'"f_max_dw": {cut["f_max_dw"]}' in doc


def test_how_it_works_explains_grades_with_live_cut_offs(out):
    bs.build_how()
    page = (out / "how-it-works" / "index.html").read_text(encoding="utf-8")
    assert 'id="grades"' in page and f"at least {bs.signed(bs.GRADE_CUT['a_min_dw'])} points" in page


def test_item_page_has_a_share_image_and_link_preview(out, monkeypatch):
    monkeypatch.setattr(bs, "HB", None)  # old-data page; the 7.42a section is tested in test_herobuild_itempage
    if not bs.share_card.available(bs.FONTS):
        pytest.skip("needs Pillow and web/node_modules fonts")
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    first, later = bs.item_pages(heroes, "1"), {o: bs.item_pages(heroes, o) for o in ("2", "3")}
    key = "black_king_bar"
    bs.build_item(key, first[key], next(s for s in bs.S["overall"] if s["key"] == key), later)
    folder = out / "items" / "black-king-bar"
    png = (folder / "report-card.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(png[16:20], "big") == 1200 and int.from_bytes(png[20:24], "big") == 630
    page = (folder / "index.html").read_text(encoding="utf-8")
    g = bs.card_facts(key)["grade"]
    assert f'<meta property="og:image" content="{bs.BASE}/items/black-king-bar/report-card.png">' in page
    assert 'content="summary_large_image"' in page and f'content="Report card {g} (' in page
    assert 'href="/items/black-king-bar/report-card.png" download=' in page


def test_no_share_image_without_pillow(out, monkeypatch):
    monkeypatch.setattr(bs.share_card, "available", lambda fonts: False)
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    first, later = bs.item_pages(heroes, "1"), {o: bs.item_pages(heroes, o) for o in ("2", "3")}
    key = "black_king_bar"
    bs.build_item(key, first[key], next(s for s in bs.S["overall"] if s["key"] == key), later)
    folder = out / "items" / "black-king-bar"
    page = (folder / "index.html").read_text(encoding="utf-8")
    assert not (folder / "report-card.png").exists()
    assert "og:image" not in page and 'content="summary"' in page and 'id="report-card"' in page


def test_timing_share_card_renders_a_1200x630_png(tmp_path):
    import share_card
    if not share_card.available(bs.FONTS):
        pytest.skip("needs Pillow and web/node_modules fonts")
    facts = {"name": "Keeper of the Light", "item": "Aghanim's Scepter", "when": "around 24 min", "dw": "+2.1%",
             "n": 1234, "all_roles": True}
    png = share_card.render_timing(facts, "Patch 7.42a", "BortyDota", bs.FONTS, tmp_path / "c.png").read_bytes()
    assert int.from_bytes(png[16:20], "big") == 1200 and int.from_bytes(png[20:24], "big") == 630


def test_share_card_signs_use_a_real_minus_and_keep_hyphens():
    import share_card
    assert share_card.signed(-1.26) == "−1.3" and share_card.signed(-0.04) == "0.0" and share_card.signed(2) == "+2.0"


def test_how_dw_works_page_builds_with_live_numbers(out):
    bs.build_method()
    page = (out / "how-dw-works" / "index.html").read_text(encoding="utf-8")
    assert "<h1 class=\"page-title\">How ΔW works</h1>" in page
    for anchor in ('id="what"', 'id="sizes"', 'id="core"', 'id="grades-cut"'):
        assert anchor in page
    cut = bs.grade_cutoffs()
    assert f"ΔW is {bs.signed(cut['a_min_dw'])}% or more" in page and f"ΔW is {bs.signed(cut['f_max_dw'])}% or less" in page
    assert f"Fewer than {cut['min_buys']:,} buys" in page
    assert f"{bs.BUILD['rule']['min_cost']:,} gold or more" in page
    big, _ = bs.method_examples()
    assert f"{big['n']:,} buys" in page


def test_how_dw_works_follows_changed_grade_cut_offs(out, monkeypatch):
    monkeypatch.setattr(bs, "GRADE_CUT", {"a_min_dw": 2.5, "f_max_dw": -0.5, "min_buys": 400})
    bs.build_method()
    page = (out / "how-dw-works" / "index.html").read_text(encoding="utf-8")
    assert "ΔW is +2.5% or more" in page and "ΔW is −0.5% or less" in page and "Fewer than 400 buys" in page


def test_every_page_footer_links_to_how_dw_works(out):
    bs.page("/x/", "t", "d", "<p>body</p>")
    footer = (out / "x" / "index.html").read_text(encoding="utf-8").split("<footer>", 1)[1]
    assert '<a href="/how-dw-works/">How ΔW works</a>' in footer


def test_full_site_build_has_the_method_page_in_every_footer_and_the_sitemap(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    bs.main()
    assert (tmp_path / "how-dw-works" / "index.html").exists()
    pages = list(tmp_path.rglob("*.html"))
    assert len(pages) > 100
    missing = [p for p in pages if "embed" not in p.parts and '<a href="/how-dw-works/">How ΔW works</a>' not in p.read_text(encoding="utf-8").split("<footer>", 1)[-1]]
    assert not missing
    assert "/how-dw-works/</loc>" in (tmp_path / "sitemap.xml").read_text(encoding="utf-8")


def test_how_dw_works_shows_a_big_and_a_small_sample_side_by_side(out):
    big, small = bs.method_examples()
    assert small and small["n"] < big["n"] and small["n"] >= bs.MIN
    bs.build_method()
    page = (out / "how-dw-works" / "index.html").read_text(encoding="utf-8")
    assert bs.span(small['lo'], small['hi']) in page


# --- data freshness: patch, date range and match count on every page, stale notice ---



def stats(**data):
    return {"generated": "2026-10-22T02:42:39+00:00", "scope": {"patch": "7.41", "rank": "Ancient 2+"},
            "totals": {"matches": 20044}, **({"data": data} if data else {})}


def test_export_window_has_patches_and_dates_only():
    rows = [{"match_start_time": "1791911067", "patch": "60"}, {"match_start_time": "1792000000", "patch": "59"},
            {"match_start_time": "", "patch": ""}]
    w = ed.data_window(rows, [{"id": 59, "name": "7.40"}, {"id": 60, "name": "7.41"}])
    assert w == {"patches": ["7.40", "7.41"], "first_match": "2026-10-13", "last_match": "2026-10-14"}


def test_tracked_site_json_has_the_window():
    d = bs.S["data"]
    assert d["patches"] and d["first_match"] <= d["last_match"]


def test_scope_bar_shows_patch_dates_and_match_count():
    bar = bs.scope_bar(stats(patches=["7.40", "7.41"], first_match="2026-10-13", last_match="2026-10-17"),
                       today=date(2026, 10, 18))
    assert "Patches <b>7.40 and 7.41</b>" in bar
    assert "13 Oct 2026 to 17 Oct 2026" in bar and "20,044" in bar
    assert "days old" not in bar


def test_scope_bar_falls_back_without_a_data_block():
    bar = bs.scope_bar(stats(), today=date(2026, 10, 23))
    assert "Patch <b>7.41</b>" in bar and "22 Oct 2026" in bar


def test_stale_notice_after_the_threshold_only():
    s = stats(patches=["7.41"], first_match="2026-10-13", last_match="2026-10-17")
    assert "The data is 14 days old" not in bs.scope_bar(s, today=date(2026, 10, 31), threshold=14)
    assert "The data is 15 days old" in bs.scope_bar(s, today=date(2026, 11, 1), threshold=14)
    assert "days old" not in bs.scope_bar(s, today=date(2026, 11, 1), threshold=30)


def test_threshold_comes_from_config(tmp_path):
    f = tmp_path / "freshness.json"
    f.write_text(_json.dumps({"stale_after_days": 3}))
    assert bs.stale_days(f) == 3
    assert bs.stale_days(tmp_path / "missing.json") == 14
    assert bs.stale_days() == 14   # shipped default


def test_every_built_page_has_the_scope_bar(out):
    bs.build_how()
    page = (out / "how-it-works" / "index.html").read_text(encoding="utf-8")
    assert "Games from" in page and "ranked games" in page


# --- hero share cards (B14) ---------------------------------------------------

def _fake_render(calls):
    def render(facts, scope, site, fonts, target):
        calls.append(target.name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return target
    return render


@pytest.fixture
def fake_cards(out, monkeypatch, tmp_path):
    """Share cards on, but drawn by a stub, so the tests need neither Pillow nor the fonts."""
    calls = []
    monkeypatch.setattr(bs, "SHARE_IMAGES", True)
    monkeypatch.setattr(bs, "CARD_CACHE", tmp_path / "cache")
    monkeypatch.setattr(bs.share_card, "available", lambda fonts: True)
    monkeypatch.setattr(bs.share_card, "render_hero", _fake_render(calls))
    monkeypatch.setattr(bs.share_card, "render", _fake_render(calls))
    monkeypatch.setattr(bs.share_card, "render_timing", _fake_render(calls))
    return calls


def _build_hero(h):
    bs.build_hero(h, {}, [x for x in bs.S["heroes"] if x["id"] != h["id"] and bs.S["by_hero"].get(x["id"])][:3])
    return (bs.OUT / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")


def test_hero_page_has_open_graph_and_twitter_tags(fake_cards):
    h = hero_with_everything()
    page = _build_hero(h)
    png = f"{bs.BASE}/heroes/{h['slug']}/share-card.png"
    for tag in (f'<meta property="og:image" content="{png}">', f'<meta name="twitter:image" content="{png}">',
                '<meta name="twitter:card" content="summary_large_image">', '<meta property="og:title"',
                '<meta name="twitter:title"', '<meta name="twitter:description"', '<meta property="og:image:width" content="1200">'):
        assert tag in page
    assert (bs.OUT / "heroes" / h["slug"] / "share-card.png").exists()


def test_hero_card_facts_are_only_the_page_headline(fake_cards, monkeypatch):
    seen = []
    monkeypatch.setattr(bs.share_card, "cached", lambda kind, facts, *a: seen.append(facts) or None)
    _build_hero(hero_with_everything())
    assert set(seen[0]) == {"name", "item", "dw", "label", "n", "best"}


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
def test_timing_pages_name_a_card_that_exists_and_titles_are_unique(fake_cards, monkeypatch):
    seen = {}
    monkeypatch.setattr(bs, "page", lambda path, title, desc, body, **kw: seen.update({path: (title, desc, kw.get("image", ""))}))
    mods = bs.hb_modules()
    for h in [h for h in bs.S["heroes"] if bs.HB.hero(h["id"])][:8]:
        bs.build_hero_v2(h, [h], mods)
    timings = {p: v for p, v in seen.items() if p.endswith("/timing/")}
    titles = [t for t, _d, _i in timings.values()]
    assert len(set(titles)) == len(titles)
    assert all(len(t) <= 60 and "Dota 2 item timings" in t for t in titles)
    carded = {p: v for p, v in timings.items() if v[2]}
    assert carded
    for path, (_title, desc, image) in carded.items():
        assert image == path + "share-card.png" and (bs.OUT / image.lstrip("/")).exists()
        assert "win chance added" in desc


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
def test_timing_page_without_a_clear_minute_keeps_the_usual_card(fake_cards, monkeypatch):
    seen = {}
    monkeypatch.setattr(bs, "page", lambda path, title, desc, body, **kw: seen.update({path: (desc, kw.get("image", ""))}))
    mods = bs.hb_modules()
    monkeypatch.setattr(mods["timing"], "strongest", lambda *a: None)
    h = next(h for h in bs.S["heroes"] if bs.HB.hero(h["id"]))
    bs.build_hero_v2(h, [h], mods)
    desc, image = seen[f"/heroes/{h['slug']}/timing/"]
    assert not image and "bought" in desc and "win chance added:" not in desc.lower()
    assert not (bs.OUT / "heroes" / h["slug"] / "timing" / "share-card.png").exists()


def test_unchanged_cards_are_not_redrawn(fake_cards):
    h = hero_with_everything()
    _build_hero(h)
    assert fake_cards == ["share-card.png"]
    _build_hero(h)  # same facts: copied from the cache
    assert fake_cards == ["share-card.png"]
    assert (bs.OUT / "heroes" / h["slug"] / "share-card.png").exists()


def test_a_changed_card_is_redrawn(fake_cards, monkeypatch):
    h = hero_with_everything()
    _build_hero(h)
    monkeypatch.setitem(bs.S["scope"], "patch", "9.99")
    _build_hero(h)
    assert len(fake_cards) == 2


def test_card_hash_follows_facts_and_scope():
    import share_card
    a = share_card.card_hash("hero", {"dw": 1.0}, "s", "n")
    assert a == share_card.card_hash("hero", {"dw": 1.0}, "s", "n")
    assert a != share_card.card_hash("hero", {"dw": 1.1}, "s", "n")
    assert a != share_card.card_hash("item", {"dw": 1.0}, "s", "n")


def test_hero_page_falls_back_to_a_text_preview_without_cards(out, monkeypatch):
    monkeypatch.setattr(bs.share_card, "available", lambda fonts: False)
    h = hero_with_everything()
    page = _build_hero(h)
    assert "og:image" not in page and 'content="summary"' in page and '<meta property="og:title"' in page


def test_hero_share_card_renders_a_1200x630_png(tmp_path):
    import share_card
    if not share_card.available(bs.FONTS):
        pytest.skip("needs Pillow and web/node_modules fonts")
    facts = {"name": "Anti-Mage", "item": "Battle Fury", "dw": 1.3, "label": "Clearly helps", "n": 1234,
             "best": ("Manta Style", 2.1)}
    out_png = share_card.render_hero(facts, "Patch 7.39 · Ranked · 1,000 games", "DotaWPA", bs.FONTS, tmp_path / "c.png")
    png = out_png.read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(png[16:20], "big") == 1200 and int.from_bytes(png[20:24], "big") == 630


def test_the_two_explainer_pages_point_at_each_other_near_the_top(out):
    bs.build_how()
    bs.build_method()
    how = (out / "how-it-works" / "index.html").read_text(encoding="utf-8").split("<footer>", 1)[0]
    dw = (out / "how-dw-works" / "index.html").read_text(encoding="utf-8").split("<footer>", 1)[0]
    assert 'see <a href="/how-dw-works/">How ΔW works</a>' in how.split("</h1>", 1)[1][:600]
    assert 'see <a href="/how-it-works/">How it works</a>' in dw.split("</h1>", 1)[1][:600]


def matchup_fixture(monkeypatch, hero):
    """Hero overall 50%; Axe is a clear counter, Bane clearly good, Clinkz inside the noise, Dazzle too thin."""
    ids = {x["name"]: x["id"] for x in bs.S["heroes"]}
    names = ["Axe", "Bane", "Clinkz", "Dazzle"]
    ids = {n: ids[n] for n in names if n in ids}
    assert len(ids) == 4, "fixture heroes missing from site.json"
    vs = {ids["Axe"]: [400, 40.0, 35.0, 45.0], ids["Bane"]: [400, 60.0, 55.0, 65.0],
          ids["Clinkz"]: [150, 52.0, 44.0, 60.0], ids["Dazzle"]: [bs.MIN - 1, 80.0, 70.0, 90.0]}
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {hero["id"]: {"all": [1000, 50.0], "vs": vs}}})
    return ids


def test_hero_page_lists_best_and_worst_matchups_with_verdicts_and_sizes(out, monkeypatch):
    h = hero_with_everything()
    ids = matchup_fixture(monkeypatch, h)
    rows = {r["enemy"]["name"]: r for r in bs.matchup_rows(h["id"])}
    assert set(rows) == {"Axe", "Bane", "Clinkz"}             # under MIN games is never shown
    assert [rows[n]["v"] for n in ("Axe", "Bane", "Clinkz")] == ["hurts", "helps", "unsure"]
    assert rows["Axe"]["edge"] == -10.0 and rows["Bane"]["edge"] == 10.0
    bs.build_hero(h, {}, [h])
    page = (out / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")
    assert 'id="matchups"' in page and 'href="#matchups"' in page
    assert "Best against" in page and "Worst against" in page
    section = page[page.index('id="matchups"'):]
    assert section.index("Bane") < section.index("Clinkz") and section.index("Axe") > section.index("Worst against")
    assert "Clearly bad" in section and "Clearly good" in section and "Not sure yet" in section
    assert "Dazzle" not in section and ids["Dazzle"]
    assert ">400<" in section and "overall" in section
    # phone cards label the count "games" (not "buys"), and all three tables share the "mu" column widths
    assert section.count('<div class="table-wrap games"><table class="mu">') == 3


def test_no_hero_lists_an_unsure_enemy_as_best_or_worst(monkeypatch):
    """Every hero: Best / Worst hold clear rows only, and each enemy in the top lists stays on the page exactly once."""
    ids = [h["id"] for h in bs.S["heroes"]]
    # (win rate, low, high) around a 50% base: clearly good, clearly bad and unsure both ways. Every third hero has no clear row.
    kinds = [(60.0, 55.0, 65.0), (40.0, 35.0, 45.0), (58.0, 48.0, 68.0), (42.0, 32.0, 52.0)]
    fake = {hid: {"all": [1000, 50.0], "vs": {eid: [400, *kinds[(k if i % 3 else 2 + k % 2) % 4]]
                                              for k, eid in enumerate(x for x in ids if x != hid)}}
            for i, hid in enumerate(ids)}
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": fake})
    for h in bs.S["heroes"]:
        rows = bs.matchup_rows(h["id"])
        html = bs.matchups_body(h)
        ranked, _, close = html.partition('<details class="xp">')
        assert 'class="unsure"' not in ranked, h["slug"]
        assert "<details open" not in html and "<tbody></tbody>" not in html
        shown = re.findall(r'<a class="name" href="/heroes/([^/"]+)/">', ranked + close.partition("</details>")[0])
        before = sorted((r for r in rows if r["edge"] > 0), key=lambda r: -r["edge"])[:bs.MATCHUP_ROWS]
        before += sorted((r for r in rows if r["edge"] < 0), key=lambda r: r["edge"])[:bs.MATCHUP_ROWS]
        assert len(shown) == len(set(shown)), h["slug"]
        assert {r["enemy"]["slug"] for r in before} <= set(shown), h["slug"]


def test_hero_page_says_so_when_no_matchup_has_enough_games(out, monkeypatch):
    h = hero_with_everything()
    monkeypatch.setattr(bs, "MATCHUPS", {"hero": {}})
    bs.build_hero(h, {}, [h])
    page = (out / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")
    assert "Not enough games against any single enemy hero yet" in page


def test_hero_page_has_no_matchups_block_without_the_data_file(out, monkeypatch):
    h = hero_with_everything()
    monkeypatch.setattr(bs, "MATCHUPS", {})
    bs.build_hero(h, {}, [h])
    assert "matchups" not in (out / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")


def test_tracked_matchups_file_builds_into_hero_pages(out):
    """Real data: every hero page builds, and heroes with a matchup list get it."""
    assert bs.MATCHUPS, "web/public/stats/matchups.json is missing"
    with_rows = [h for h in bs.S["heroes"] if bs.matchup_rows(h["id"])]
    assert with_rows
    h = with_rows[0]
    bs.build_hero(h, {}, [h])
    assert 'id="matchups"' in (out / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")


def _fake_build(monkeypatch, by_hero):
    monkeypatch.setattr(bs, "BUILD", {"order": {o: {"by_hero": by_hero.get(o, {}), "overall": []} for o in ("1", "2", "3")}})


def _r(n, dw, half=2.0, wr=55.0):
    return {"key": "x", "dw": dw, "lo": dw - half, "hi": dw + half, "wr": wr, "w0": 50.0, "n": n, "matches": n}


def test_pool_item_heroes_pools_slots_and_applies_min_games(monkeypatch):
    m = bs.MIN
    _fake_build(monkeypatch, {
        "1": {"1": [_r(m, 4.0)], "2": [_r(m - 1, 9.0)]},          # hero 2 stays under min
        "2": {"1": [_r(m, 2.0)], "3": [_r(m, 1.0)]},
    })
    rows = {r["hero"]: r for r in bs.pool_item_heroes("x")}
    assert set(rows) == {"1", "3"}
    assert rows["1"]["n"] == 2 * m and rows["1"]["dw"] == pytest.approx(3.0)
    # pooled range is tighter than one slot's range
    assert rows["1"]["hi"] - rows["1"]["lo"] < 4.0
    assert 0 <= rows["1"]["wlo"] < 55.0 < rows["1"]["whi"] <= 100
    other = bs.pool_item_heroes("nothing")
    assert other == []


def test_pool_item_heroes_skips_heroes_without_a_range(monkeypatch):
    bad = _r(bs.MIN, 1.0)
    bad["lo"] = None
    _fake_build(monkeypatch, {"1": {"1": [bad]}})
    assert bs.pool_item_heroes("x") == []


def test_split_top_bottom_never_repeats_a_hero():
    rows = [{"hero": str(i), "dw": 10 - i} for i in range(7)]
    top, bottom = bs.split_top_bottom(rows)
    assert [r["hero"] for r in top] == ["0", "1", "2", "3", "4"]
    assert [r["hero"] for r in bottom] == ["6", "5"]
    assert bs.split_top_bottom([]) == ([], [])


def test_item_page_lists_top_and_bottom_heroes_without_js_or_raw_data(out, monkeypatch):
    monkeypatch.setattr(bs, "HB", None)  # old-data section
    key = next(k for k in bs.S["items"] if bs.pool_item_heroes(k) and bs.any_row(k))
    rows = [(h, s) for h in bs.S["heroes"] for s in bs.order_rows("1", h["id"]) if s["key"] == key]
    later = {o: bs.item_pages(bs.S["heroes"], o) for o in ("2", "3")}
    bs.build_item(key, rows, bs.any_row(key), later)
    page = (out / "items" / key.replace("_", "-") / "index.html").read_text(encoding="utf-8")
    assert 'id="top-heroes"' in page and "Biggest win chance added" in page
    section = page.split('id="top-heroes"')[1].split("</section>")[0]
    assert "<script" not in section and "match_id" not in section
    best_worst = section.split("<details")[0]   # the "Too close to call" group is not one of the two lists
    assert best_worst.count("<tbody>") <= 2 and best_worst.count("<tr><th scope=\"row\"") <= 2 * bs.HERO_LIST
    assert "Not sure yet" not in best_worst


def test_item_heroes_section_says_not_sure_yet_when_no_hero_has_enough_buys(monkeypatch):
    _fake_build(monkeypatch, {"1": {"1": [_r(bs.MIN - 1, 4.0)]}})
    html = bs.item_heroes_section("x")
    assert "Not sure yet" in html and "<table" not in html


def test_item_heroes_section_flags_ranges_that_cross_zero(monkeypatch):
    _fake_build(monkeypatch, {"1": {"1": [_r(bs.MIN, 1.0, half=3.0)]}})
    monkeypatch.setattr(bs, "S", {**bs.S, "heroes": [{"id": "1", "slug": "h", "name": "H"}]})
    assert "Not sure yet" in bs.item_heroes_section("x")


def test_new_items_get_a_page_badge_and_sample_note(tmp_path, monkeypatch):
    """New 7.42 items aren't in the old-shape data: they get a page from the v1.2 export, with the sample note."""
    if not bs.HB:
        pytest.skip("no 7.42a stats")
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "new_sample", lambda: {"matches": 400, "note": "Sample note."})
    row = {"key": "blink", "buys": 50, "matches": 40, "is_new": True}
    monkeypatch.setattr(bs.HB, "item_file", lambda k: {"buys": 50, "matches": 40})
    path = bs.build_new_item(row)
    out = (tmp_path / path.strip("/") / "index.html").read_text(encoding="utf-8")
    assert "New in 7.42" in out and "Sample note." in out
    assert "Bought in 40 of the 400 games where we can see its buys (10%), 50 buys in all." in out


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
def test_hero_v2_is_split_into_section_pages_with_a_nav(out):
    """Borty 2026-11-27: one page per section (Build, Items, Skills, When to buy, Matchups), a section nav,
    yellow-edged blocks with a 'what this shows' line, and cross-page links instead of #anchors."""
    mods = bs.hb_modules()
    h = next(h for h in sorted(bs.S["heroes"], key=lambda h: -h["buys"]) if bs.HB.hero(h["id"]))
    paths = bs.build_hero_v2(h, [h], mods)
    base = f"/heroes/{h['slug']}/"
    for sub in ("", "items/", "timing/"):
        assert base + sub in paths
    if bs.MATCHUPS:
        assert base + "matchups/" in paths
    over = (out / "heroes" / h["slug"] / "index.html").read_text(encoding="utf-8")
    assert 'class="hbnav"' in over and 'aria-current="page"' in over
    assert over.count('class="hbblock') >= 2 and 'class="hbwhat"' in over
    assert 'href="#timing-' not in over and 'href="#items"' not in over  # those live on other pages now
    items = (out / "heroes" / h["slug"] / "items" / "index.html").read_text(encoding="utf-8")
    assert 'id="paths"' in items and 'class="hbnav-sub"' in items
    assert f'<link rel="canonical" href="{bs.BASE}{base}items/">' in items or f"{bs.BASE}{base}items/" in items


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
def test_item_tier_list_has_s_to_d_and_a_maker(out):
    """Borty 2026-11-27: S tier above A, a Tier List page in the nav, and a share-by-link maker."""
    assert bs.build_item_tier_list() == ["/tier-list/"]
    html = (out / "tier-list" / "index.html").read_text(encoding="utf-8")
    for t in "SABCD":
        assert f'class="tl-row tl-{t}"' in html
    assert re.search(r'href="/tier-list/"[^>]*>Tier List</a>', html) and 'href="/tier-list/make/"' in html
    tiers = bs.item_tier_rows()
    assert all(r["dw5"] >= bs.ITEM_TIER_S for r in tiers["S"])
    assert all(r["dw5"] < bs.ITEM_TIER_S for r in tiers["A"] + tiers["B"])
    assert bs.build_tier_maker() == ["/tier-list/make/"]
    maker = (out / "tier-list" / "make" / "index.html").read_text(encoding="utf-8")
    assert 'id="tm-data"' in maker and "/assets/tiermaker.js" in maker and "Post (coming soon)" in maker
    data = _json.loads(maker.split('<script type="application/json" id="tm-data">')[1].split("</script>")[0])
    assert data["tiers"] == list("SABCD") and len(data["items"]) == sum(len(v) for v in tiers.values())


def test_me_page_has_steam_sign_in_sign_out_and_stays_out_of_search(out):
    bs.build_me()
    page = (out / "me" / "index.html").read_text(encoding="utf-8")
    assert 'href="/auth/steam/login"' in page and "Sign in with Steam" in page
    assert '<form method="post" action="/auth/logout">' in page   # sign out is a POST, never a link
    assert "Discord: coming soon" in page and 'name="robots" content="noindex"' in page
    assert re.search(r'<script src="/assets/me\.js\?v=\w+" defer>', page)   # versioned so deploys reach returning visitors
    assert 'class="signin" aria-current="page" href="/me/" data-signin' in page   # the nav entry, marked current here


def test_pages_without_their_own_card_share_the_site_card(out, monkeypatch, tmp_path):
    if not bs.share_card.available(bs.FONTS):
        pytest.skip("needs Pillow and web/node_modules fonts")
    monkeypatch.setattr(bs, "CARD_CACHE", tmp_path / "cache")
    bs.build_glossary()
    page = (out / "glossary" / "index.html").read_text(encoding="utf-8")
    assert f'<meta property="og:image" content="{bs.BASE}/share-card.png">' in page
    assert 'content="summary_large_image"' in page
    png = (out / "share-card.png").read_bytes()
    assert int.from_bytes(png[16:20], "big") == 1200 and int.from_bytes(png[20:24], "big") == 630
