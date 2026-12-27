"""Early builds for a hero too new for the main export, from web/public/stats/new_hero_items.json
(pipeline/export_new_hero.py). Only items whose range is clearly above zero are recommended; "Not sure yet" and
"Too few games" items are listed as what people buy, never as what to buy. Step ΔWs are never added up."""
from __future__ import annotations

import json
from html import escape as e
from pathlib import Path

from . import card, data

MOST_BOUGHT = 5        # rows in "Most bought"
START_BY = 10.0        # median minute: bought by then = "Start"
LATE_FROM = 25.0       # median minute: from then on = "Late"


def load(path: Path, hero_id: str) -> dict | None:
    """The export, or None when it is missing, unreadable, for another hero or has no items (holding page)."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or str(d.get("hero_id")) != str(hero_id) or not d.get("items"):
        return None
    return d


def _row(r: dict) -> dict:
    return {"n": r.get("n", 0) or 0, "dw5": r.get("dw5"), "lo": r.get("lo"), "hi": r.get("hi")}


def verdict(r: dict) -> str:
    """Same states as every other page (100+ buys for a verdict)."""
    return data.verdict(_row(r))


def helps(d: dict) -> list[dict]:
    return sorted((r for r in d["items"] if verdict(r) == "helps"), key=lambda r: -r["dw5"])


def hurts(d: dict) -> list[dict]:
    return sorted((r for r in d["items"] if verdict(r) == "hurts"), key=lambda r: r["dw5"])


def most_bought(d: dict, k: int = MOST_BOUGHT) -> list[dict]:
    return sorted(d["items"], key=lambda r: -(r.get("n") or 0))[:k]


def _mins(r: dict) -> float | None:
    m = r.get("median_min")
    return m if m is not None else r.get("avg_min")


def _name(stats, r: dict) -> str:
    return r.get("name") or stats.item_name(r["key"])


def _icon(stats, r: dict, back: str, pages: set, size: int = 52) -> str:
    inner = f'{data.item_icon(stats, r["key"], size, "")}<span class="hbq-name">{e(_name(stats, r))}</span>'
    if r["key"] in pages:
        return f'<a class="hbq-item" href="{e(card.item_href(r["key"], back))}">{inner}</a>'
    return f'<span class="hbq-item">{inner}</span>'


def ability_name(stats, key: str) -> str:
    """The game's name when the ability data has it, else the key in words ("bex_cosmic_horrors" -> "Cosmic Horrors")."""
    name = (stats.ability(key) or {}).get("name") or key
    if name != key:
        return name
    words = key.split("_")
    return " ".join(w.capitalize() for w in (words[1:] if len(words) > 1 else words))


def banner(d: dict) -> str:
    return (f'<p class="nh-early"><b>Early data:</b> {d["games"]:,} games so far, so these numbers will move.</p>')


def quick(stats, d: dict, back: str, pages: set) -> str:
    """Start / Core / Late from the items that clearly help, by the minute they are usually bought."""
    good = helps(d)
    if not good:
        return ('<section class="hbq" aria-labelledby="nh-q"><h2 id="nh-q">Early quick build</h2>'
                '<p class="hbq-lead">No item clearly helps yet. The lists below show what players buy, '
                'which is not the same as what wins.</p></section>')
    steps = {"Start": [], "Core": [], "Late": []}
    for r in sorted(good, key=lambda r: _mins(r) or 0):
        m = _mins(r) or 0
        steps["Start" if m < START_BY else "Late" if m >= LATE_FROM else "Core"].append(r)
    # Start / Core / Late as rows of wrapping cards (one strip of 13 narrow columns cut the names off at desktop)
    groups = []
    for label, rows in steps.items():
        if not rows:
            continue
        lis = "".join(f'<li class="hbq-step">{card._kicker("", _mins(r))}{_icon(stats, r, back, pages)}'
                      f'{card._verdict_line(_row(r))}{card._range(_row(r), data.count_word())}</li>' for r in rows)
        groups.append(f'<div class="nhq-g"><h3 class="nhq-h">{label}</h3><ol class="nhq-row">{lis}</ol></div>')
    ex = good[0]
    example = (f'<p class="hbq-dw"><b>ΔW</b> = win chance gained in the 5 minutes after you buy an item. Example: '
               f'{e(_name(stats, ex))} shows <b class="num">{e(data.dwp(data.dw_shown(ex["dw5"])))}</b>, so a game you had a '
               f'50% chance to win becomes about <b class="num">{50 + data.dw_shown(ex["dw5"]):.1f}%</b>. '
               f'<a href="/how-dw-works/">How ΔW works</a></p>')
    return ('<section class="hbq" aria-labelledby="nh-q"><h2 id="nh-q">Early quick build</h2>'
            '<p class="hbq-lead">Only items whose likely range is clearly above zero so far, in the order they are '
            'usually bought. Each item stands on its own numbers.</p>'
            f'{answer(stats, d, steps, back, pages)}<div class="nhq">{"".join(groups)}</div>{example}</section>')


def answer(stats, d: dict, steps: dict, back: str, pages: set) -> str:
    """The first answer: the first Core item that clearly helps (else the first that does), when, why, how sure."""
    r = (steps.get("Core") or steps.get("Start") or steps.get("Late") or [None])[0]
    if not r:
        return ""
    row, m = _row(r), _mins(r)
    href = card.item_href(r["key"], back) if r["key"] in pages else ""
    name = e(_name(stats, r))
    link = f'<a href="{e(href)}">{name}</a>' if href else name
    when = f'<span class="ans-when num">~{round(m)} min <span>(median buy time)</span></span>' if m is not None else ""
    why = (f'{data.dw_chip(row, big=True)} <b>Clearly helps so far:</b> linked to <b class="num">{e(data.dwp(r.get("dw5")))}</b> '
           f'win chance in the 5 minutes after the buy (likely {e(data.dw_range(row["lo"], row["hi"]))}, '
           f'{row["n"]:,} {data.count_word()}).')
    patch = str((getattr(stats, "meta", None) or {}).get("patch", ""))
    ev = card._evidence([("Games", f'{d.get("games", 0):,}', "")] + ([("Patch", patch, "")] if patch else [])
                        + [("Confidence", "Early data: numbers will move", "thin")])
    return (f'<div class="ans hud nh-ans"><div><p class="ans-k"><b>Build next</b>, early data</p>'
            f'<div class="ans-next">{data.item_icon(stats, r["key"], 72).replace('loading="lazy"', 'fetchpriority="high"', 1)}<p class="ans-item">{link}{when}</p></div>'
            f'<p class="ans-why">{why}</p></div>'
            f'<div class="ans-side"><p class="thinbox"><b>New hero, few games.</b> Only items whose whole likely range '
            f'is above zero are listed as a build. Nothing is split by role or game state yet.</p></div>{ev}</div>')


def _list(stats, rows: list[dict], back: str, pages: set) -> str:
    lis = "".join(f'<li>{_icon(stats, r, back, pages, 32)}<span class="nh-dw">{data.dw_chip(_row(r))}'
                  f'<span class="hbq-word v-{verdict(r)}" aria-hidden="true">{data.VERDICT_LABEL[verdict(r)]}</span></span>'
                  f'<span class="sub num">{e(_detail(r))}</span></li>' for r in rows)
    return f'<ul class="nh-items">{lis}</ul>'


def _detail(r: dict) -> str:
    bits = []
    if verdict(r) != "thin":
        bits.append(f"likely {data.dw_range(r['lo'], r['hi'])}")
    else:
        bits.append("too few games for a verdict")
    bits.append(f"{r.get('n', 0):,} {data.count_word()}")
    m = _mins(r)
    if m is not None:
        bits.append(f"~{round(m)} min")
    return " · ".join(bits)


def lists(stats, d: dict, back: str, pages: set) -> str:
    out = []
    good, bad = helps(d), hurts(d)
    if good:
        out.append(f'<h2>Clearly helps</h2>{_list(stats, good, back, pages)}')
    if bad:
        out.append(f'<h2>Clearly hurts</h2>{_list(stats, bad, back, pages)}')
    most = most_bought(d)
    if most:
        out.append('<h2>Most bought</h2><p class="hbq-lead">What players buy most. Most bought is not the same as best: '
                   'read the verdict next to each.</p>' + _list(stats, most, back, pages))
    first = [r for r in d.get("first_core") or [] if (r.get("n") or 0) >= (d.get("rules") or {}).get("first_core_min_games", 10)]
    if first:
        top = first[0]
        out.append(f'<p class="nh-first">Most bought first core item: <b>{e(_name(stats, top))}</b> '
                   f'<span class="num">({top["n"]:,} games)</span>. Verdict: {e(data.VERDICT_LABEL[verdict(top)])}.</p>')
    return f'<section class="nh-lists">{"".join(out)}</section>' if out else ""


def skills(stats, d: dict) -> str:
    orders = ((d.get("skills") or {}).get("max_order") or [])[:2]
    if not orders:
        return ""
    lis = "".join(
        f'<li><b>{e(" › ".join(ability_name(stats, k) for k in o["order"]))}</b> '
        f'<span class="sub num">{data.pct(o.get("share"))} of games ({o.get("n", 0):,})</span></li>' for o in orders)
    return f'<section class="nh-skills"><h2>Skill order: max first</h2><ol>{lis}</ol></section>'


def render(stats, d: dict, back: str, pages: set) -> str:
    return banner(d) + quick(stats, d, back, pages) + lists(stats, d, back, pages) + skills(stats, d)
