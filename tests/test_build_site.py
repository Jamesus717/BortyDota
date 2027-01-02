"""Hero and item pages built from the tracked site.json: the 5-minute headline,
the 2nd/3rd core item tables and the timing curves."""

import json as _json
import re
import sys as _sys
from datetime import date
from pathlib import Path as _Path
from types import SimpleNamespace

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


@pytest.mark.parametrize("key, shown", [("black_king_bar", "Black King Bar (BKB)"), ("sange_and_yasha", "Sange and Yasha (SnY)"),
                                        ("assault", "Assault Cuirass (AC)"), ("yasha_and_kaya", "Yasha and Kaya (YnK)"),
                                        ("blink", "Blink Dagger")])  # "blink" is a cut-off word, not a short name
def test_item_page_names_the_short_name_in_title_description_and_h1(out, key, shown):
    rows = bs.S["overall"] + bs.items_now()  # items built from parts may never be a first core item
    bs.build_item(key, [], next(s for s in rows if s["key"] == key))
    page = (out / "items" / bs.item_url(key).split("/")[2] / "index.html").read_text(encoding="utf-8")
    assert f"<title>{shown} Dota 2" in page and f"<h1>{shown}: which heroes" in page
    assert shown in re.search(r'<meta name="description" content="([^"]*)"', page)[1]


def test_svg_curve_scales_points_inside_the_box():
    points = [[11.6, 3.1, 1.3, 4.9, 225], [13.2, 2.0, 1.1, 3.0, 1066], [18.6, -0.6, -3.7, 2.4, 84]]
    svg = bs.svg_curve(points, "test")
    assert svg.startswith('<svg class="curve" viewBox="0 0 420 230"')
    coords = [tuple(map(float, xy.split(","))) for xy in re.search(r'polyline class="mean" points="([^"]+)"', svg)[1].split()]
    assert len(coords) == 3 and all(40 <= x <= 408 and 12 <= y <= 196 for x, y in coords)
    assert coords[0][1] < coords[2][1]                       # higher dW draws higher up
    assert svg.count("<circle") == 3 and 'class="helps"' in svg and 'class="unsure"' in svg
    assert 'class="zero"' in svg                             # the 0 line is always in range


def test_hero_page_toggles_between_core_items_and_first_item_bought(out, monkeypatch):
    h = next(h for h in bs.S["heroes"] if h["slug"] == "nevermore")
    part = bs.BUILD["first_item"]["by_hero"]  # give the old table a cheap item, whatever the data holds
    key = next(k for k in bs.S["items"] if bs.under_core_cost(k) and all(r["key"] != k for r in part[h["id"]]))
    monkeypatch.setitem(part, h["id"], [*part[h["id"]], {**max(part[h["id"]], key=lambda r: r["n"]), "key": key}])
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
    assert f'{bs.e(bs.S["items"][key]["name"])}</a>' in rows
    assert all(r not in core for r in rows)                     # under the core cost: the rule drops them


def test_item_page_has_a_report_card(out):
    heroes = [h for h in bs.S["heroes"] if bs.S["by_hero"].get(h["id"])]
    first, later = bs.item_pages(heroes, "1"), {o: bs.item_pages(heroes, o) for o in ("2", "3")}
    key = "black_king_bar"
    bs.build_item(key, first[key], next(s for s in bs.S["overall"] if s["key"] == key), later)
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    card = page.split('id="report-card"')[1].split("</section>")[0]
    assert "Report card" in card and "Any core slot" in card and "Best as" in card and "Strongest time" in card
    t = bs.page_tier(key)["tier"]
    assert (f'class="grade g-{t.lower()}" href="/tier-list/"><b>{t}</b>' in card) if t else 'class="grade' not in card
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
    assert facts["tier"] == bs.page_tier(key)["tier"]


def _made_up_item(monkeypatch, heroes, item_file=None):
    """The item page on made-up numbers: heroes is [(dw, lo, hi, buys, buy_rate)] for the first heroes of the site."""
    ids = [str(h["id"]) for h in bs.S["heroes"][:len(heroes)]]
    pairs = [(h, {"key": "black_king_bar", "n": n, "dw": dw, "lo": lo, "hi": hi, "wr": 50.0, "w0": 50.0})
             for h, (dw, lo, hi, n, _) in zip(bs.S["heroes"], heroes)]
    page = SimpleNamespace(top_block=lambda *a, **k: "", render=lambda *a, **k: "<p>w</p>", head_assets=lambda: [],
                           clear_heroes=lambda *a, **k: [])
    if not bs.HB:
        pytest.skip("needs the 7.42a stats")
    monkeypatch.setattr(bs.HB, "item_file", lambda k: item_file)
    monkeypatch.setattr(bs.HB, "item_heroes", lambda k: [
        {"hero": i, "n": n, "dw5": dw, "buy_rate": rate} for i, (dw, _, _, n, rate) in zip(ids, heroes)])
    real = bs.hb_mod
    monkeypatch.setattr(bs, "hb_mod", lambda name: page if name == "itempage" else real(name))
    monkeypatch.setattr(bs, "hero_pairs_now", lambda k: pairs)
    monkeypatch.setattr(bs, "item_against_section", lambda *a: "")  # local enemy-hero data would lengthen the meta
    return pairs


@pytest.mark.parametrize("other, words", [((4.5, 2.0, 7.0), "Among its usual buyers, best on"), ((4.5, -1.0, 10.0), "Best on"),
                                          ((0.5, 0.2, 0.8), "Best on")])
def test_best_on_says_when_it_means_usual_buyers_only(out, monkeypatch, other, words):
    pairs = _made_up_item(monkeypatch, [(1.6, 0.7, 2.4, 1270, 40.0), (*other, 242, 1.0)])
    bs.build_item("black_king_bar", pairs, next(s for s in bs.S["overall"] if s["key"] == "black_king_bar"))
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    name = pairs[0][0]["name"]
    assert f"{words} <strong>{name}</strong>" in page and f"{words} {name}." in page
    assert ("usual buyers" in page) is (words != "Best on")


@pytest.mark.parametrize("length, words", [(4, "Among its usual buyers, best on"), (40, "Helps")])
def test_item_meta_still_names_the_hero_when_the_long_sentence_does_not_fit(out, monkeypatch, length, words):
    pairs = _made_up_item(monkeypatch, [(1.6, 0.7, 2.4, 1270, 40.0), (4.5, 2.0, 7.0, 242, 1.0)])
    monkeypatch.setitem(pairs[0][0], "name", "A" * length)
    bs.build_item("black_king_bar", pairs, next(s for s in bs.S["overall"] if s["key"] == "black_king_bar"))
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    meta = page.split('<meta name="description" content="')[1].split('"')[0]
    assert f"{words} {'A' * length}." in meta and len(meta) <= 160


def test_no_best_on_when_another_usual_buyer_is_higher(out, monkeypatch):
    # the hero with 500+ buys is named, but a usual buyer with fewer buys clearly helps more
    pairs = _made_up_item(monkeypatch, [(1.6, 0.7, 2.4, 1270, 40.0), (4.5, 2.0, 7.0, 242, 40.0)])
    bs.build_item("black_king_bar", pairs, next(s for s in bs.S["overall"] if s["key"] == "black_king_bar"))
    page = (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")
    name = pairs[0][0]["name"]
    assert f"Helps <strong>{name}</strong>" in page and f"Helps {name}." in page
    assert "Best on" not in page and "best on" not in page


def test_no_best_on_without_a_clear_gain(out, monkeypatch):
    pairs = _made_up_item(monkeypatch, [(1.6, -0.5, 3.7, 1270, 40.0)])
    bs.build_item("black_king_bar", pairs, next(s for s in bs.S["overall"] if s["key"] == "black_king_bar"))
    assert "Best on" not in (out / "items" / "black-king-bar" / "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("dw, shown", [(0.4, True), (-0.5, False)])
def test_report_card_has_no_strongest_time_when_that_minute_loses(monkeypatch, dw, shown):
    _made_up_item(monkeypatch, [], {"buys": 5000, "dw5": -1.0, "lo": -1.5, "hi": -0.5,
                                    "timing": [{"from": 12, "to": 15, "n": 3440, "dw5": dw, "lo": dw - 0.6, "hi": dw + 0.6}]})
    cells = [c[0] for c in bs.card_facts("black_king_bar")["cells"]]
    assert ("Strongest time" in cells) is shown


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


def test_items_list_and_tier_list_agree_on_every_letter_and_name(out):
    if not bs.HB:
        pytest.skip("needs the 7.42a stats")
    bs.build_items()
    bs.build_item_tier_list()
    items = (out / "items" / "index.html").read_text(encoding="utf-8")
    listed = {}
    for t, row in re.findall(r'class="tl-row tl-(\w+)">(.*?)</ul>', (out / "tier-list" / "index.html").read_text(encoding="utf-8"), re.S):
        for url, name in re.findall(r'href="(/items/[^"/]+/)">(?:<img[^>]*>)?<span class="tl-n">([^<]*)<', row):
            listed[url] = ("?" if t == "thin" else t, name)
    rows = re.findall(r'class="name" href="(/items/[^"/]+/)">([^<]*)</a>(.*?)</tr>', items, re.S)
    assert rows and {r["key"] for r in bs.items_now()} >= {"mask_of_madness"}
    for url, name, rest in rows:
        chip = re.search(r'class="gchip g-\w" href="/tier-list/"[^>]*>([^<]+)</a>', rest)
        assert chip and (chip[1], name) == listed[url], url
    assert f'href="{bs.NEUTRAL_PATH}">Neutral items by tier</a><a' in items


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


def test_how_it_works_says_items_have_tiers_and_games_have_grades(out):
    bs.build_how()
    page = (out / "how-it-works" / "index.html").read_text(encoding="utf-8")
    assert 'id="grades"' in page and ">tiers</a>, S to D; your own games have" in page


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
    assert bs.card_facts(key)["tier"] is None  # no tier list without the 7.42a data: no letter, no guess
    assert f'<meta property="og:image" content="{bs.BASE}/items/black-king-bar/report-card.png">' in page
    assert 'content="summary_large_image"' in page and 'content="Tier ' not in page and 'Report card: tier' not in page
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
    assert all(f"<li><b>{t}</b>: {d}.</li>" in page for t, d in bs.ITEM_TIERS) and "A to F" not in page
    assert f"{bs.BUILD['rule']['min_cost']:,} gold or more" in page
    big, _ = bs.method_examples()
    assert f"{big['n']:,} buys" in page


def more_menu(page: str) -> str:
    return page.split('<nav class="nav-more"', 1)[-1].split("</nav>", 1)[0]


def test_every_page_menu_links_to_how_dw_works(out):
    bs.page("/x/", "t", "d", "<p>body</p>")
    assert '<a href="/how-dw-works/">How ΔW works</a>' in more_menu((out / "x" / "index.html").read_text(encoding="utf-8"))


def test_full_site_build_has_the_method_page_in_every_menu_and_the_sitemap(full_site):
    assert (full_site / "how-dw-works" / "index.html").exists()
    pages = list(full_site.rglob("*.html"))
    assert len(pages) > 100
    link = re.compile(r'<a href="/how-dw-works/"[^>]*>How ΔW works</a>')
    missing = [p for p in pages if "embed" not in p.parts and not link.search(more_menu(p.read_text(encoding="utf-8")))]
    assert not missing
    assert "/how-dw-works/</loc>" in (full_site / "sitemap.xml").read_text(encoding="utf-8")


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
def test_every_item_page_letter_is_the_tier_list_letter(out):
    """One letter per item: card_facts (page box and share image) against the rows /tier-list/ draws."""
    listed = {r["key"]: t for t, rows in bs.item_tier_rows().items() if t != "?" for r in rows}
    keys = [r["key"] for r in bs.HB.index["items"] if r["key"] in bs.S["items"]]
    facts = {k: bs.card_facts(k) for k in keys}
    assert listed and all(f["tier"] == listed.get(k) for k, f in facts.items() if f)
    for key in (next(k for k, f in facts.items() if f and f["tier"]), next((k for k, f in facts.items() if f and not f["tier"]), None)):
        if key:
            card = bs.report_card(key)
            assert (f"<b>{listed[key]}</b>" in card) if key in listed else 'class="grade' not in card


@pytest.mark.skipif(not bs.HB, reason="no 7.42a stats")
def test_item_tier_list_has_s_to_d_and_a_maker(out):
    """Borty 2026-11-27: S tier above A, a Tier List page in the nav, and a share-by-link maker."""
    assert bs.build_item_tier_list() == ["/tier-list/"]
    html = (out / "tier-list" / "index.html").read_text(encoding="utf-8")
    for t in "SABCD":
        assert f'class="tl-row tl-{t}"' in html
    assert re.search(r'href="/tier-list/"[^>]*>Item tier list</a>', html) and 'href="/tier-list/make/"' in html
    tiers = bs.item_tier_rows()
    assert all(r["dw5"] >= bs.ITEM_TIER_S for r in tiers["S"])
    assert all(r["dw5"] < bs.ITEM_TIER_S for r in tiers["A"] + tiers["B"])
    assert bs.build_tier_maker() == ["/tier-list/make/"]
    maker = (out / "tier-list" / "make" / "index.html").read_text(encoding="utf-8")
    assert 'id="tm-data"' in maker and "/assets/tiermaker.js" in maker and "Post (coming soon)" in maker
    data = _json.loads(maker.split('<script type="application/json" id="tm-data">')[1].split("</script>")[0])
    assert data["tiers"] == list("SABCD") and len(data["items"]) == sum(len(v) for v in tiers.values())
    js = (bs.ROOT / "site" / "static" / "tiermaker.js").read_text(encoding="utf-8")
    assert 'zone.setAttribute("role", "group")' in js  # a plain div may not carry the row's aria-label (axe)
    assert 'data-tm-pool role="group" aria-label="Unplaced items"' in maker
    css = (bs.ROOT / "site" / "static" / "hb-base.css").read_text(encoding="utf-8")
    assert 'id="maker"' in maker and ".js #maker { min-height: 100vh; }" in css  # footer must not jump when the JS fills it


def test_me_page_has_steam_sign_in_sign_out_and_stays_out_of_search(out):
    bs.build_me()
    page = (out / "me" / "index.html").read_text(encoding="utf-8")
    assert 'href="/auth/steam/login"' in page and "Sign in with Steam" in page
    assert '<form method="post" action="/auth/logout">' in page   # sign out is a POST, never a link
    assert "Discord: coming soon" not in page and 'name="robots" content="noindex"' in page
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


def test_phone_item_chip_has_a_44px_tap_area_inside_its_row():
    """A 15px padding box plus 25px above, 4px below, 28px left and 1px right: 44px, inside a 50px row, left of the name."""
    css = (bs.SITE / "static" / "fix.css").read_text(encoding="utf-8")
    assert "left: 38px; top: calc(50% + 4px); min-width: 18px; height: 18px;" in css
    assert ".items-list .table-wrap .gchip::after { inset: -25px -1px -4px -28px; }" in css


@pytest.mark.parametrize("edges, want", [
    ([[20, 23], [50, None]], ["20-23 min", "50+ min"]),
    (None, ["around 22 min", "around 55 min"]),
    ([[20, 23]], ["around 22 min", "around 55 min"]),
])
def test_curve_minutes_name_the_bin_only_when_it_matches_the_points(monkeypatch, edges, want):
    curves = {"item": {"blink": [[22.0, 1, 0, 2, 60], [55.0, 2, 1, 3, 60]]}, "hero_item": {},
              **({"edges": {"item": {"blink": edges}, "hero_item": {}}} if edges else {})}
    monkeypatch.setattr(bs, "BUILD", {"curves": curves})
    assert bs.point_minutes(curves["item"]["blink"], "item", "blink") == want
    key = next(iter(bs.S["items"]))
    curves["item"][key] = curves["item"]["blink"]
    if edges:
        curves["edges"]["item"][key] = edges
    html = bs.timing_curve(key)
    assert all(f"<li>{w}: " in html for w in want)
    assert f"Highest when bought {'around' if want[1].startswith('around') else 'at'}\n<b>" in html


@pytest.mark.parametrize("lo, n, claims", [(1.0, 900, True), (-1.0, 900, False), (1.0, 60, False), (1.0, 12, False)])
def test_hero_meta_claims_a_core_order_only_when_the_page_does(out, monkeypatch, lo, n, claims):
    if not bs.HB:
        pytest.skip("needs the 7.42a stats")
    h = hero_with_everything()
    path = {"path": ["blink", "black_king_bar", "force_staff"], "n": n, "share": 50.0, "dw5": [2.0] * 3,
            "dw5_lo": [lo] * 3, "dw5_hi": [3.0] * 3}
    build = {"games": 2000, "core_builds": [path], "items": []}
    card = bs.hb_mod("card")
    monkeypatch.setattr(card.data, "item_row", lambda b, k: None)
    assert bool(card.helping_path(build, "1")) is claims
    pages = {}
    monkeypatch.setattr(bs, "page", lambda url, title, desc, body, **kw: pages.update({url: desc}))
    monkeypatch.setattr(card, "helping_path", lambda b, p: path if claims else None)
    bs.build_hero_v2(h, [h], bs.hb_modules())
    desc = pages[f"/heroes/{h['slug']}/"]
    assert "Best build by win chance added" not in desc and ("Best-supported core order:" in desc) is claims
    assert 70 <= len(desc) <= 160


@pytest.mark.parametrize("dw, shown", [(0.4, True), (0.0, False), (-2.0, False)])
def test_report_card_names_a_best_slot_only_when_it_gains(monkeypatch, dw, shown):
    slot = {"order": 2, "n": 2658, "dw5": dw, "lo": dw - 0.6, "hi": dw + 0.6}
    _made_up_item(monkeypatch, [], {"buys": 5000, "dw5": -1.0, "lo": -1.5, "hi": -0.5, "by_order": [slot]})
    assert ("Best as" in [c[0] for c in bs.card_facts("black_king_bar")["cells"]]) is shown


def test_thin_role_meta_says_one_game_not_one_games(out, monkeypatch):
    if not bs.HB:
        pytest.skip("needs the 7.42a stats")
    h = hero_with_everything()
    data = bs.hb_mod("card").data
    monkeypatch.setattr(data, "missing_roles", lambda *a: [("1", 1)])  # one game at carry, no block for it
    pages = {}
    monkeypatch.setattr(bs, "page", lambda url, title, desc, body, **kw: pages.update({url: desc}))
    bs.build_hero_v2(h, [h], bs.hb_modules())
    said = [d for d in pages.values() if "too few for a" in d]
    assert any("only 1 ranked game so far" in d for d in said), said
