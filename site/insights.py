"""The /insights/ pages: one question each, answered from the hero stats files (positions, item rows).

Every number is worked out here at build time, so new data means new rows. A story with fewer than
MIN_ROWS rows is not returned, so it gets no page and no link.

A row holds two or one "marks": (tag, value, low, high, sample). The chart, the list and the share card
are all drawn from those.
"""

from __future__ import annotations

import html
from collections.abc import Callable

import item_stats
import report_data
from herobuild import card, data
from sitekit.chrome import fit
from sitekit.markup import item_url

e = html.escape
PATH = "/insights/"
MIN_ROWS = 5
MIN_GAMES = 500   # games per hero and position (story 1)
MIN_BUYS = 500    # buys per hero, position and item (stories 2 and 3)
MIN_COST = 1900   # "big item" (story 2); boots are left out too
CHART_ROWS = 8
POSITIONS = ("1", "2", "3", "4", "5")


def signed(v: float) -> str:
    v = round(v, 1)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.1f}%"


def item_rows(block: dict) -> dict[str, dict]:
    """{item key: row} of one position block that has a number, a range and MIN_BUYS buys."""
    out: dict[str, dict] = {}
    for group in ("items", "boots", "early"):
        for r in block.get(group) or []:
            if (r.get("n") or 0) >= MIN_BUYS and all(r.get(k) is not None for k in ("key", "dw5", "lo", "hi")):
                out.setdefault(r["key"], r)
    return out


def position_rows(heroes: dict) -> list[dict]:
    """Heroes whose most played position wins clearly less than another one (ranges do not overlap)."""
    out = []
    for hid, h in heroes.items():
        ps = {p: b for p, b in h["positions"].items() if p in POSITIONS and (b.get("games") or 0) >= MIN_GAMES
              and all(b.get(k) is not None for k in ("wr", "lo", "hi"))}
        if len(ps) < 2:
            continue
        # The most played position of all, not just of those that reached the sample.
        top = max((p for p in h["positions"] if p in POSITIONS), key=lambda p: h["positions"][p].get("games") or 0)
        best = max(ps, key=lambda p: ps[p]["wr"])
        if top not in ps or best == top or ps[best]["lo"] <= ps[top]["hi"]:
            continue
        marks = [(f"Position {p}", ps[p]["wr"], ps[p]["lo"], ps[p]["hi"], ps[p]["games"]) for p in (top, best)]
        out.append({"id": hid, "item": "", "marks": marks, "gap": ps[best]["wr"] - ps[top]["wr"]})
    return sorted(out, key=lambda r: -r["gap"])


def bought_rows(heroes: dict, items: dict) -> tuple[list[dict], int, int]:
    """Each hero's most bought big item on their main position. Returns (rows clearly below zero,
    heroes where it is clearly above zero, heroes looked at)."""
    boots = {k for k in items if k == "boots" or "boots" in report_data.all_parts(items, k)}
    low, up, seen = [], 0, 0
    for hid, h in heroes.items():
        ps = [p for p in h["positions"] if p in POSITIONS]
        if not ps:
            continue
        pos = max(ps, key=lambda p: h["positions"][p].get("games") or 0)
        big = [r for k, r in item_rows(h["positions"][pos]).items()
               if k not in boots and (items.get(k, {}).get("cost") or 0) >= MIN_COST]
        if not big:
            continue
        r = max(big, key=lambda r: r["n"])
        seen += 1
        up += r["lo"] > 0
        if r["hi"] < 0:
            low.append({"id": hid, "item": r["key"], "marks": [(f"Position {pos}", r["dw5"], r["lo"], r["hi"], r["n"])]})
    return sorted(low, key=lambda r: r["marks"][0][1]), up, seen


def split_rows(heroes: dict) -> list[dict]:
    """The same hero and item: clearly above zero in one position, zero or below in another, ranges apart."""
    out = []
    for hid, h in heroes.items():
        rows = {p: item_rows(b) for p, b in h["positions"].items() if p in POSITIONS}
        pairs: dict[str, list] = {}
        for a in rows:
            for b in rows:
                for k, x in rows[a].items():
                    y = rows[b].get(k)
                    if y and x["lo"] > 0 and y["dw5"] <= 0 and x["lo"] > y["hi"]:
                        pairs.setdefault(k, []).append((x["dw5"] - y["dw5"], a, b))
        for k, found in pairs.items():   # one row per hero and item: the widest split
            gap, a, b = max(found)
            marks = [(f"Position {p}", rows[p][k]["dw5"], rows[p][k]["lo"], rows[p][k]["hi"], rows[p][k]["n"]) for p in (a, b)]
            out.append({"id": hid, "item": k, "marks": marks, "gap": gap})
    return sorted(out, key=lambda r: -r["gap"])


def stories(heroes: dict, items: dict, item_name: Callable[[str], str], pages: set[str] = frozenset()) -> list[dict]:
    """heroes: {id: {name, slug, img, positions}}; items: {key: {img, cost, components}}.
    Only stories with MIN_ROWS rows or more."""
    out = []

    def add(slug: str, rows: list[dict], **story) -> None:
        if len(rows) >= MIN_ROWS:
            for r in rows:
                h = heroes[r["id"]]
                # The position the row praises: the winning one of the pair in story 1, else the first.
                pos = r["marks"][slug == "best-position"][0].split()[-1]
                r.update(href=card.pos_href(h["slug"], pos, data.default_position(h)),
                         item_href=item_url(r["item"]) if r["item"] in pages else "",
                         hero=h["name"], slug=h["slug"], img=h.get("img", ""),
                         item_name=item_name(r["item"]) if r["item"] else "",
                         item_img=items.get(r["item"], {}).get("img", ""))
            out.append({"slug": slug, "path": f"{PATH}{slug}/", "rows": rows, **story})

    rows = position_rows(heroes)
    if rows:
        r = rows[0]
        name, (top, best) = heroes[r["id"]]["name"], r["marks"]
        short = f"Not always: on {len(rows)} heroes a less played position wins more"
        add("best-position", rows, question="Is your hero's most played position the best one?", short=short,
            answer=f"{short}, and {name} wins {r['gap']:.1f} points "
                   f"more in {best[0].lower()} than in {top[0].lower()}.",
            big=f"+{r['gap']:.1f} points", caption=f"{name}: win rate in {best[0].lower()} against {top[0].lower()}, the most played",
            chart="Win rate in the most played position and in the better one, with 95% ranges",
            sides=("Most played", "Wins more"), unit="win rate", sample="games", ref=50.0,
            how=f"A hero's win rate in each position, for positions with {MIN_GAMES:,} games or more. A hero is listed only "
                "when the most played position and a better one have 95% ranges that do not overlap.",
            limit="This is win rate, not proof that switching wins you games. Players who pick a less common position may know "
                  "the hero better, or pick it only into drafts that suit it.")

    rows, up, seen = bought_rows(heroes, items)
    if rows:
        r = rows[0]
        name, item, dw = heroes[r["id"]]["name"], item_name(r["item"]), signed(r["marks"][0][1])
        short = (f"Not always: after the most bought big item, win chance clearly rises on {up} of {seen} heroes, "
                 f"falls on {len(rows)}.")
        add("most-bought-item", rows, question="Does the item everyone buys on your hero help?", short=short,
            answer=fit(short, f"Lowest: {item} on {name}, {dw}."),   # long names: the caption has them
            big=dw, caption=f"Win chance in the 5 minutes after {name} buys {item}, the most bought big item",
            chart="Change in win chance after the most bought big item, with 95% ranges",
            sides=("Lower win chance",), unit="ΔW", sample=data.count_word(), ref=0.0,
            how=f"For each hero's most played position we took the most bought item costing {MIN_COST:,} gold or more (boots left "
                f"out), with {MIN_BUYS:,} {data.count_word()} or more. ΔW is how much the buyer's win chance moved in the 5 minutes after the buy. "
                "Listed here: items whose whole 95% range is below zero.",
            limit="Players who buy an item differ from players who skip it, so this is a link, not proof. It covers the next "
                  "5 minutes only: an item you upgrade later may pay off after that.")

    rows = split_rows(heroes)
    if rows:
        r = rows[0]
        name, item, (a, b) = heroes[r["id"]]["name"], item_name(r["item"]), r["marks"]
        short = f"Yes: we found {len(rows)} cases"
        add("item-by-position", rows, question="Can one item help in one position and not in another?", short=short,
            answer=f"{short}, the widest being {item} on {name}, followed by {signed(a[1])} win chance "
                   f"in {a[0].lower()} and {signed(b[1])} in {b[0].lower()}.",
            big=f"{signed(a[1])} / {signed(b[1])}", caption=f"{item} on {name}: {a[0].lower()} against {b[0].lower()}",
            chart="Change in win chance for the same hero and item in two positions, with 95% ranges",
            sides=("Helps", "No gain"), unit="ΔW", sample=data.count_word(), ref=0.0,
            how=f"The same hero and item in two positions, {MIN_BUYS:,} {data.count_word()} or more in each. ΔW is how much the buyer's win "
                "chance moved in the 5 minutes after the buy. Listed only when one position's range is above zero, the other "
                "shows zero or less, and the two ranges do not overlap.",
            limit="Players who buy the item differ, and a position changes the whole game plan and timing, so this is a link, "
                  "not proof. We screened many pairs, so a few of these will be chance.")
    return out


# ---------- HTML ----------

CSS = item_stats.CSS + """<style>
.ins-answer { font-size: 1.25rem; line-height: 1.45; color: var(--bone); max-width: 58ch; text-wrap: pretty; }
.ins-key { display: flex; flex-wrap: wrap; gap: 6px 20px; margin: 0 0 14px; padding: 0; list-style: none; color: var(--haze); }
.ins-key i { display: inline-block; width: 12px; height: 12px; border-radius: 50%; margin-right: 8px; background: var(--c); }
.ins-s0 { --c: var(--dusk); } .ins-s1 { --c: var(--arcane); }
.ins-one .ins-s0, .ins-zero .ins-s1 { --c: var(--ember); } .ins-zero .ins-s0 { --c: var(--arcane); }
.ins-chart { list-style: none; margin: 0; padding: 0; max-width: 820px; }
.ins-chart li { display: grid; grid-template-columns: minmax(0, 15rem) minmax(0, 1fr); gap: 6px 18px; align-items: center; padding: 10px 0; border-top: 1px solid var(--line); }
.ins-name { display: grid; min-width: 0; overflow-wrap: anywhere; }
.ins-name span { color: var(--haze); font-size: 0.875rem; font-variant-numeric: tabular-nums; }
.ins-track { position: relative; height: 34px; margin: 0 8px; }
.ins-ref { position: absolute; top: -10px; bottom: -10px; border-left: 1px dashed var(--fog); }
.ins-range { position: absolute; height: 6px; border-radius: 3px; background: var(--c); opacity: 0.4; margin-top: -3px; }
.ins-dot { position: absolute; width: 12px; height: 12px; border-radius: 50%; background: var(--c); margin: -6px 0 0 -6px; }
.ins-axis { position: relative; height: 1.4em; margin: 4px 8px 0; color: var(--dusk); font-size: 0.875rem; }
.ins-axis-row { display: grid; grid-template-columns: minmax(0, 15rem) minmax(0, 1fr); gap: 18px; max-width: 820px; }
.ins-axis span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
.ins-rows { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr)); gap: 0 28px; }
.ins-rows li { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 12px; align-items: start; padding: 14px 0; border-top: 1px solid var(--line); }
.ins-rows img { width: 64px; height: 36px; border-radius: 4px; object-fit: cover; }
.ins-rows p { margin: 2px 0 0; color: var(--haze); font-size: 0.9375rem; font-variant-numeric: tabular-nums; }
.ins-rows a { font-weight: 600; }
.ins-rows li { position: relative; }
.ins-rows a:not(.ins-item)::after { content: ""; position: absolute; inset: 0; }  /* the whole row is the hero link */
.ins-rows a.ins-item { position: relative; z-index: 1; display: inline-block; min-width: 44px; margin: -12px -4px 0; padding: 12px 4px; outline-offset: 0; }  /* above it, 44px tall */
.ins-back { display: inline-block; padding: 11px 0; }
.stat-hub.ins-hub { grid-template-columns: minmax(0, 1fr); }
@media (min-width: 1100px) { .stat-hub.ins-hub { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
.ins-eg { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.ins-eg img { border-radius: 4px; object-fit: cover; }
.ins-eg b { font: 700 1.6rem var(--display); font-variant-numeric: tabular-nums; margin-left: 4px; }
.ins-eg + .faint { margin-top: 4px; }
@media (max-width: 640px) { .ins-chart li { grid-template-columns: minmax(0, 1fr); } .ins-axis-row { grid-template-columns: minmax(0, 1fr); } .ins-axis-row > div:first-child { display: none; } .ins-track, .ins-axis { margin-left: 18px; margin-right: 18px; } }  /* room for the end labels */
</style>"""


def value(story: dict, v: float) -> str:
    return signed(v) if story["ref"] == 0 else f"{v:.1f}%"


def chart(story: dict) -> str:
    rows = story["rows"][:CHART_ROWS]
    lo = min([story["ref"]] + [m[2] for r in rows for m in r["marks"]])
    hi = max([story["ref"]] + [m[3] for r in rows for m in r["marks"]])

    def x(v: float) -> str:
        return f"{(v - lo) / ((hi - lo) or 1) * 100:.2f}%"

    ref = f'<span class="ins-ref" style="left:{x(story["ref"])}"></span>'
    out = []
    for r in rows:
        track, words = [ref], []
        for i, (tag, v, low, high, _) in enumerate(r["marks"]):
            top = "50%" if len(r["marks"]) == 1 else f"{30 + 40 * i}%"
            track.append(f'<span class="ins-range ins-s{i}" style="left:{x(low)};right:calc(100% - {x(high)});top:{top}"></span>'
                         f'<span class="ins-dot ins-s{i}" style="left:{x(v)};top:{top}"></span>')
            words.append(f"{tag} {value(story, v)}")
        item = f", {r['item_name']}" if r["item_name"] else ""
        out.append(f'<li><div class="ins-name"><b>{e(r["hero"] + item)}</b><span>{e(", ".join(words))}</span></div>'
                   f'<div class="ins-track" aria-hidden="true">{"".join(track)}</div></li>')
    key = "".join(f'<li class="ins-s{i}"><i aria-hidden="true"></i>{e(s)}</li>' for i, s in enumerate(story["sides"]))
    # Axis labels: the two ends and the reference line, which is dropped when it would sit on an end.
    ticks = [lo, hi] + ([story["ref"]] if min(story["ref"] - lo, hi - story["ref"]) > (hi - lo) * 0.15 else [])
    axis = "".join(f'<span style="left:{x(v)}">{value(story, v)}</span>' for v in ticks)
    kind = ("ins-one" if len(story["sides"]) == 1 else "ins-zero") if story["ref"] == 0 else ""
    return (f'<figure class="{kind}" style="margin:0" aria-label="{e(story["chart"])}"><ul class="ins-key">{key}</ul>'
            f'<ol class="ins-chart">{"".join(out)}</ol>'
            f'<div class="ins-axis-row" aria-hidden="true"><div></div><div class="ins-axis">{axis}</div></div></figure>')


def row_list(story: dict) -> str:
    out = []
    for r in story["rows"]:
        lines = "".join(f"<p>{e(tag)}: <b>{value(story, v)}</b> {story['unit']} (range {value(story, low)} to {value(story, high)}), "
                        f"{n:,} {story['sample']}</p>" for tag, v, low, high, n in r["marks"])
        item = e(r["item_name"])
        if r["item_href"]:
            item = f'<a class="ins-item" href="{e(r["item_href"])}">{item}</a>'
        item = item and f", {item}"
        out.append(f'<li><img src="{e(r["img"])}" alt="" width="64" height="36" loading="lazy">'
                   f'<div><a href="{e(r["href"])}">{e(r["hero"])}</a>{item}{lines}</div></li>')
    return f'<ul class="ins-rows">{"".join(out)}</ul>'


def example(story: dict) -> str:
    """The story's named example: its icons, the headline number and what the number is."""
    r = story["rows"][0]
    item = f'<img src="{e(r["item_img"])}" alt="" width="48" height="36">' if r["item_img"] else ""
    return (f'<p class="ins-eg"><img src="{e(r["img"])}" alt="" width="64" height="36">{item}'
            f'<b>{e(story["big"])}</b></p><p class="faint">{e(story["caption"])}</p>')


def body(story: dict, when: str, grade: str) -> str:
    """when: the data's date and match count, as one sentence."""
    n = len(story["rows"])
    cut = n > CHART_ROWS   # the chart shows only the biggest; otherwise the list below repeats the same rows
    return f"""<section><div class="wrap"><div class="head"><h1 class="page-title">{e(story["question"])}</h1>
<p class="ins-answer">{e(story["answer"])}</p>
{example(story)}
<p data-copy-link></p></div></div></section>
<section><div class="wrap"><div class="head"><h2>{f"The {CHART_ROWS} biggest" if cut else "Side by side"}</h2><p>{e(story["chart"])}.</p></div>{chart(story)}
<p class="qa-go"><a class="btn primary" href="{grade}">Grade your game</a></p></div></section>
<section><div class="wrap"><div class="head"><h2>{f"All {n}" if cut else "The numbers"}</h2></div>{row_list(story)}</div></section>
<section><div class="wrap prose"><h2>How we counted</h2>
<p>{e(story["how"])}</p><p>{e(when)}</p>
<h2>What this does not show</h2>
<p>{e(story["limit"])}</p>
<p class="qa-go"><a class="btn primary" href="/heroes/">Find your hero's build</a></p>
<p class="more"><a class="ins-back" href="{PATH}">More questions answered</a></p></div></section>"""


def hub_card(story: dict) -> str:
    return (f'<li><h2><a href="{story["path"]}">{e(story["question"])}</a></h2>{example(story)}'
            f'<p>{e(story["short"])}</p></li>')


def index_body(found: list[dict]) -> str:
    return (f'<section><div class="wrap"><div class="head"><h1 class="page-title">Questions our match data can answer</h1>'
            f'<p>Each page shows its numbers, how we counted them and what they do not prove.</p></div>'
            f'<ul class="stat-hub ins-hub">{"".join(hub_card(s) for s in found)}</ul></div></section>')


def home_row(found: list[dict]) -> str:
    if not found:
        return ""
    items = "".join(f'<li><a href="{s["path"]}"><b>{e(s["question"])}</b><span>{e(s["short"])}</span></a></li>' for s in found)
    return (f'<section class="tight"><div class="wrap"><nav class="paths asks" aria-label="Questions the data answers">'
            f'<ul>{items}</ul></nav></div></section>')


def hero_line(found: list[dict], hero_id: str) -> str:
    """Links from a hero page to the stories that list this hero."""
    mine = [s for s in found if any(r["id"] == hero_id for r in s["rows"])]
    return "".join(f'<p class="more">This hero is in: <a href="{s["path"]}">{e(s["question"])}</a></p>' for s in mine)
