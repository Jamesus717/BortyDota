"""Heroes index (position filter + hero tiles) and the home "at a glance" section. Pure HTML-string builders.

ΔW is the headline: each hero tile leads with its best core item and that item's ΔW chip; games and win rate
are secondary `.sub` text. Nothing here reads files; everything takes a data.Stats.
"""
from __future__ import annotations

from html import escape as e

from .data import HEADLINE_BUYS, POS_NAME, Stats, count_word, default_position, dw_chip, item_icon, pct, plural, verdict

POS_ORDER = ["all", "1", "2", "3", "4", "5"]
DEFAULT_SHARE = 60.0   # a position holding this % of a hero's games is that hero's default page
GLANCE_N = 5


def item_url(key: str) -> str:
    """Same rule as build_site.item_url."""
    return f"/items/{key.replace('_', '-')}/"


def _games_at(h: dict, pos: str) -> int:
    if pos == "all":
        return h.get("games") or 0
    return (h.get("positions") or {}).get(pos) or 0


def positions_nav(current: str) -> str:
    chips = []
    for p in POS_ORDER:
        href = "/heroes/" if p == "all" else f"/heroes/pos-{p}/"
        label = POS_NAME[p] if p == "all" else f"{p} · {POS_NAME[p]}"
        cur = ' aria-current="page"' if p == current else ""
        chips.append(f'<a class="hbchip" href="{href}"{cur}>{e(label)}</a>')
    return f'<nav class="hbposnav" aria-label="Filter heroes by position">{"".join(chips)}</nav>'


def _hero(stats: Stats, hero_id: str) -> dict | None:
    return next((h for h in (stats.index.get("heroes") or []) if str(h.get("id")) == str(hero_id)), None)


def hero_link(stats: Stats, hero_id: str, pos: str) -> str:
    """/heroes/<slug>/ for 'all' or when pos holds 60%+ of the hero's games; else /heroes/<slug>/pos-<n>/."""
    slug = stats.hero_meta(str(hero_id)).get("slug") or str(hero_id)
    base = f"/heroes/{slug}/"
    if pos == "all":
        return base
    hero = _hero_file(stats, hero_id)
    built = hero.get("positions") or {}
    if hero:  # same rule as the hero pages: one page per position the export has (position_min_games+); default sits at base
        return base if pos not in built or default_position(hero) == pos else f"{base}pos-{pos}/"
    h = _hero(stats, hero_id) or {}
    total = h.get("games") or 0
    if total and _games_at(h, pos) * 100.0 / total >= DEFAULT_SHARE:
        return base
    return f"{base}pos-{pos}/"


def _hero_file(stats: Stats, hero_id: str) -> dict:
    try:
        return stats.hero(str(hero_id)) or {}
    except Exception:  # noqa: BLE001 - fixtures without hero files
        return {}


def _block(stats: Stats, h: dict, pos: str) -> dict:
    """The hero file's build for one position ('all' included); {} when the export has none."""
    hero = _hero_file(stats, h["id"])
    return (hero.get("positions") or {}).get(pos) or {}


def clear_best(stats: Stats, block: dict) -> dict | None:
    """Highest-ΔW item row in that build that clearly helps (HEADLINE_BUYS+ buys, range above 0)."""
    rows = [r for r in block.get("items") or [] if r.get("dw5") is not None and (r.get("n") or 0) >= HEADLINE_BUYS and verdict(r) == "helps"]
    return max(rows, key=lambda r: r["dw5"]) if rows else None


def best_line(stats: Stats, build: dict, href: str) -> str:
    """The tile's "Top single buy" again inside the hero page's build details, which otherwise may not list a rarely bought item."""
    r = clear_best(stats, build)
    if not r:
        return ""
    return (f'<p class="hbtopitem"><span class="sub">Strongest single buy, any order</span> <a href="{e(href)}">{item_icon(stats, r["key"], 32, "")}'
            f'{e(stats.item_name(r["key"]))}</a> {dw_chip(r)} <span class="sub">from {r["n"]:,} {count_word()}</span>'
            f'<span class="sub hbtopnote">Picked from items with {HEADLINE_BUYS}+ {count_word()} that clearly help, counting every buy. '
            f'Numbers for one build order, buy slot or game state count only some {count_word()}, so they can be higher.</span></p>')


def _tile(stats: Stats, h: dict, pos: str) -> str:
    meta = stats.hero_meta(str(h["id"]))
    name = e(meta.get("name") or f"Hero {h['id']}")
    img = (f'<img class="hbportrait" src="{e(meta["img"])}" alt="" width="64" height="36" loading="lazy">'
           if meta.get("img") else '<span class="hbportrait none" aria-hidden="true"></span>')
    bi = h.get("best_item") or {}
    block = _block(stats, h, pos)
    # The best item is the one on the page the tile opens: on the all-roles list that is the hero's default position.
    hero = _hero_file(stats, h["id"])
    at = default_position(hero) if pos == "all" and hero else pos
    clear = clear_best(stats, _block(stats, h, at))
    role = ""
    if pos == "all" and at != "all" and len(set(hero.get("positions") or {}) - {"all"}) > 1:
        role = f' <span class="sub hbas">as {e(POS_NAME[at])}</span>'
    wr = h.get("wr") if pos == "all" else block.get("wr")
    if pos != "all" and not block:
        best = '<span class="hbbest"><span class="sub">Too few games here</span></span>'
    elif clear:
        best = (f'<span class="hbbest"><span class="sub">Top single buy</span> <span class="hbitem">{item_icon(stats, clear["key"], 32, "")}'
                f'<span class="hbiname">{e(stats.item_name(clear["key"]))}</span></span> {dw_chip(clear)}{role}</span>')
    elif bi.get("key") or pos != "all":  # no item clearly helps yet: say so rather than show a thin or unsure "best"
        best = '<span class="hbbest"><span class="sub">No clear top single buy yet</span></span>'
    else:
        best = '<span class="hbbest"><span class="sub">Top single buy: not enough games yet</span></span>'
    g = _games_at(h, pos)
    return (f'<a class="hbtile" href="{e(hero_link(stats, h["id"], pos))}">{img}<span class="hbtext">'
            f'<b class="hbname">{name}</b>{best}'
            f'<span class="sub">{plural(g, "games")}{"" if wr is None else f" · {pct(wr, 1)} win rate"}</span></span></a>')


def hero_grid(stats: Stats, pos: str) -> str:
    heroes = [h for h in (stats.index.get("heroes") or []) if _games_at(h, pos) > 0]
    heroes.sort(key=lambda h: -_games_at(h, pos))
    if not heroes:
        return '<p class="sub">No heroes with games at this position yet.</p>'
    return f'<div class="hbgrid">{"".join(_tile(stats, h, pos) for h in heroes)}</div>'


def _glance_row(stats: Stats, key: str, chip: str, sub: str = "", pages: set[str] | None = None) -> str:
    """pages: item keys that have a page (None = link every item)."""
    sub_html = f'<span class="sub">{sub}</span>' if sub else ""
    inner = f'{chip}{item_icon(stats, key, 36)}<span class="hbtext"><b>{e(stats.item_name(key))}</b>{sub_html}</span>'
    if pages is not None and key not in pages:
        return f'<li><span class="hbnolink">{inner}</span></li>'
    return f'<li><a href="{item_url(key)}">{inner}</a></li>'


def _list(rows: str) -> str:
    return f'<ul class="hbrows">{rows}</ul>' if rows else '<p class="sub">No clear item here yet.</p>'


def glance(stats: Stats, item_pages: set[str] | None = None, min_buys: int = 0) -> str:
    """min_buys: items under this many buys stay off both lists (the home page passes 500)."""
    items = [i for i in stats.index.get("items") or [] if (i.get("buys") or i.get("n") or 0) >= min_buys]
    by_key = {i["key"]: i for i in items}
    helps = [i for i in items if i.get("tier") == "solid" and (i.get("lo") or 0) > 0 and i.get("dw5") is not None]
    helps.sort(key=lambda i: -i["dw5"])
    left = "".join(_glance_row(stats, i["key"], dw_chip(i), "", item_pages) for i in helps[:GLANCE_N])
    right = ""
    for key in (stats.index.get("overrated") or [])[:GLANCE_N]:
        i = by_key.get(key)
        if not i:
            continue
        sub = f'win rate {pct(i.get("wr"))} · bought at {pct(i.get("w0"))}'
        right += _glance_row(stats, key, dw_chip(i), sub, item_pages)
    mock = '<p class="sub hbmocknote">Mock data while 7.42a games come in.</p>' if stats.mock else ""
    patch = e(str(stats.meta.get("patch", "")))
    return (f'<section class="hbglance"><div class="wrap"><h2>Patch {patch} at a glance</h2>{mock}'
            f'<div class="hbcols"><div><h3>Helps most</h3>{_list(left)}</div>'
            f'<div><h3>Overrated: win rate flatters it</h3>{_list(right)}</div></div></div></section>')


def head_assets() -> list[str]:
    return ["hb-base.css", "hb-index.css"]
