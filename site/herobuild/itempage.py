"""Item page section: "When to buy {Item}" plus best/worst heroes and core slot.

render(stats, key) -> HTML ("" if the item has no file). The lead wires it in and links head_assets().
Reuses timing.py (chart, verdict, numbers, context) and data.py (chip, icon). ΔW leads; win rate is only
in the timing chart/table. Missing fields never raise.
"""
from __future__ import annotations

from html import escape as e

from herobuild import data, timing
from herobuild.data import Stats, dw_chip, item_icon, minute

ORDINAL = {1: "1st", 2: "2nd", 3: "3rd"}


def head_assets() -> list[str]:
    return ["hb-base.css", "hb-timing.css", "hb-item.css"]


def _hero_cell(stats: Stats, hero_id: object) -> str:
    meta = stats.hero_meta(str(hero_id)) or {}
    name = e(meta.get("name") or f"Hero {hero_id}")
    img = (f'<img class="hicon" src="{e(meta["img"])}" alt="" width="48" height="27" loading="lazy">'
           if meta.get("img") else "")
    if not meta.get("slug"):
        return f'<span class="hcell">{img}<span>{name}</span></span>'
    return f'<a class="hcell" href="/heroes/{e(meta["slug"], quote=True)}/">{img}<span>{name}</span></a>'


def _hero_table(stats: Stats, title: str, rows: list[dict], dw_head: str = "ΔW",
                empty: str = "Not enough games yet.") -> str:
    rows = sorted(rows, key=lambda r: (r.get("n") or 0) < data.SOLID)  # rows with a verdict first, order kept
    if not rows:
        return f'<div class="ihero"><h3>{e(title)}</h3><p class="tempty">{e(empty)}</p></div>'
    body = "".join(
        f'<tr><th scope="row">{_hero_cell(stats, r.get("hero"))}</th>'
        f'<td class="dwc">{dw_chip(r)}</td><td class="num">{(r.get("n") or 0):,}</td></tr>' for r in rows)
    return (f'<div class="ihero"><h3>{e(title)}</h3><table><thead><tr><th scope="col">Hero</th>'
            f'<th scope="col">{dw_head}</th><th scope="col">Buys</th></tr></thead><tbody>{body}</tbody></table></div>')


STATE_RULE = {"behind": ("Bought while behind", "over 3,000 net worth behind"),
              "even": ("Bought while even", "within 3,000 net worth"),
              "ahead": ("Bought while ahead", "over 3,000 net worth ahead")}


def _state_split(rows: list[dict], level: int = 3) -> str:
    """The item bought while behind, even or ahead, in words: ΔW, verdict, likely range and buys."""
    by = {r.get("state"): r for r in rows}
    cells = []
    for key, (label, rule) in STATE_RULE.items():
        r = by.get(key)
        if not r or r.get("dw5") is None:
            continue
        if level == 2 and data.verdict(r) == "thin":
            continue  # the top of the page only shows answers the data can support
        v = data.verdict(r)
        word = {"helps": "Clearly helps", "hurts": "Clearly hurts", "unsure": "Not sure yet", "thin": "Too few buys to say"}[v]
        rng = (f", likely {data.dw_range(r['lo'], r['hi'])}"
               if v != "thin" and r.get("lo") is not None and r.get("hi") is not None else "")
        cells.append(f'<li class="v-{v}"><span class="istate-l">{label}</span> <b class="num">{data.dwp(r["dw5"])}</b> win chance'
                     f'<span class="istate-v">{word}{rng}</span><span class="sub">{(r.get("n") or 0):,} buys, {rule}</span></li>')
    if not cells:
        return ""
    return f'<h{level} class="istate-h">Behind, even or ahead</h{level}><ul class="istate">{"".join(cells)}</ul>'


def _clear_split(rows: list[dict]) -> bool:
    """True when at least one of behind / even / ahead clearly helps or clearly hurts: only then is it an answer
    worth the top of the page. Otherwise it stays with the detail."""
    return any(r and r.get("dw5") is not None and data.verdict(r) in ("helps", "hurts") for r in rows)


def _slot_dw(r: dict) -> str:
    if (r.get("n") or 0) < data.SOLID:
        return f'<span class="sub">{data.dwp(r.get("dw5"))}, too few buys</span>'
    return f'<b>{data.dwp(r.get("dw5"))}</b>'


def _by_order(rows: list[dict]) -> str:
    rows = [r for r in rows if r.get("order") in ORDINAL]
    if not rows:
        return ""
    body = "".join(
        f'<tr><th scope="row">{ORDINAL[r["order"]]} core item</th><td class="num">{(r.get("n") or 0):,}</td>'
        f'<td class="num">{_slot_dw(r)}</td></tr>' for r in rows)
    return ('<div class="iorder"><h3>By core slot</h3><table><thead><tr><th scope="col">Bought as</th>'
            '<th scope="col">Buys</th><th scope="col">ΔW</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _open(table: str) -> str:
    """The by-minute numbers show without a tap on the item page."""
    return table.replace('<details class="tnums">', '<details class="tnums" open>', 1)


def _page_heroes(stats: Stats, item: dict, key: str) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    """The rows behind the "when to buy" hero tables, then the ones they list: helps most, least, too close."""
    heroes = item.get("heroes") or {}
    best, worst = heroes.get("best") or [], heroes.get("worst") or []
    rows = data.common_rows([r for r in stats.item_heroes(key)
                             if (r.get("n") or 0) >= data.SOLID and r.get("dw5") is not None])[0] or best + worst
    best, worst, close = data.split_clear(sorted(rows, key=lambda r: -(r.get("dw5") or 0)), 5,
                                          lambda r: data.verdict(r) in ("helps", "hurts"))
    close.sort(key=lambda r: (stats.hero_meta(str(r.get("hero"))) or {}).get("name") or "")
    return rows, best, worst, close


def render(stats: Stats, key: str, split: bool = True) -> str:
    """split: False when the page's top block shows behind / even / ahead (it does only when one state is clear)."""
    item = stats.item_file(key)
    if not item:
        return ""
    name = stats.item_name(key)
    ov = dict(item)
    ov["n"] = item.get("buys", item.get("n", 0))
    med = item.get("median_min")
    meta = f'<span class="sub">median buy {e(minute(med))}</span>' if med is not None else ""
    head = (f'<header class="ihead">{item_icon(stats, key, 48)}<h2>When to buy {e(name)}</h2>'
            f'{dw_chip(ov, big=True)}{meta}</header>{_state_split(item.get("context") or []) if split or not _clear_split(item.get("context") or []) else ""}')
    order = _by_order(item.get("by_order") or [])
    if not [b for b in (item.get("timing") or []) if b.get("tier") != "too_few"]:
        timing_html = '<p class="tempty">Not enough games to read timing yet.</p>'
    else:
        text = timing.verdict_text(item)
        label = f"{name}: {text}. ΔW by the minute bought."
        # chart and core slots beside the by-minute numbers on wide screens (hb-item.css .iwhen)
        timing_html = (f'<p class="tverdict">{e(text)}</p><div class="iwhen"><div class="iwhen-a">{timing.svg_chart(item, label)}'
                       f'{order}</div>{_open(timing.numbers_table(item))}</div>')
        order = ""
    rows, best, worst, close = _page_heroes(stats, item, key)
    note = ""
    empty = f"No {'other ' if best or worst else ''}hero has a clear result yet." if rows else "Not enough games yet."
    if item.get("heroes_rare"):
        note = (f"No hero with {data.SOLID}+ buys gets this in {data.LIST_MIN_RATE:.0f}% of games or more, "
                "so these lists include heroes who rarely buy it.")
    elif all(r.get("buy_rate") is None for r in stats.item_heroes(key)):
        note = data.NO_RATE
    elif any(r.get("buy_rate") is not None for r in best):
        note = f"Only heroes who buy it in {data.LIST_MIN_RATE:.0f}% of games or more."
    note = f'<p class="sub">{note}</p>' if note else ""
    tables = (f'{note}<div class="iheroes">{_hero_table(stats, "Heroes where it helps most", best, "ΔW (win chance added)", empty)}'
              f'{_hero_table(stats, "Heroes where it helps least", worst, empty=empty)}</div>')
    if close:
        tables += data.close_group(len(close), "None of these has a clear result yet. Listed A to Z.",
                                   f'<div class="iheroes">{_hero_table(stats, "Heroes", close)}</div>')
    return f'<section class="hbitem" id="when">{head}{timing_html}{tables}{order}</section>'


def clear_heroes(stats: Stats, item: dict, key: str, k: int = 3) -> list[dict]:
    """Heroes where the item clearly helps (100+ buys, whole likely range above 0), biggest ΔW first.
    Only heroes who often buy it (data.common_rows), unless none does. Heroes under HEADLINE_BUYS only count when no hero has that many."""
    rows = stats.item_heroes(key) or (item.get("heroes") or {}).get("best") or []
    rows = data.common_rows(rows)[0]
    sure = [r for r in rows if r.get("dw5") is not None and data.verdict(r) == "helps"]
    sure = [r for r in sure if (r.get("n") or 0) >= data.HEADLINE_BUYS] or sure
    return sorted(sure, key=lambda r: -r["dw5"])[:k]


def _likely(r: dict) -> str:
    if r.get("lo") is None or r.get("hi") is None:
        return ""
    return f"likely {data.dw_range(r['lo'], r['hi'])}"


def hero_list(stats: Stats, item: dict, key: str) -> str:
    """The heroes the item clearly helps, as a list. "" when there are none."""
    rows = "".join(
        f'<li>{_hero_cell(stats, r.get("hero"))} {dw_chip(r)}'
        f'<span class="sub num">{_likely(r)}, {(r.get("n") or 0):,} buys</span></li>' for r in clear_heroes(stats, item, key))
    return f'<ul class="iclear">{rows}</ul>' if rows else ""


def first_line(stats: Stats, key: str, full: bool = True) -> str:
    """One line under the h1: usual buy minute, minutes it helps, who buys it most and the hero it helps most.
    Each part is a number the page shows below; a part without data is left out. "" when there are none.
    full: False on a page without the all-heroes table, so only heroes in its "when to buy" tables are named."""
    item = stats.item_file(key)
    if not item:
        return ""
    parts = []
    if item.get("median_min") is not None:
        parts.append(f"Usually bought at {round(item['median_min'])} min.")
    win = data.good_window(item)
    if win.get("from") is not None and win.get("to") is not None:
        parts.append(f"Clearly helps bought {round(win['from'])} to {round(win['to'])} min.")

    def name(r: dict) -> str:
        return (stats.hero_meta(str(r.get("hero"))) or {}).get("name") or ""

    def top(rows: list[dict]) -> list[dict]:
        return sorted((r for r in rows if r.get("n") and name(r)), key=lambda r: -r["n"])[:3]

    every = stats.item_heroes(key)
    most = top(every) if full else top([r for part in _page_heroes(stats, item, key)[1:] for r in part])
    if most:
        # a hero left out of the tables may have more buys: then say which heroes are compared
        lead = "Most buys" if [r["n"] for r in most] == [r["n"] for r in top(every)] else "Most buys of the heroes below"
        parts.append(f"{lead}: {e(', '.join(name(r) for r in most))}.")
    best = clear_heroes(stats, item, key, k=1)
    if best and name(best[0]):
        parts.append(f"Works best on {e(name(best[0]))}.")
    return f'<p class="ifirst">{" ".join(parts)}</p>' if parts else ""


def _best_on(stats: Stats, item: dict, key: str, anchor: str, total: int) -> str:
    rates = [r for r in stats.item_heroes(key) if r.get("buy_rate") is not None]
    often = (f" Only heroes who buy it in {data.LIST_MIN_RATE:.0f}% of games or more."
             if rates and not data.common_rows(rates)[1] else "" if rates else f" {data.NO_RATE}")
    body = hero_list(stats, item, key) or '<p>No hero clearly stands out yet.</p>'
    if anchor == "#by-hero" and total > 8:  # over 8 rows the table has a filter box (build_site.py)
        more = f'</p><a class="inext" href="{anchor}" data-find="item-table">Not your hero? Search all {total}</a>'
    else:
        more = f' <a href="{anchor}">{"All heroes" if anchor == "#by-hero" else "Best and worst heroes"}</a></p>'
    return (f'<div><h2>Heroes it clearly helps</h2>{body}'
            f'<p class="sub">The all-heroes number is not true of every hero.{often}{more}'
            '<a class="inext" href="/draft/">Facing a draft? Open counter build</a></div>')


def _best_when(item: dict) -> str:
    win = data.good_window(item)
    if win.get("from") is None or win.get("to") is None:
        return ""
    n = sum(b.get("n") or 0 for b in item.get("timing") or [] if b["from"] >= win["from"] and b["to"] <= win["to"])
    buys = f' <span class="num">{n:,} buys</span> in that window.' if n else ""
    return (f'<div><h2>When it has helped</h2><p>Clearly helps when bought between <b class="num">{round(win["from"])} and '
            f'{round(win["to"])} min</b>.{buys}</p>'
            '<p class="sub">A pattern in past games, not a minute to aim for. <a href="#when">Chart and numbers</a></p></div>')


def top_block(stats: Stats, key: str, heroes_anchor: str = "#by-hero", total: int = 0) -> str:
    """The answer first: verdict, ΔW explained with this item's own numbers, then heroes, timing and
    behind / even / ahead, each only when the data supports it. "" without an item file."""
    item = stats.item_file(key)
    if not item or item.get("dw5") is None:
        return ""
    ov = dict(item)
    ov["n"] = item.get("buys", item.get("n", 0))
    v = data.verdict(ov)
    small = "smaller sample" if v != "thin" and ov["n"] < data.HEADLINE_BUYS else ""  # same rule and words as the games report
    nums = " · ".join(x for x in (_likely(ov) if v != "thin" else "", f"{ov['n']:,} buys", small) if x)
    eg = ""
    if item.get("w0") is not None:
        moved = "higher" if item["dw5"] >= 0 else "lower"
        eg = (f'<p class="iv-eg">ΔW is not win rate. Example: buyers had a {item["w0"]:.1f}% chance to win when they bought '
              f'it. Five minutes later that chance was {abs(item["dw5"]):.1f} points {moved} on average: a ΔW of {data.dwp(item["dw5"])}. '
              '<a href="/how-dw-works/">How ΔW works</a></p>')
    late = ""
    if item.get("pays_off_late") and item.get("dw_end_adj") is not None:  # contract v1.3
        rng = (f" (likely {data.dw_range(item['end_lo'], item['end_hi'])})"
               if item.get("end_lo") is not None and item.get("end_hi") is not None else "")
        late = (f'<p class="ilate"><span class="latebadge">Pays off late</span> Counted until the game ends it adds '
                f'{data.dwp(item["dw_end_adj"])}{rng}, more than its first 5 minutes show.</p>')
    answers = _best_on(stats, item, key, heroes_anchor, total) + _best_when(item)
    ctx = item.get("context") or []
    split = _state_split(ctx, level=2) if _clear_split(ctx) else ""
    return (f'<div class="itop"><p class="iv v-{v}"><b class="num">{data.dwp(item["dw5"])}</b> <span>win chance added (ΔW)</span> '
            f'<span class="v {v}">{data.VERDICT_LABEL[v]}</span></p>'
            f'<p class="iv-sub num">{nums}. All heroes, any time in the game, 5 minutes after the buy.</p>{late}'
            f'<div class="ians">{answers}</div>{split}{eg}</div>')
