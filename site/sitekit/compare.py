"""Tier, compare, counter and embed page pieces."""
from __future__ import annotations

import itertools

from herobuild import data as hb
from .chrome import OPEN_WIDE
from .config import BASE, MIN, NAME, e
from .hero import METHOD_PATH, fit_title
from .markup import bar, edge, gl, item_url, row_word, signed, vtag


TIERS_PATH = "/tiers/"
ATTR_PAGES = [("strength", "Strength"), ("agility", "Agility"), ("intelligence", "Intelligence"), ("universal", "Universal")]
TIER_DEFS = [
    ("above", "Clearly above average", "helps", "The whole 95% range is above 50%."),
    ("avg", "About average", "unsure", "The range includes 50%, so we can't say they win more or less than a coin flip."),
    ("below", "Clearly below average", "hurts", "The whole 95% range is below 50%."),
]
TIER_AVG = 50.0  # every game has one winning team, so the average hero win rate is 50% by construction


WR_NOT_DW = f"These are {gl('win-rate', 'win rates')}, not ΔW."
EDGE_NOT_DW = f"Edges come from {gl('win-rate', 'win rate')}, not ΔW."
TIER_PICKS_ALL = 2   # strongest heroes per role in the answer box on the "All" tier page
TIER_PICKS_SUB = 3   # strongest heroes on a role or attribute page


def quick_answer(title: str, items: list[str], note: str = "", empty: str = "", lead: str = "") -> str:
    """The plain-words answer box at the top of the tier, compare and counter pages.
    items are ready-made HTML lines; empty is shown when there are none; lead is a verdict shown above them."""
    body = (f'<ol class="qa-list">{"".join(f"<li>{x}</li>" for x in items)}</ol>' if items
            else f'<p class="qa-empty">{empty}</p>' if empty else "")
    tail = f'<p class="qa-note">{note}</p>' if note else ""
    return f'<div class="qa" role="region" aria-labelledby="qa-h"><h2 class="qa-h" id="qa-h">{title}</h2>{lead}{body}{tail}</div>'


def dw_line(lead: str = "") -> str:
    """One line on ΔW plus the link to /how-dw-works/. lead: a sentence saying what the page's numbers are, when they are not ΔW."""
    what = f"{lead} " if lead else ""
    return (f"{what}{gl('delta-w', 'ΔW')} is the buyer team&#8217;s modelled win chance change in the 5 minutes after a buy "
            f"(ΔW +2.0% means 2 points more). It&#8217;s a signal, not proof. <a href=\"{METHOD_PATH}\">How ΔW works</a>")


def tier_picks(rows: list[dict], k: int) -> list[dict]:
    """The k heroes with the highest win rate among those clearly above average. Never filled from
    'about average' or thin heroes: a pick is only named when its whole range is above 50%."""
    return sorted((r for r in rows if r["tier"] == "above"), key=lambda r: (-r["wr"], r["hero"]["name"]))[:k]


def tier_pick_line(r: dict, roles: str = "") -> str:
    h = r["hero"]
    tail = f'<span class="qa-roles">{roles}</span>' if roles else ""
    return (f'<a class="name" href="/heroes/{h["slug"]}/">{e(h["name"])}</a> <b class="num">{r["wr"]:.1f}%</b>'
            f' <span class="range">range {r["lo"]:.1f}% to {r["hi"]:.1f}%</span> <span class="qa-n num">{r["n"]:,} games</span>'
            f' <span class="v helps">Clearly above 50%</span>{tail}')


def tier_path(attr: str = "") -> str:
    return f"{TIERS_PATH}{attr}/" if attr else TIERS_PATH


def tier_card_facts(rows: list[dict]) -> dict:
    ranked = sorted((r for r in rows if r["tier"] != "thin"), key=lambda r: -r["wr"])

    def pick(r: dict) -> tuple[str, float]:
        return r["hero"]["name"], r["wr"]
    return {"counts": {t: sum(1 for r in rows if r["tier"] == t) for t in ("above", "avg", "below", "thin")},
            "top": [pick(r) for r in ranked[:3]], "bottom": [pick(r) for r in ranked[-3:]][::-1], "min": MIN}


COMPARE_PATH = "/compare/"
COMPARE_ITEMS = 3


def compare_path(a: dict, b: dict) -> str:
    return f"{COMPARE_PATH}{a['slug']}-vs-{b['slug']}/"


def compare_cell(f: dict) -> str:
    if f["wr"] is None:
        return f'<span class="faint">Not enough games yet ({f["n"]:,}; we need {MIN}+)</span>'
    return f'<span class="dw">{f["wr"]:.1f}%</span><br><span class="range">{f["lo"]:.1f}% to {f["hi"]:.1f}%</span>'


def compare_items(f: dict) -> str:
    if not f["items"]:
        return '<span class="faint">No core item data</span>'
    return '<ul class="plain-list">' + "".join(
        f'<li>{e(i["name"])} <span class="faint">({i["n"]:,} {row_word(i)}, ΔW {hb.dwp(i["dw"])})</span></li>' for i in f["items"]) + "</ul>"


# The pair page's wording, also shipped to the picker (compare-pick-data.json), so both say the same.
COMPARE_SAY = {
    "thin": "At least one hero has too few games for a win rate, so there is no verdict.",
    "above": "Overall, against all opponents: {a}&#8217;s whole range is above {b}&#8217;s, a real difference in overall win rate.",
    "overlap": "The two ranges overlap, so we can&#8217;t say either hero wins more overall.",
    "key": f"Bars: overall win rate; the middle line is {TIER_AVG:.0f}%, the thin line the likely range.",
}
COMPARE_ROWS = ["Win rate (95% range)", "Games", "Most-bought core items (all roles)"]


def compare_cells(f: dict) -> list[str]:
    """One hero's column of the pair table: the head link, then the COMPARE_ROWS cells."""
    h = f["hero"]
    return [f'<a class="name" href="/heroes/{h["slug"]}/">{e(h["name"])}</a>', compare_cell(f), f"{f['n']:,}", compare_items(f)]


def compare_bar(f: dict) -> list[float] | None:
    """A hero's win rate and range as points from 50%, for its bar. None with too few games."""
    return None if f["wr"] is None else [f[k] - TIER_AVG for k in ("wr", "lo", "hi")]


def compare_v(dw: float, lo: float, hi: float) -> str:
    return "helps" if lo > 0 else "hurts" if hi < 0 else "unsure"


def compare_verdict(fa: dict, fb: dict) -> str:
    a, b = fa["hero"]["name"], fb["hero"]["name"]
    if fa["wr"] is None or fb["wr"] is None:
        return COMPARE_SAY["thin"]
    if fa["lo"] > fb["hi"]:
        return COMPARE_SAY["above"].format(a=e(a), b=e(b))
    if fb["lo"] > fa["hi"]:
        return COMPARE_SAY["above"].format(a=e(b), b=e(a))
    return COMPARE_SAY["overlap"]


COMPARE_TOP = 3  # popular pairs in the answer box on /compare/


def compare_side(f: dict) -> str:
    h = f["hero"]
    head = f'<span class="qa-lab">{e(h["name"])}</span>'
    if f["wr"] is None:
        return f'{head}<span class="qa-none">Too few games for a win rate ({f["n"]:,}; we need {MIN}+)</span>'
    return (f'{head}<b class="num">{f["wr"]:.1f}%</b> <span class="range">range {f["lo"]:.1f}% to {f["hi"]:.1f}%</span>'
            f' <span class="qa-n num">{f["n"]:,} games</span>')


def h2h_tag(a: dict, b: dict, h: dict) -> str:
    """How sure a head to head is: clearly ahead only when the whole range is clear of 50%."""
    v = "helps" if h["lo"] > TIER_AVG else "hurts" if h["hi"] < TIER_AVG else "unsure"
    tag = {"helps": f"{e(a['name'])} clearly ahead", "hurts": f"{e(b['name'])} clearly ahead", "unsure": "Not sure yet"}[v]
    return f'<span class="v {v}">{tag}</span>'


def wide_fold(title: str, inner: str) -> str:
    """A long link list of a compare index: closed on phones, open on wide screens; the links are always in the HTML."""
    return f'<details class="cfold" data-wide-open><summary><h2>{title}</h2></summary>{inner}</details>{OPEN_WIDE}'


def compare_title(a: str, b: str, patch: str) -> str:
    """A matchup page's <title>: both names whole, then as much of the rest as fits."""
    return fit_title(f"{a} vs {b} Dota 2", ": win rate and items", f", patch {patch}", f" | {NAME}")


COUNTER_TOP = 3  # one-on-one counters in the answer box


ICOMPARE_PATH = "/compare-items/"
ICOMPARE_TOP = 10   # pre-built pair pages: every pair among the 10 most-bought items


def icompare_path(a: dict, b: dict) -> str:
    return f"{ICOMPARE_PATH}{a['key'].replace('_', '-')}-vs-{b['key'].replace('_', '-')}/"


def icompare_pairs(facts: dict[str, dict], top: int = ICOMPARE_TOP) -> list[tuple[dict, dict]]:
    """Every pair among the most-bought items with enough games. Ordered by key so the URL is stable."""
    keys = sorted((k for k, f in facts.items() if f["v"] != "thin"), key=lambda k: (-facts[k]["row"]["n"], k))[:top]
    return [(facts[x], facts[y]) for x, y in itertools.combinations(sorted(keys), 2)]


# Item pairs players type into search ("desolator vs daedalus"), by item key. Seen in Google suggest, 26 Dec 2026.
NAMED_PAIRS = (
    ("desolator", "greater_crit"), ("desolator", "monkey_king_bar"),
    ("black_king_bar", "nullifier"), ("black_king_bar", "blade_mail"), ("black_king_bar", "monkey_king_bar"),
    ("manta", "sange_and_yasha"),
    ("butterfly", "monkey_king_bar"), ("bloodthorn", "monkey_king_bar"), ("greater_crit", "monkey_king_bar"),
    ("aeon_disk", "nullifier"), ("lotus_orb", "nullifier"), ("disperser", "nullifier"), ("nullifier", "sphere"),
    ("blade_mail", "satanic"), ("bfury", "maelstrom"), ("bfury", "mjollnir"), ("bfury", "radiance"),
    ("assault", "butterfly"), ("phase_boots", "power_treads"), ("nullifier", "silver_edge"),
    ("glimmer_cape", "invis_sword"), ("kaya_and_sange", "yasha_and_kaya"),
)


def icompare_named(facts: dict[str, dict]) -> list[tuple[dict, dict]]:
    """NAMED_PAIRS as page pairs, once each, keys ordered as in icompare_pairs. A pair is skipped when
    the data lacks one of its items or has too few buys of it (a new patch can do either)."""
    keys = dict.fromkeys(tuple(sorted(p)) for p in NAMED_PAIRS)
    return [(facts[x], facts[y]) for x, y in keys if all(k in facts and facts[k]["v"] != "thin" for k in (x, y))]


def dw_range(lo: float, hi: float) -> str:
    """A ΔW range; ends that would print the same at one decimal (very large samples) get two, so it never looks zero-width."""
    a, b = edge(lo), edge(hi)
    return f"{signed(lo, 2)}% to {signed(hi, 2)}%" if a == b else f"{a}% to {b}%"


def icompare_cell(f: dict) -> str:
    r = f["row"]
    if f["v"] == "thin":
        return f'<span class="faint">Not enough games yet ({r["n"]:,}; we need {MIN}+)</span>'
    return f'<span class="dw">{hb.dwp(r["dw"])}</span><br><span class="range">{dw_range(r["lo"], r["hi"])}</span>'


def icompare_best(f: dict) -> str:
    b = f["best"]
    if not b:
        return '<span class="faint">No clear one yet</span>'
    return f'<a class="name" href="/heroes/{b["slug"]}/">{e(b["name"])}</a> <span class="faint">(ΔW {hb.dwp(b["dw"])})</span>'


ICOMPARE_ROWS = ("Win chance added (ΔW, 95% range)", "Verdict", "Win rate", "Buys", "Best hero")


def icompare_rows(f: dict) -> tuple[str, ...]:
    """ICOMPARE_ROWS with the sample row named for where f's numbers come from."""
    return tuple(row_word(f["row"]).title() if x == "Buys" else x for x in ICOMPARE_ROWS)


def icompare_say(f: dict) -> dict:
    return {**ICOMPARE_SAY, "thin": ICOMPARE_SAY["thin"].replace("buys", row_word(f["row"]))}


def icompare_cells(f: dict) -> list[str]:
    """One item's table column: the heading, then a cell for each of ICOMPARE_ROWS."""
    r = f["row"]
    return [f'<a class="name" href="{item_url(f["key"])}">{e(f["name"])}</a>', icompare_cell(f), vtag(f["v"]),
            f"{r['wr']:.1f}%", f"{r['n']:,}", icompare_best(f)]


def icompare_table(fa: dict, fb: dict) -> str:
    (ha, *ca), (hb_, *cb) = icompare_cells(fa), icompare_cells(fb)
    def td(f: dict, label: str, cell: str) -> str:
        num = ' class="num"' if label in ("Buys", "Games") else ""
        return f'<td data-l="{e(f["name"])}"{num}>{cell}</td>'
    rows = "\n".join(f'<tr><th scope="row">{label}</th>{td(fa, label, x)}{td(fb, label, y)}</tr>' for label, x, y in zip(icompare_rows(fa), ca, cb))
    return f"""<div class="table-wrap pair"><table><thead><tr><th scope="col">Measure</th><th scope="col">{ha}</th><th scope="col">{hb_}</th></tr></thead><tbody>
{rows}</tbody></table></div>"""


# The answer's wording, shared with the picker on /compare-items/ (site.js fills the {a} and {b}).
ICOMPARE_SAY = {
    "q": "Which adds more win chance: {a} or {b}?",
    "thin": "At least one item has too few buys for a ΔW range, so there is no verdict.",
    "above": "{a}&#8217;s whole ΔW range is above {b}&#8217;s: a real difference.",
    "overlap": "The two ΔW ranges overlap, so we can&#8217;t say either item adds more win chance.",
    "key": "Bars start at zero; the thin line is the likely range. ",
}


def icompare_verdict(fa: dict, fb: dict) -> str:
    a, b = e(fa["name"]), e(fb["name"])
    if fa["v"] == "thin" or fb["v"] == "thin":
        return icompare_say(fa)["thin"]
    ra, rb = fa["row"], fb["row"]
    # Judged as printed: ranges whose printed ends touch are not "whole range above".
    if round(ra["lo"], 1) > round(rb["hi"], 1):
        return ICOMPARE_SAY["above"].format(a=a, b=b)
    if round(rb["lo"], 1) > round(ra["hi"], 1):
        return ICOMPARE_SAY["above"].format(a=b, b=a)
    return ICOMPARE_SAY["overlap"]


def icompare_data(facts: dict[str, dict], img) -> dict:
    """What the picker draws from: per item the pair page's own HTML, and the numbers for its bar and verdict.
    img: item key -> its icon. Aggregates only."""
    first = next(iter(facts.values()))
    return {"say": icompare_say(first), "rows": icompare_rows(first), "note": dw_line(),
            "items": {k: [e(f["name"]), k.replace("_", "-"), None if f["v"] == "thin" else [f["row"]["dw"], *(round(f["row"][x], 1) for x in ("lo", "hi"))],
                          f["v"], img(k) + icompare_side(f, True), icompare_cells(f)] for k, f in facts.items()}}


ICOMPARE_BEST = 3  # items in the answer box on /compare-items/


def icompare_top(facts: dict[str, dict], k: int = ICOMPARE_BEST) -> list[dict]:
    """The k items with the highest ΔW among those that clearly help (whole range above 0, enough buys).
    Ranked by ΔW, never by buys: most bought is not best."""
    return sorted((f for f in facts.values() if f["v"] == "helps"), key=lambda f: (-f["row"]["dw"], f["key"]))[:k]


def icompare_side(f: dict, link: bool = False) -> str:
    r = f["row"]
    name = f'<a class="name" href="{item_url(f["key"])}">{e(f["name"])}</a>' if link else f'<span class="qa-lab">{e(f["name"])}</span>'
    if f["v"] == "thin":
        return f'{name} <span class="qa-none">Too few {row_word(r)} for a ΔW range ({r["n"]:,}; we need {MIN}+)</span>'
    return (f'{name} <b class="num">ΔW {hb.dwp(r["dw"])}</b> <span class="range">range {dw_range(r["lo"], r["hi"])}</span>'
            f' <span class="qa-n num">{r["n"]:,} {row_word(r)}</span> {vtag(f["v"])}')


def icompare_answer(fa: dict, fb: dict, imgs: tuple[str, str] = ("", "")) -> str:
    """The pair page's answer: the verdict, then both items on one ΔW scale so an overlap can be seen."""
    ranged = [f["row"] for f in (fa, fb) if f["v"] != "thin"]
    scale = max((abs(v) for r in ranged for v in (r["dw"], r["lo"], r["hi"])), default=0) * 1.05 or 1
    sides = [img + icompare_side(f) + ("" if f["v"] == "thin" else bar(f["row"], scale, f["v"])) for f, img in zip((fa, fb), imgs)]
    key = ICOMPARE_SAY["key"] if ranged else ""
    html = quick_answer(ICOMPARE_SAY["q"].format(a=e(fa["name"]), b=e(fb["name"])), sides, key + dw_line(),
                        lead=f'<p class="qa-verdict"><strong>{icompare_verdict(fa, fb)}</strong></p>')
    return html.replace('class="qa"', 'class="qa qa-pair"', 1)


def icompare_index_answer(facts: dict[str, dict]) -> str:
    return quick_answer("Items that clearly help, highest ΔW first", [icompare_side(f, True) for f in icompare_top(facts)],
                        f"Ranked by ΔW, not by how often they are bought, across all heroes: the best item for your hero can differ. {dw_line()}",
                        "No item clearly adds win chance yet.")


EMBED_W, EMBED_H = 320, 180
EMBED_MAX_BYTES = 15 * 1024
EMBED_CSS = ("*{box-sizing:border-box}html,body{margin:0;height:100%}"
             "body{background:#0C1024;color:#E8ECF8;font:14px/1.35 system-ui,-apple-system,'Segoe UI',Arial,sans-serif;padding:10px 12px;"
             "display:flex;flex-direction:column;justify-content:space-between;overflow:hidden}"
             "h1{font-size:18px;line-height:1.2;margin:0}.wr{font-size:26px;font-weight:700;color:#E8B54A;line-height:1.2;margin:2px 0 0}"
             ".wr small{display:inline-block;font-size:14px;font-weight:400;color:#B4BBD6}p{margin:0;color:#B4BBD6}"
             "a{display:inline-flex;align-items:center;min-height:44px;color:#E8B54A;font-weight:600;text-decoration:underline}"
             "a:focus-visible{outline:2px solid #E8B54A;outline-offset:2px}")


def embed_path(slug: str) -> str:
    return f"/embed/hero/{slug}/"


def embed_html(f: dict) -> str:
    """A tiny standalone page for an iframe: no site CSS, JS or fonts, noindex, link back to the hero page."""
    if f["wr"] is None:
        rate = '<div class="wr">Too few games</div>'
    else:
        rate = f'<div class="wr">{f["wr"]:.1f}% <small>win rate, range {f["lo"]:.1f}% to {f["hi"]:.1f}%</small></div>'
    item = f'<p>Most-bought core item: {e(f["item"])}</p>' if f["item"] else ""
    url = f"{BASE}/heroes/{f['slug']}/"
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">'
            f'<title>{e(f["name"])} win rate card | {e(NAME)}</title><style>{EMBED_CSS}</style></head><body>'
            f'<main><h1>{e(f["name"])}</h1>{rate}<p>{f["n"]:,} games, patch {e(f["patch"])}</p>{item}</main>'
            f'<a href="{url}" target="_blank" rel="noopener">via {e(NAME)} · Powered by STRATZ</a></body></html>')


def embed_code(f: dict) -> str:
    """The iframe snippet plus a visible credit link, as plain text (escape it before putting it in a page).
    The link text is the brand name only: keyword links in widgets count as spam."""
    return (f'<iframe src="{BASE}{embed_path(f["slug"])}" width="{EMBED_W}" height="{EMBED_H}" style="border:0;max-width:100%" '
            f'loading="lazy" title="{e(f["name"])} win rate, via {e(NAME)}"></iframe>\n'
            f'<p>Stats from <a href="{BASE}/heroes/{f["slug"]}/">{e(NAME)}</a></p>')
