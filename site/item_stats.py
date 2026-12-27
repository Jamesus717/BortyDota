"""/items/by-stat/: which shop item gives the most of one stat (item_stats.build, called by build_site.py).

Numbers come from the stat lines in static/item-tips.json and the costs in the export's constants.json.
A line that can't be read for sure (per-level lists like Dagon's) is left out, never guessed.
"""
from __future__ import annotations

import json
import re
from html import escape as e
from pathlib import Path

from sitekit.chrome import crumbs_ld
from sitekit.hero import fit_title
from sitekit.markup import item_url

PATH = "/items/by-stat/"
MIN_ITEMS = 5  # fewer shop items than this and the stat gets no page
# (label used on the site, the label in the tooltip line, True when the ranking is in percent)
STATS = [("Attack speed", "Attack Speed", False), ("Mana regen", "Mana Regeneration", False),
         ("Health regen", "Health Regeneration", False), ("Armor", "Armor", False), ("Damage", "Damage", False),
         ("Movement speed", "Movement Speed", False), ("Magic resistance", "Magic Resistance", True),
         ("Health", "Health", False), ("Mana", "Mana", False), ("Strength", "Strength", False),
         ("Agility", "Agility", False), ("Intelligence", "Intelligence", False)]
# Short names players type for a stat page, on top of the stat's own name. Not in search_aliases.json: that is heroes and items only.
SHORT = {"attack-speed": ["as"], "health-regen": ["hp-regen"], "armor": ["armour"],
         "movement-speed": ["ms"], "magic-resistance": ["mr"], "health": ["hp"], "strength": ["str"],
         "agility": ["agi"], "intelligence": ["int"], "damage": ["dmg"]}
ATTRIBUTES = ("Strength", "Agility", "Intelligence")
LINE = re.compile(r"^\+(\d+(?:\.\d+)?)(%?) ([A-Za-z ]+?)(?: \((Melee Only|Ranged Only|Melee Heroes|Ranged Heroes)\))?$")
# The game's own shop list (config/shop_items.json says where it came from).
SHOP = json.loads((Path(__file__).resolve().parents[1] / "config" / "shop_items.json").read_text(encoding="utf-8"))["items"]
# Used up, so not something to hold for its stats. Moon Shard is left in on purpose: people carry it for the attack speed.
CONSUMABLES = {"aghanims_shard", "blood_grenade", "clarity", "dust", "enchanted_mango", "faerie_fire", "flask",
               "infused_raindrop", "smoke_of_deceit", "tango", "tpscroll", "ward_observer", "ward_sentry"}
# Bought as an upgrade, so the shop list only names the first level. (Dagon's levels stay out: no line of theirs can be read.)
UPGRADES = {"travel_boots": "travel_boots_2"}
NOTE = ("These are the item's flat stats only: what its actives, auras and passives add is not counted. "
        "The most of one stat is not the same as the best buy.")
CSS = """<style>
.stat-table .item img { flex: none; }
.stat-table span.name { font-weight: 600; }
.stat-note { display: block; color: var(--haze); font-size: 0.875rem; }
.stat-answer { font-size: 1.15rem; max-width: 65ch; }
.stat-hub { list-style: none; padding: 0; margin: 0; display: grid; gap: 8px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); }
.stat-hub li { position: relative; border: 1px solid var(--line); border-radius: 10px; background: var(--slate); padding: 12px; }
.stat-hub li:hover { border-color: var(--gold-dim); }
.stat-hub h2 { font-size: 1.1rem; margin: 0 0 8px; }
.stat-hub h2 a::after { content: ""; position: absolute; inset: 0; border-radius: 10px; }  /* the whole card is the link */
.stat-hub h2 a:focus-visible { outline: none; }
.stat-hub h2 a:focus-visible::after { outline: 2px solid var(--gold); outline-offset: 2px; }
.stat-hub p { margin: 8px 0 0; }
.stat-hub .item b { margin-left: auto; font-size: 1.35rem; }
.stat-hub .item.faint img { width: 32px; height: 23px; margin-inline: 6px; }
@media (max-width: 640px) {
  .table-wrap.stat-table tbody tr { grid-template-areas: "item dw" "wr n" "bar bar"; }
  .stat-table td[data-label]::before { content: attr(data-label) ": "; color: var(--haze); }
  .table-wrap.stat-table .col-n { text-align: right; }
  .table-wrap.stat-table .col-n::after { content: none; }
}
</style>"""


def parse(line: str) -> tuple[float, bool, str, str] | None:
    """A tooltip stat line as (amount, is percent, label, melee/ranged note), or None if it isn't a plain bonus."""
    m = LINE.match(line.strip())
    if not m:
        return None
    label = "Movement Speed" if m[3] == "Move Speed" else m[3]
    return float(m[1]), bool(m[2]), label, m[4] or ""


def shop_keys(const: dict, shop: list[str] = SHOP) -> set[str]:
    """Items in the shop now that can be held: the shop list, less neutrals, recipes, free items and consumables."""
    found = set(shop) | {up for base, up in UPGRADES.items() if base in shop}
    return {k for k in found - CONSUMABLES if k in const and not (const[k].get("is_neutral") or k.startswith("recipe_"))
            and (const[k].get("cost") or 0) > 0}


def collect(const: dict, tips: dict, shop: list[str] = SHOP) -> dict[str, dict]:
    """{slug: {"label", "pct", "rows", "other"}} for every stat with MIN_ITEMS or more items.
    rows: ranked in the stat's own unit. other: the other unit, and melee or ranged only values."""
    stats = {label.lower().replace(" ", "-"): {"label": label, "word": word, "pct": pct, "rows": [], "other": []}
             for label, word, pct in STATS}
    for key in sorted(shop_keys(const, shop)):
        it = const[key]
        base = (it.get("img") or key).split("/")[-1].split("?")[0].removesuffix(".png") or key  # as make_item_tips.py
        sums: dict[tuple[str, bool, str], float] = {}
        for line in (tips.get(base) or {}).get("s") or []:
            got = parse(line)
            if not got:
                continue
            amount, pct, word, who = got
            for one in ATTRIBUTES if word == "All Attributes" else (word,):
                sums[one, pct, who] = sums.get((one, pct, who), 0) + amount
        for s in stats.values():
            for (word, pct, who), amount in sums.items():
                if word == s["word"]:
                    cost = int(it["cost"])
                    row = {"key": key, "amount": amount, "pct": pct, "who": who, "cost": cost, "per": amount * 1000 / cost}
                    s["rows" if pct == s["pct"] and not who else "other"].append(row)
    for s in stats.values():
        for part in ("rows", "other"):
            s[part].sort(key=lambda r: (-r["amount"], r["cost"], r["key"]))
    return {slug: s for slug, s in stats.items() if len(s["rows"]) >= MIN_ITEMS}


def search_rows(stats: dict) -> list[list]:
    """Search index rows for the hub and every stat page build() writes. Short names have no spaces:
    /search/ splits them on spaces."""
    if not stats:
        return []
    return [["Items by stat", PATH, "Page"]] + [[f"Items by {s['label'].lower()}", f"{PATH}{slug}/", "Page",
                                                 [slug, *SHORT.get(slug, [])]] for slug, s in stats.items()]


def amount_text(r: dict) -> str:
    return f"+{r['amount']:g}{'%' if r['pct'] else ''}"


def per_text(r: dict) -> str:
    return f"{r['per']:.1f}{'%' if r['pct'] else ''}"


def best(rows: list[dict], field: str) -> list[dict]:
    """Every row tied for the most."""
    top = max(r[field] for r in rows)
    return [r for r in rows if r[field] == top]


def names_text(rows: list[dict], name) -> str:
    names = [name(r["key"]) for r in rows]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def answer(s: dict, name) -> str:
    most, value = best(s["rows"], "amount"), best(s["rows"], "per")
    stat = s["label"].lower()
    cost = f" ({most[0]['cost']:,} gold)" if len(most) == 1 else " each"
    return (f"{names_text(most, name)} {'gives' if len(most) == 1 else 'give'} the most {stat}: {amount_text(most[0])}{cost}. "
            f"Per 1,000 gold, {names_text(value, name)} {'gives' if len(value) == 1 else 'give'} the most: {per_text(value[0])}.")


def picture(key: str, const: dict) -> str:
    return f'<img src="{e(const[key].get("img", ""))}" alt="" width="44" height="32" loading="lazy">'


def table(s: dict, rows: list[dict], const: dict, pages: set[str], name, won: dict, caption: str) -> str:
    """sort.js picks up .table-wrap tables by itself."""
    body = []
    for r in rows:
        key = r["key"]
        label = (f'<a class="name" href="{item_url(key)}">{e(name(key))}</a>' if key in pages
                 else f'<span class="name">{e(name(key))}</span>')
        who = f'<span class="stat-note">{r["who"]}</span>' if r["who"] else ""
        chip = won.get(key, "")
        cell = f'<td class="col-bar" data-label="Win chance added">{chip}</td>' if chip else '<td class="col-bar"></td>'
        body.append(f'<tr><td class="col-item"><div class="item">{picture(key, const)}<span>{label}{who}</span></div></td>'
                    f'<td class="col-dw r num" data-sort="{r["amount"]:g}"><b>{amount_text(r)}</b></td>'
                    f'<td class="col-wr r num" data-label="Cost" data-sort="{r["cost"]}">{r["cost"]:,}</td>'
                    f'<td class="col-n r num" data-label="Per 1,000 gold" data-sort="{r["per"]:.4f}">{per_text(r)}</td>{cell}</tr>')
    return (f'<div class="table-wrap stat-table"><table><caption class="sr">{e(caption)}</caption><thead><tr>'
            f'<th scope="col">Item</th><th scope="col" class="r">{s["label"]}</th><th scope="col" class="r">Cost</th>'
            f'<th scope="col" class="r">Per 1,000 gold</th><th scope="col">Win chance added</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def item_line(stats: dict, key: str) -> str:
    """The one small line on an item page: the stat rankings this item is in."""
    links = [f'<a href="{PATH}{slug}/">{s["label"].lower()}</a>' for slug, s in stats.items()
             if any(r["key"] == key for r in s["rows"])]
    return f'<div class="wrap"><p class="faint small">Compare items by {", ".join(links)}.</p></div>' if links else ""


def build(page, stats: dict, const: dict, pages: set[str], name, won: dict, patch: str, site: str, scope: str, grade: str) -> list[str]:
    """The hub and one page per stat. won: {item key: win chance chip}. grade: the Grade your game path. Returns the paths for the sitemap."""
    if not stats:
        return []
    cards = []
    for slug, s in stats.items():
        path, stat = f"{PATH}{slug}/", s["label"].lower()
        other = ""
        if s["other"]:
            other = (f'<h2>Other {stat} bonuses</h2><p class="faint">Percent values, and values that depend on a melee or '
                     f'ranged hero. They are not ranked against the table above.</p>'
                     f'{table(s, s["other"], const, pages, name, won, f"Other {stat} bonuses")}')
        more = ", ".join(f'<a href="{PATH}{k}/">{v["label"]}</a>' for k, v in stats.items() if k != slug)
        body = f"""<section><div class="wrap"><div class="head"><p class="crumbs"><a href="/items/">Items</a> / <a href="{PATH}">By stat</a> / {s["label"]}</p>
<h1 class="page-title">Dota 2 best items for {stat}</h1>
<p class="stat-answer num">{e(answer(s, name))}</p>
<p class="faint">{NOTE} <a href="/items/">See items ranked by win chance added</a>.</p></div>
{table(s, s["rows"], const, pages, name, won, f"Shop items by {stat}")}{other}
<p class="more">Other stats: {more}</p></div></section>"""
        page(path, fit_title(f"Dota 2 best item for {stat}", f", patch {patch}", f" | {site}"), answer(s, name), body,
             active="items", extra_head=CSS + crumbs_ld(("Items", "/items/"), ("By stat", PATH), (s["label"], path)), scope=scope)
        most, value = best(s["rows"], "amount"), best(s["rows"], "per")
        top_icons, icons = ("".join(picture(r["key"], const) for r in rows) for rows in (most, value))
        cards.append(f'<li><h2><a href="{path}">{s["label"]}</a></h2>'
                     f'<p class="item">{top_icons}<span>Most: {e(names_text(most, name))}</span> <b class="num">{amount_text(most[0])}</b></p>'
                     f'<p class="item faint">{icons}<span>Per 1,000 gold: {e(names_text(value, name))} <span class="num">{per_text(value[0])}</span></span></p></li>')
    body = f"""<section><div class="wrap"><div class="head"><p class="crumbs"><a href="/items/">Items</a> / By stat</p>
<h1 class="page-title">Dota 2 best items by stat</h1>
<p>Which shop item gives the most of each stat, and which gives the most for the gold. Patch {e(patch)}.</p></div>
<ul class="stat-hub">{"".join(cards)}</ul>
<p class="qa-go"><a class="btn primary" href="{grade}">Grade your game</a></p>
<p class="faint">{NOTE} <a href="/items/">See items ranked by win chance added</a>.</p></div></section>"""
    page(PATH, fit_title("Dota 2 best items by stat", f", patch {patch}", f" | {site}"),
         f"The Dota 2 item with the most {', '.join(s['label'].lower() for s in list(stats.values())[:3])} and more, "
         f"also per 1,000 gold. Patch {patch}.", body, active="items",
         extra_head=CSS + crumbs_ld(("Items", "/items/"), ("By stat", PATH)), scope=scope)
    return [PATH] + [f"{PATH}{slug}/" for slug in stats]
