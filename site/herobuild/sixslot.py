"""Best 6-slot build: one pair of boots plus the 5 best full items for a hero (and position), in buy order.

Rules (all on the hero's own per-item rows, 5-minute ΔW):
- an item needs SOLID (100+) buys and a buy share of MIN_RATE% of this hero's games, so rare picks can't win;
- only full items (constants is_core): no consumables, no small components;
- never both a part and an item built from it (boots included): the part is left out only when that item is listed;
- one per family (Dagon 1-5, Necronomicon 1-3, Diffusal 1-2 count as one);
- Aghanim's Blessing is skipped (it doesn't take a slot);
- items bought in CORE_RATE% or more of games take slots first (30+ buys is enough), most bought first;
- boots: among those with MIN_RATE% share, the best by ΔW with 100+ buys that don't clearly hurt, else the
  least bad with 100+ buys; if no boots reach the share, no boots slot;
- items under 100 buys only fill in when fewer than 3 solid items exist (and are marked);
- the other slots are ranked: "clearly helps" first, then "not sure yet", then "clearly hurts"; ties by ΔW.
"""
from __future__ import annotations

import json
import re
from html import escape as e
from pathlib import Path

from . import data
from .data import Stats

MIN_RATE = 10.0           # % of this hero's games that buy the item
CORE_RATE = 50.0          # bought this often = takes a slot first
SLOTS = 5                 # plus boots = 6
SKIP = {"ultimate_scepter_2"}
_RANK = {"helps": 0, "unsure": 1, "hurts": 2, "thin": 3}
_PARTS_FILE = Path(__file__).with_name("item_parts.json")
_parts_cache: dict[str, set[str]] | None = None


def family(key: str) -> str:
    return re.sub(r"_\d$", "", key)


def parts_map(stats: Stats | None = None) -> dict[str, set[str]]:
    """item -> every tracked item that builds into it. Uses the export's constants `components` when present
    (contract v1.3+), else the bundled item_parts.json."""
    global _parts_cache
    items = (getattr(stats, "const", None) or {}).get("items") or {}
    if any("components" in v for v in items.values()):
        def walk(k: str, seen: set[str]) -> set[str]:
            for p in items.get(k, {}).get("components") or []:
                if p not in seen:
                    seen.add(p)
                    walk(p, seen)
            return seen
        return {k: walk(k, set()) for k in items}
    if _parts_cache is None:
        raw = json.loads(_PARTS_FILE.read_text(encoding="utf-8")).get("parts", {})
        _parts_cache = {k: set(v) for k, v in raw.items()}
    return _parts_cache


def _row(build: dict, r: dict) -> dict:
    return data.item_row(build, r["key"]) or r


def _rate(build: dict, r: dict) -> float:
    if r.get("buy_rate") is not None:
        return float(r["buy_rate"])
    games = build.get("games") or 0
    rate = 100.0 * r.get("n", 0) / games if games else 0.0
    share = r.get("share")      # a boots row: % of games with a buyer, while n also counts second copies
    return float(share) if share is not None and share < round(rate, 1) else rate


def boots_pick(build: dict) -> dict | None:
    every = [_row(build, r) for r in build.get("boots") or []]
    rows = [r for r in every if r.get("n", 0) >= data.SHOWN and _rate(build, r) >= MIN_RATE]
    if not rows:
        return None
    ok = [r for r in rows if r.get("n", 0) >= data.SOLID and r.get("dw5") is not None and data.verdict(r) != "hurts"]
    if ok:
        return max(ok, key=lambda r: r["dw5"])
    solid = [r for r in rows if r.get("n", 0) >= data.SOLID and r.get("dw5") is not None]
    return max(solid, key=lambda r: r["dw5"]) if solid else max(rows, key=lambda r: r.get("n", 0))  # least bad


def pick(stats: Stats, build: dict) -> list[dict]:
    """Up to 6 item rows (boots included), sorted by average buy minute."""
    parts = parts_map(stats)
    boot_keys = {r["key"] for r in build.get("boots") or []}

    def ok(r: dict, floor: int) -> bool:
        k = r["key"]
        return (stats.item(k).get("is_core") and k not in boot_keys and not k.startswith("travel_boots")
                and k not in SKIP and r.get("dw5") is not None and r.get("n", 0) >= floor and _rate(build, r) >= MIN_RATE)

    boots = boots_pick(build)
    in_boots = parts.get(boots["key"], set()) if boots else set()      # Guardian Greaves already holds a Mekansm
    chosen: list[dict] = []
    # passes: the common buys first, then solid picks by gain, then thin ones
    for floor, core in ((data.SHOWN, True), (data.SOLID, False), (data.SHOWN, False)):
        if floor < data.SOLID and not core and len(chosen) >= 3:
            break          # thin items only fill in when the hero has under 3 picks
        pool = [r for r in build.get("items") or [] if ok(r, floor) and r not in chosen
                and r["key"] not in in_boots and (not core or _rate(build, r) >= CORE_RATE)]
        pool.sort(key=(lambda r: -_rate(build, r)) if core else (lambda r: (_RANK[data.verdict(r)], -r["dw5"])))
        for r in pool:
            if len(chosen) >= SLOTS:
                break
            k = r["key"]
            if any(family(c["key"]) == family(k) for c in chosen):
                continue
            if any(k in parts.get(c["key"], ()) for c in chosen):
                continue          # a part of an item we already have
            chosen = [c for c in chosen if c["key"] not in parts.get(k, ())]  # the bigger item replaces its parts
            chosen.append(r)
        if len(chosen) >= SLOTS:
            break
    if boots and any(boots["key"] in parts.get(c["key"], ()) for c in chosen):
        boots = None          # an item already holds these boots (Guardian Greaves over Arcane Boots)
    six = chosen[:SLOTS] + ([boots] if boots else [])
    mins = {r["key"]: data.buy_minute(build, r)[0] for r in six}   # the minute the tile shows
    return sorted(six, key=lambda r: mins[r["key"]] if mins[r["key"]] is not None else 99)


def render(stats: Stats, build: dict, name: str, items_href: str | None) -> tuple[str, str]:
    """(html, what-line) for the Best 6-slot block, or ("", "") if there's nothing to show."""
    six = pick(stats, build)
    if len(six) < 3:
        return "", ""
    tiles = []
    for i, r in enumerate(six, 1):
        k = r["key"]
        tiles.append(
            f'<li class="six-i"><span class="six-n" aria-hidden="true">{i}</span>{data.item_icon(stats, k, 56)}'
            f'<span class="six-name">{e(stats.item_name(k))}</span>{data.dw_chip(r)}'
            f'<span class="sub num">{data.plural(r.get("n", 0), data.count_word())}, any order · {e(data.buy_minute_text(build, r))}</span>'
            f'<span class="sub num">bought in {_rate(build, r):.0f}% of games</span></li>')
    link = f' <a href="{items_href}">See every item</a>.' if items_href else ""
    has_boots = any(_is_boots(build, r) for r in six)
    thin = any(r.get("n", 0) < data.SOLID for r in six)
    parts = parts_map(stats)
    upgraded = any(b["key"] in parts.get(r["key"], ()) for b in build.get("boots") or [] for r in six)
    if has_boots:
        boot_note = f"Boots are picked by ΔW from pairs bought in {MIN_RATE:g}% or more of games."
    elif upgraded and boots_pick(build):
        boot_note = "No separate boots are listed: an item here is built from them."
    else:
        boot_note = f"No boots are listed: none reach {MIN_RATE:g}% of games with {data.SHOWN}+ {data.count_word()}."
    buys = (f"{data.SOLID}+ {data.count_word()} where we have them; fewer are marked" if thin else f"{data.SOLID}+ {data.count_word()} each")
    why = (f'<p class="six-why">Why these: full items bought in at least {MIN_RATE:g}% of {e(name)} games ({buys}). '
           f'Small early items, like Wraith Band or Soul Ring, are not counted. Of the rest, those bought in '
           f'{CORE_RATE:g}% or more get a slot first, whatever their ΔW (the most bought win if they '
           f'don\'t all fit); the other slots go to items that clearly help, then ones not sure yet, each by win '
           f'chance added (ΔW). {boot_note} A part is left out when an item built from it is listed. Shown in the order they are usually '
           f'bought. Each number counts every buy of that item, so it can differ from the core build below, which '
           f'counts one exact order.{link}</p>')
    html = f'<ol class="six">{"".join(tiles)}</ol>{why}'
    size = "A full 6-slot inventory" if len(six) == SLOTS + 1 else f"{len(six)} of the 6 slots"
    what = f"{size} for {e(name)}, early to late: the common buys first, then other picks ranked by win chance added."
    return html, what


def _is_boots(build: dict, r: dict) -> bool:
    return any(b["key"] == r["key"] for b in build.get("boots") or [])
