"""/data/builds/<hero id>.json: what GET /api/build needs to write an in-game Dota 2 guide (.build file).

One small file per hero, so the Pages Function never parses the 17 MB of hero files or the full draft.json.
Per position ('all', '1'..'5') it keeps one pick per guide category:
  start: the page's starting items (the most common set);
  early: solid early items with ΔW 0 or more, best first (a guide shouldn't suggest a buy linked to losing);
  core:  the core order the page shows (hb data.page_path). Where it shows none (thin role), the solid core path with
         the best mean ΔW and 300+ games, else the best solid core items (core_from = "items");
  boots: the boots in the page's Best 6-slot build (sixslot.boots_pick);
  situational: the export's situational list.
It also keeps the hero's draft.json rows, role numbers and the enemy rows (`vs`) for those items, so the premium
"vs this lineup" variant can use the counter build tool's rule (site/static/draft.js scoreDraft, groupRows).

Item keys are dotaconstants keys, which are the game's item names without "item_".
Hero names are the game's internal names without npc_dota_hero_ (guide.ts adds it), NOT the site slug.
"""

from __future__ import annotations

from html import escape

import brand
import draft_roles
from herobuild import data, sixslot

CORE_MIN_GAMES = 300
SOLID = 100            # hb data.SOLID: buys before an item gets a verdict
VS_MIN_BUYS = 30       # draft.js MIN_ROW_BUYS: the lineup guide lists what the counter build page lists
EARLY_MAX = 6
CORE_ITEMS_MAX = 4
ITEM_MIN_RATE = 5.0    # hb data.ITEM_MIN_RATE: a fallback core item must be bought in 5%+ of games


def _solid(rows: list[dict] | None) -> list[dict]:
    return [r for r in rows or [] if r.get("tier") == "solid" and r.get("dw5") is not None]


def _mean(xs: list) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _tip(block: dict, r: dict | None) -> list | None:
    """[ΔW 5 min in points, minute, buys] for the in-game tooltip, or None. The minute is the hero page's; a 4th
    value, 1, marks an average."""
    if not r or r.get("dw5") is None:
        return None
    m, avg = data.buy_minute(block, r)
    return [round(r["dw5"], 1), round(m or 0), r.get("n") or 0] + ([1] if avg else [])


def position_guide(block: dict, items: dict, pos: str = "all") -> dict:
    """One position block of a 7.42a hero file -> the guide's categories (item keys) and tooltips."""
    by_key = {r["key"]: r for r in block.get("items") or [] if r.get("key")}
    known = lambda k: k in items  # noqa: E731  only keys the game knows go in the file

    sets = (block.get("starting_items") or {}).get("sets") or []
    start = sets[0] if sets else None

    paths = [p for p in block.get("core_builds") or []
             if p.get("tier") == "solid" and (p.get("n") or 0) >= CORE_MIN_GAMES and _mean(p.get("dw5") or [])]
    path = data.page_path(block, pos) or (max(paths, key=lambda p: _mean(p["dw5"])) if paths else None)
    if path:
        core, core_from = [k for k in path["path"] if known(k)], "path"
    else:
        rows = [r for r in _solid(block.get("items")) if (items.get(r["key"]) or {}).get("is_core")
                and (r.get("buy_rate") or 0) >= ITEM_MIN_RATE]
        core, core_from = [r["key"] for r in sorted(rows, key=lambda r: -r["dw5"])[:CORE_ITEMS_MAX]], "items"

    boots = (sixslot.boots_pick(block) or {}).get("key")
    early = [r["key"] for r in sorted(_solid(block.get("early")), key=lambda r: -r["dw5"])
             if known(r["key"]) and r["dw5"] >= 0 and r["key"] not in core and r["key"] != boots][:EARLY_MAX]
    taken = set(core) | set(early) | {boots}
    situational = [k for k in block.get("situational") or [] if known(k) and k not in taken]

    tips = {}
    for k in early + core + situational + ([boots] if boots else []):
        t = _tip(block, by_key.get(k) or next((r for r in (block.get("boots") or []) + (block.get("early") or [])
                                        if r.get("key") == k), None))
        if t:
            tips[k] = t
    if path and path["n"] >= SOLID:  # the path's own numbers: games with this exact order (under SOLID: the item's)
        for i, k in enumerate(path["path"]):
            dw, mins = (path.get("dw5") or [None] * 3)[i], (path.get("avg_min") or [None] * 3)[i]
            if dw is not None and known(k):
                tips[k] = [round(dw, 1), round(mins or 0), path["n"], 1]
    return {
        "games": block.get("games") or 0,
        "start": [k for k in (start or {}).get("items") or [] if known(k)],
        "start_n": (start or {}).get("n") or 0,
        "early": early,
        "core": core,
        "core_from": core_from,
        "core_n": path["n"] if path else 0,
        "boots": boots if boots and known(boots) else None,
        "situational": situational,
        "tips": tips,
    }


def guide_data(hero_id: str, hero_file: dict, constants: dict, draft: dict, meta: dict) -> dict | None:
    """constants: the raw 7.42a constants.json (its hero slug is the game's internal name).
    meta: the 7.42a meta.json (patch, rank floor). None when the hero has no position blocks."""
    hero = (constants.get("heroes") or {}).get(str(hero_id)) or {}
    items = constants.get("items") or {}
    positions = {p: position_guide(b, items, p) for p, b in (hero_file.get("positions") or {}).items()}
    positions = {p: g for p, g in positions.items() if g["start"] or g["core"] or g["early"]}
    if not positions or not hero.get("slug"):
        return None
    hero_rows = (draft.get("hero") or {}).get(str(hero_id), {})
    rows = {k: r for k, r in hero_rows.items() if r[1] >= VS_MIN_BUYS and k in items}
    # the role and buy-share numbers the counter build page reads (/data/draft-roles.json), for this hero
    split = draft_roles.draft_roles({"hero": {str(hero_id): rows}}, lambda _: hero_file)
    vs = {k: {e: v for e, v in (draft.get("vs") or {}).get(k, {}).items()} for k in rows}
    return {
        "id": int(hero_id),
        "hero": hero["slug"].replace("-", "_"),     # internal name: never the site's hyphenated slug
        "name": hero.get("name") or hero["slug"],
        "patch": meta.get("patch") or "",
        "rank": meta.get("rank_floor") or "",
        "positions": positions,
        "draft": rows,
        "roles": split["roles"].get(str(hero_id), {}),
        "all": split["all"].get(str(hero_id)),
        "vs": {k: v for k, v in vs.items() if v},
        "vsAvg": draft.get("vsAvg"),   # over every item, so it can't be worked out from this hero's `vs`
        "heroes": {str(i): h.get("name") or "" for i, h in (constants.get("heroes") or {}).items()},
    }


# --- HTML (hero pages, /how-it-works/) ---------------------------------------------------------------------
# Not yet checked in-game (Borty's test step 1): where the client reads local guide files from.
GUIDE_FOLDER = r"Steam\steamapps\common\dota 2 beta\game\dota\guides"
HOW_ANCHOR = "dota-guide"


def install_steps(title: str) -> str:
    return (f'<ol><li>Press the button: a <code>.build</code> file downloads.</li>'
            f'<li>Move it into <code>{GUIDE_FOLDER}</code> (make the <code>guides</code> folder if it isn\'t there).</li>'
            f'<li>Restart Dota 2. Open the hero\'s guides in the shop and pick <b>{escape(title)}</b>.</li></ol>')


def button_html(hero_id: str, hero_name: str, pos: str) -> str:
    """The "Get this build in Dota 2" button for one role page, with a no-JS "How to install" popover."""
    role = "all roles" if pos == "all" else f"pos {pos}"
    title = f"{brand.NAME} {hero_name} {role}"
    return (f'<div class="wrap hbg"><a class="btn hbg-get" href="/api/build?hero={escape(str(hero_id))}&amp;pos={escape(pos)}" '
            f'download rel="nofollow">Get this build in Dota 2</a>'
            f'<details class="hbg-how"><summary>How to install</summary>{install_steps(title)}'
            f'<p class="faint">An in-game guide file with this page\'s {escape(role)} build: start, early, core order, boots '
            f'and situational items, each with its ΔW and sample. Free for every hero and role. Founders can also get it '
            f'with the items that gain most against the enemies picked in the Counter build. '
            f'<a href="/how-it-works/#{HOW_ANCHOR}">More</a></p></details></div>')


def how_section() -> str:
    """The "Use a build in Dota 2" section for /how-it-works/."""
    return (f'<section><div class="wrap prose"><h2 class="bone" id="{HOW_ANCHOR}">Use a build in Dota 2</h2>'
            f'<p>Every hero page has a <b>Get this build in Dota 2</b> button. It downloads an in-game guide file '
            f'(<code>.build</code>), the same kind the game\'s own guide editor saves, so our build shows in the shop\'s '
            f'guide panel. Nothing runs during your match: it\'s a list of items.</p>'
            f'{install_steps(f"{brand.NAME} Juggernaut all roles")}'
            f'<p>The file follows the hero page: its most common starting items, the core order it shows and the boots from '
            f'its Best 6-slot build. Where the page shows no core order (too few games), the file takes the order with the '
            f'best average ΔW (300+ games) or, without one, the best single items. It adds early items with ΔW of 0 or '
            f'more and the hero\'s situational items. '
            f'Hover an item in game to see its ΔW, usual minute and number of {data.count_word()}.</p>'
            f'<p>Founders can also pick up to five enemies in the <a href="/draft/">Counter build</a> and download '
            f'the standard build plus the items that gain most against them, and the standard items that do worse. '
            f'An item is only listed with enough buys on your hero and against each of those heroes; if none passes, '
            f'the page says so. The enemy effects are each item\'s ΔW against those heroes, compared '
            f'with items in general, across all heroes in our data, not just yours: per-hero enemy data isn\'t ready yet.</p></div></section>')
