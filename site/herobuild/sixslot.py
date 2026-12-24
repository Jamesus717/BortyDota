"""Best 6-slot build: one pair of boots plus the 5 best full items for a hero (and position), in buy order.

Rules (all on the hero's own per-item rows, 5-minute ΔW):
- an item needs SOLID (100+) buys and a buy share of MIN_RATE% of this hero's games, so rare picks can't win;
- only full items (constants is_core): no consumables, no small components;
- a part is dropped when the hero commonly buys the item it builds into (Yasha when Manta is bought);
- one per family (Dagon 1-5, Necronomicon 1-3, Diffusal 1-2 count as one);
- Aghanim's Blessing is skipped (it doesn't take a slot);
- items bought in CORE_RATE% or more of games take slots first (30+ buys is enough), most bought first;
- boots: among those with MIN_RATE% share, the best by ΔW with 100+ buys that don't clearly hurt, else the
  least bad with 100+ buys; if no boots reach the share, the most bought boots;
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
    return 100.0 * r.get("n", 0) / games if games else 0.0


def _boots(build: dict) -> dict | None:
    every = [_row(build, r) for r in build.get("boots") or []]
    rows = [r for r in every if r.get("n", 0) >= data.SHOWN and _rate(build, r) >= MIN_RATE]
    if not rows:
        return max(every, key=lambda r: r.get("n", 0), default=None)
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

    chosen: list[dict] = []
    # passes: the common buys first, then solid picks by gain, then thin ones
    for floor, core in ((data.SHOWN, True), (data.SOLID, False), (data.SHOWN, False)):
        if floor < data.SOLID and not core and len(chosen) >= 3:
            break          # thin items only fill in when the hero has under 3 picks
        pool = [r for r in build.get("items") or [] if ok(r, floor) and r not in chosen
                and (not core or _rate(build, r) >= CORE_RATE)]
        # a part is never a slot when this hero commonly buys the item it builds into (Yasha -> Manta)
        bigs = {r["key"] for r in build.get("items") or [] if ok(r, data.SHOWN)}
        pool = [r for r in pool if not any(r["key"] in parts.get(b, ()) for b in bigs)]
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
    boots = _boots(build)
    six = chosen[:SLOTS] + ([boots] if boots else [])
    return sorted(six, key=lambda r: r.get("avg_min") if r.get("avg_min") is not None else 99)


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
            f'<span class="sub num">{data.plural(r.get("n", 0), "buys")} · {e(data.minute(r.get("avg_min")))}</span>'
            f'<span class="sub num">bought in {_rate(build, r):.0f}% of games</span></li>')
    link = f' <a href="{items_href}">See every item</a>.' if items_href else ""
    has_boots = any(_is_boots(build, r) for r in six)
    full = len(six) - (1 if has_boots else 0)
    thin = any(r.get("n", 0) < data.SOLID for r in six)
    buys = (f"{data.SOLID}+ buys where we have them; fewer are marked" if thin else f"{data.SOLID}+ buys each")
    why = (f'<p class="six-why">Why these: full items bought in at least {MIN_RATE:g}% of {e(name)} games ({buys}). '
           f'Items bought in {CORE_RATE:g}% or more get a slot first, whatever their ΔW; the other slots go to the '
           f'most win chance added (ΔW)'
           f'{f", plus boots (best ΔW at {MIN_RATE:g}% or more, else the most bought)" if has_boots else ""}. '
           f'A part is left out when the item it builds into is a common buy. Shown in the order they are usually '
           f'bought. Each number counts every buy of that item, so it can differ from the core build below, which '
           f'counts one exact order.{link}</p>')
    html = f'<ol class="six">{"".join(tiles)}</ol>{why}'
    size = "A full 6-slot inventory" if len(six) == SLOTS + 1 else f"{len(six)} of the 6 slots"
    what = f"{size} for {e(name)}, early to late: the common buys first, then the items that add the most win chance."
    return html, what


def _is_boots(build: dict, r: dict) -> bool:
    return any(b["key"] == r["key"] for b in build.get("boots") or [])
