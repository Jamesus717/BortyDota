"""/items/by-stat/: the stat line parser, what counts as a shop item, and the built pages."""

import json
import re

import build_site as bs
import item_stats

TIPS = json.loads((bs.SITE / "static" / "item-tips.json").read_text(encoding="utf-8"))


def test_parser_on_real_lines():
    lines = {line for tip in TIPS.values() for line in tip.get("s") or []}
    for line, got in [("+55 Damage", (55, False, "Damage", "")),
                      ("+12% Magic Resistance", None),
                      ("+25% Evasion", (25, True, "Evasion", "")),
                      ("+25 Attack Range (Melee Only)", (25, False, "Attack Range", "Melee Only"))]:
        if got is not None:
            assert line in lines and item_stats.parse(line) == got
    assert {item_stats.parse(x)[1] for x in lines if x.endswith("% Magic Resistance") and "/" not in x} == {True}
    unsure = [x for x in lines if "/" in x.split(" ")[1:2] or x.startswith("-") or x.startswith("COOLDOWN")]
    assert unsure and all(item_stats.parse(x) is None for x in unsure)
    melee = next(x for x in lines if x.endswith("Move Speed (Melee Heroes)"))
    assert item_stats.parse(melee)[2:] == ("Movement Speed", "Melee Heroes")


def item(cost, neutral=False):
    return {"cost": cost, "img": "", "is_neutral": neutral}


def test_neutral_recipe_and_consumable_items_stay_out():
    const = {"big": item(2000), "recipe_big": item(100), "blood_grenade": item(50), "rock": item(100, neutral=True),
             "unlisted": item(900), "free": item(0), "moon_shard": item(4000), "travel_boots": item(2500),
             "travel_boots_2": item(4500)}
    shop = ["big", "recipe_big", "blood_grenade", "rock", "free", "moon_shard", "travel_boots", "not_in_constants"]
    assert item_stats.shop_keys(const, shop) == {"big", "moon_shard", "travel_boots", "travel_boots_2"}


def test_real_shop_list():
    const = bs.HB.const["items"]
    assert item_stats.SHOP == sorted(set(item_stats.SHOP)) and set(item_stats.SHOP) <= set(const)
    stats = item_stats.collect(const, TIPS)
    assert stats["attack-speed"]["rows"][0]["key"] == "moon_shard"
    ranked = {r["key"] for s in stats.values() for r in s["rows"] + s["other"]}
    assert not ranked & {"eternal_shroud", "helm_of_the_overlord", "cornucopia", "angels_demise"}


def test_ranking_order_units_and_five_item_floor():
    keys = [f"i{n}" for n in range(5)]
    const = {k: item(1000 + n) for n, k in enumerate(keys)}
    tips = {k: {"s": [f"+{n + 1} All Attributes", "+2 Strength", "+9% Movement Speed", "+1 / 2 Armor"]} for n, k in enumerate(keys)}
    got = item_stats.collect(const, tips, keys)
    assert set(got) == {"strength", "agility", "intelligence"}
    assert [r["amount"] for r in got["strength"]["rows"]] == [7, 6, 5, 4, 3]
    assert item_stats.collect(const, tips, keys[:4]) == {}


def test_built_pages(full_site):
    stats = bs.stat_rankings()
    sitemap = (full_site / "sitemap.xml").read_text(encoding="utf-8")
    for slug, s in stats.items():
        path = f"{item_stats.PATH}{slug}/"
        html = (full_site / path.strip("/") / "index.html").read_text(encoding="utf-8")
        assert path + "<" in sitemap and item_stats.PATH + "<" in sitemap
        ranked = re.findall(r'<td class="col-dw r num" data-sort="([\d.]+)"', html.split("</table>")[0])
        assert len(ranked) >= item_stats.MIN_ITEMS and float(ranked[0]) == max(map(float, ranked))
        for row in s["rows"] + s["other"]:
            assert not row["key"].startswith("recipe_") and not bs.HB.const["items"][row["key"]].get("is_neutral")
        for href in set(re.findall(r'href="(/items/[a-z0-9-]*/?[a-z0-9-]*/?)"', html)):
            assert (full_site / href.strip("/") / "index.html").exists(), href
    assert (item_stats.PATH in (full_site / "items" / "index.html").read_text(encoding="utf-8")) == bool(stats)
    hub = (full_site / item_stats.PATH.strip("/") / "index.html").read_text(encoding="utf-8")
    cards = re.findall(r"<li><h2>.*?</li>", hub)
    assert len(cards) == len(stats) and all(c.count("<img ") >= 2 for c in cards)  # an icon on both answers
    assert f'href="{bs.GRADE_PATH}">Grade your game</a>' in hub


def test_hub_card_names_every_tied_leader():
    keys = ["parasma", "starforge", "other"]
    rows = [{"key": k, "amount": a, "pct": False, "cost": 1000, "per": p, "who": ""}
            for k, a, p in zip(keys, (40, 40, 10), (40.0, 30.0, 10.0))]
    stats = {"intelligence": {"label": "Intelligence", "rows": rows, "other": []}}
    pages = {}
    item_stats.build(lambda path, title, desc, body, **kw: pages.update({path: body}), stats,
                     {k: {"img": f"{k}.png"} for k in keys}, set(), str.title, {}, "7.42a", "Site", "", "/grade/")
    card = re.search(r"<li><h2>.*?</li>", pages[item_stats.PATH]).group()
    most = card.split('<p class="item faint">')[0]
    assert "Most: Parasma and Starforge" in most and 'src="starforge.png"' in most
