"""Shared HTML helpers: verdict tags, bars, stat cells, tables, page text and data-window notes."""
from __future__ import annotations

from datetime import date
import functools
import json
from pathlib import Path

from herobuild import data as hb
from .config import DEFAULT_STALE_DAYS, FRESHNESS_CONFIG, GLOSSARY_PATH, ITEM_BLURBS, LABEL, MIN, cfg, e


def signed(v: float, d: int = 1) -> str:
    v = round(v, d)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.{d}f}"


def verdict(s: dict) -> str:
    if s["n"] < MIN or s["lo"] is None or s["hi"] is None:
        return "thin"
    return "helps" if s["lo"] > 0 else "hurts" if s["hi"] < 0 else "unsure"


def gl(slug: str, text: str) -> str:
    """Plain link to a glossary entry. Works with JS off. Use inside running text only (not table headers)."""
    return f'<a class="gl" href="{GLOSSARY_PATH}#{slug}">{text}</a>'


def vtag(v: str) -> str:
    return f'<span class="v {v}">{LABEL[v]}</span>'


def bar(s: dict, scale: float, v: str) -> str:
    def x(val: float) -> float:
        return 50 + max(-scale, min(scale, val)) / scale * 50
    left, right = x(min(s["dw"], 0)), x(max(s["dw"], 0))
    ci = ""
    if s["lo"] is not None:
        ci = f'<span class="ci" style="left:{x(s["lo"]):.1f}%;width:{x(s["hi"]) - x(s["lo"]):.1f}%"></span>'
    return (f'<div class="bar" aria-hidden="true"><span class="z"></span>'
            f'<span class="f {v}" style="left:{left:.1f}%;width:{right - left:.1f}%"></span>{ci}</div>')


def ad(slot: str) -> str:
    if cfg["ads_enabled"]:
        return f'<div class="ad-slot" data-ad-slot="{slot}"></div>'
    if cfg["show_ad_placeholders"]:
        return f'<div class="ad-slot preview" data-ad-slot="{slot}">Ad slot: {slot}</div>'
    return f"<!-- ad slot: {slot} -->"


# The one label for anything only founders get (draft limit, games report, ads, locked price).
FOUNDER_BADGE = '<span class="founder-tag"><span class="vm vm-star" aria-hidden="true">★</span> Founder</span>'


def explainer(five: bool = True) -> str:
    """five: the page's numbers are the 5-minute window (the build data). False only on old-data fallback pages,
    which measure until the item is upgraded, sold or the game ends."""
    later = "5 minutes later" if five else "again when they upgrade it, sell it, or the game ends"
    window = "in the 5 minutes after the buy" if five else "while the item was held"
    return f"""<p class="explain"><strong>Why not win rate?</strong> Good items get bought by teams that are already winning,
so their win rate flatters them. We measure the buyer's chance to win when they buy the item, and {later}.
The difference is <strong>ΔW</strong>: win chance gained {window}, vs where the buyer already was.
It's a strong signal, not proof the item caused the win.</p>"""


def item_blurb(key: str, it: dict) -> str:
    text = ITEM_BLURBS.get(key) or (f"{it['cost']:,} gold." if it.get("cost") else "")
    return f'<span class="ib">{e(text)}</span>' if text else ""


def item_url(key: str) -> str:
    return f"/items/{key.replace('_', '-')}/"


@functools.lru_cache
def row_aliases(site: Path) -> dict[str, list[str]]:
    """The nickname list, read once for the table rows. search_aliases() is what checks it."""
    return json.loads((site / "search_aliases.json").read_text(encoding="utf-8"))


def edge(v: float) -> str:
    """A range end: one that would print as 0.0 gets a second decimal, so it can't look like it touches zero."""
    return signed(v, 2 if v and round(v, 1) == 0 else 1)


def span(lo: float, hi: float) -> str:
    """A ΔW range, "lo% to hi%". A narrow range whose ends would print the same gets a second decimal."""
    if signed(lo) == signed(hi) and lo != hi:
        return f"{signed(lo, 2)}% to {signed(hi, 2)}%"
    return f"{edge(lo)}% to {edge(hi)}%"


def stat_cells(s: dict, scale: float, v: str) -> str:
    rng = span(s["lo"], s["hi"]) if s["lo"] is not None else "–"
    return f"""<td class="col-bar">{bar(s, scale, v)}</td>
<td class="r col-dw"><span class="dw">{hb.dwp(s['dw'])}</span><br><span class="range">{rng}</span></td>
<td class="r col-wr">{s['wr']:.1f}%<br><span class="range">bought at {s['w0']:.0f}%</span></td>
<td class="r col-n">{s['n']:,}</td></tr>"""


def row_word(r: dict) -> str:
    """The word for a row's n. Rows from the 7.42a export carry "word"; site.json and draft.json rows are raw buys."""
    return r.get("word", "buys")


def table(first: str, rows: str, table_id: str = "", dw_label: str = "ΔW", head: str = "buys") -> str:
    id_attr = f' id="{table_id}"' if table_id else ""
    return f"""<div class="table-wrap"{id_attr}><table>
<thead><tr><th scope="col">{first}</th><th scope="col" class="col-bar">Win chance added (line = likely range)</th>
<th scope="col" class="r">{dw_label}</th><th scope="col" class="r col-wr">Win rate</th><th scope="col" class="r">{head.title()}</th></tr></thead>
<tbody>{rows}</tbody></table></div>"""


def table_tools(table_id: str, noun: str, search: bool = False, more: str | None = None) -> str:
    """Filter and sort bar. Hidden until site.js wakes it, so no-JS pages stay clean.
    more: put the sort menu, after this markup, in a "More filters" fold (closed on phones)."""
    chips = "".join(f'<button type="button" data-v="{k}" aria-pressed="{"true" if k == "all" else "false"}">{label}</button>'
                    for k, label in (("all", "All"), ("helps", "Helps"), ("hurts", "Hurts"), ("unsure", "Not sure"), ("thin", "Too few")))
    box = (f'<label class="tool-search"><span class="sr">Filter {noun}</span>'
           f'<input type="search" placeholder="Filter {noun}" autocomplete="off"></label>') if search else ""
    sort = """<label class="tool-sort"><span class="faint">Sort</span><select>
<option value="dw:1">Most win chance added</option><option value="dw:-1">Least win chance added</option>
<option value="wr:1">Highest win rate</option><option value="n:1">Most bought</option></select></label>"""
    count = '<span class="faint num" data-count aria-live="polite"></span>'
    tail = f"{sort}\n{count}" if more is None else f"""{count}
<details class="ifold more-filters"><summary>More filters <span data-on></span></summary><div class="more-body">{more}
{sort}</div></details>"""
    return f"""<div class="tools" data-tools="{table_id}" hidden>{box}
<div class="tool-chips" role="group" aria-label="Show">{chips}</div>
{tail}</div>"""


def sort_rows(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda s: (verdict(s) == "thin", -s["dw"]))


def stale_days(path: Path = FRESHNESS_CONFIG) -> int:
    """Days after the newest match when the notice appears (config/freshness.json, default 14)."""
    try:
        return int(json.loads(path.read_text(encoding="utf-8"))["stale_after_days"])
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_STALE_DAYS


def data_window(stats: dict) -> dict:
    """Patches, date range and match count the stats come from, read from site.json.
    Older site.json files without a "data" block fall back to the scope patch and the generated date."""
    d = stats.get("data") or {}
    patches = d.get("patches") or [stats["scope"]["patch"]]
    last = d.get("last_match") or stats["generated"][:10]
    return {"patches": patches, "first": d.get("first_match"), "last": last, "matches": stats["totals"]["matches"]}


def date_range(w: dict) -> str:
    def fmt(iso: str) -> str:
        return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")
    if not w["first"] or w["first"] == w["last"]:
        return fmt(w["last"])
    return f"{fmt(w['first'])} to {fmt(w['last'])}"


def age_notice(w: dict, today: date | None = None, threshold: int | None = None) -> str:
    """'Data is X days old' once the newest match is more than the threshold days old, else ''."""
    age = ((today or date.today()) - date.fromisoformat(w["last"])).days
    if age <= (stale_days() if threshold is None else threshold):
        return ""
    return f'<div class="stale-note" role="status"><div class="wrap">The data is {age} days old. Newer games are not counted yet.</div></div>'
