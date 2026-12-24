"""Generate the public DotaWPA site as static HTML.

    python site/build_site.py

Reads web/public/stats/site.json (made by web/scripts/export_data.py),
web/public/stats/draft.json (src/export_draft.py) and data/constants/heroes.json,
and writes site/dist/: one page per hero and per item, the items list, the counter build
draft tool, premium, a method page (/how-it-works/), a plain-English ΔW page (/how-dw-works/), sitemap.xml, robots.txt and Cloudflare Pages _headers.
Settings (name, URL, ads, premium) live in site/site_config.json.

Hero blurbs: if site/blurbs.json exists it overrides the generated one-line
description on hero pages. Shape: {"<hero id or slug>": "Text..."}.
Item blurbs: site/item_blurbs.json ({"<item key>": "Text..."}) adds a line under
each item on the items page; items without one show their cost instead.

Hero and item pages lead with the 5-minute window and add 2nd/3rd core item
tables and timing curves from site.json's "build" key (src/export_build.py).
Without that key they fall back to the "until sold or game end" numbers.

Browser code lives in site/static/: site.js (search, table tools, the core items /
first item bought toggle) on every page, draft.js on the draft page. Tables work without it.

Item report cards: grades use the cut-offs in config/core_items.json ("grades",
docs/report-card-grades.md). Each graded item page also gets report-card.png, a
1200x630 share image used as its og:image (site/share_card.py, needs Pillow;
DOTAWPA_SHARE_IMAGES=0 skips them).
"""

from __future__ import annotations

import functools
import html
import itertools
import json
import math
import os
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

import brand
import draft_roles
import go_premium
import guide_data
import out_dir
import proof_page
import report_data
import share_card
from herobuild import data as hb

HB = hb.load()  # 7.42a stats (real export, else mock) for the new hero pages; None keeps the old hero page

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
SITE = ROOT / "site"
# DOTAWPA_SITE_OUT / _STATS / _DRAFT / _MATCHUPS point the build at another workspace (dry runs).
OUT = Path(os.environ.get("DOTAWPA_SITE_OUT") or SITE / "dist")  # "" counts as unset: Path("") is the cwd
STATS = Path(os.environ.get("DOTAWPA_SITE_STATS", ROOT / "web" / "public" / "stats" / "site.json"))
HERO_CONSTANTS = DATA_DIR / "constants" / "heroes.json"
DRAFT = Path(os.environ.get("DOTAWPA_DRAFT", ROOT / "web" / "public" / "stats" / "draft.json"))
MATCHUPS_PATH = Path(os.environ.get("DOTAWPA_MATCHUPS", ROOT / "web" / "public" / "stats" / "matchups.json"))
BLURBS_PATH = SITE / "blurbs.json"
ROLES_PATH = ROOT / "config" / "hero_roles.json"  # committed OpenDota role tags, so CI and fresh clones need no data/
FONTS = ROOT / "web" / "node_modules"
FONT_FILES = [
    "@fontsource-variable/unbounded/files/unbounded-latin-wght-normal.woff2",
    "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-400-normal.woff2",
    "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-500-normal.woff2",
    "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-600-normal.woff2",
]
ATTR = {"str": "strength", "agi": "agility", "int": "intelligence", "all": "universal"}
PHASES = [("0-10m", "0 to 10 min"), ("10-20m", "10 to 20 min"), ("20-30m", "20 to 30 min"), ("30m+", "30 min +")]
STATES = [("losing", "When behind"), ("even", "When even"), ("favored", "When ahead")]
LABEL = {"helps": "Clearly helps", "hurts": "Clearly hurts", "unsure": "Not sure yet", "thin": "Too few games"}

e = html.escape
cfg = json.loads((SITE / "site_config.json").read_text(encoding="utf-8"))
S = json.loads(STATS.read_text(encoding="utf-8"))
MIN = S["totals"]["min_support"]
# Made-up test stats (tests/make_fixture_stats.py) must never be built into a real site.
if (S.get("fixture") or (HB and HB.meta.get("fixture"))) and not os.environ.get("DOTAWPA_FIXTURE"):
    raise SystemExit("these are made-up test stats, not real results: refusing to build (web/public/stats, site/mock/out)")
# Items site.json's short list lacks but the export has enough buys of: they get pages from the export alone.
EXPORT_ONLY = [r["key"] for r in ((HB.index.get("items") or []) if HB else [])
               if r["key"] not in S["items"] and not r.get("is_new") and (r.get("buys") or 0) >= MIN
               and None not in (r.get("dw5"), r.get("wr")) and (HB.folder / "items" / f"{r['key']}.json").exists()]
S["items"].update({k: {f: HB.item(k).get(f) for f in ("name", "img", "cost")} for k in EXPORT_ONLY})
for _k, _it in S["items"].items():
    _it["name"] = hb.level_name(_k, _it["name"])
BASE = (os.environ.get("DOTAWPA_BASE_URL") or cfg["base_url"]).rstrip("/")  # the one place the site address lives
NAME = brand.NAME  # BortyDota (site/brand.py reads site_config.json: name, short_name, brand_spaced, domains)
TODAY = date.today().isoformat()
FRESHNESS_CONFIG = ROOT / "config" / "freshness.json"
DEFAULT_STALE_DAYS = 14
BLURBS = json.loads(BLURBS_PATH.read_text(encoding="utf-8")) if BLURBS_PATH.exists() else {}
HERO_ROLES = json.loads(ROLES_PATH.read_text(encoding="utf-8")) if ROLES_PATH.exists() else {"roles": [], "heroes": {}}
ITEM_BLURBS_PATH = SITE / "item_blurbs.json"
ITEM_BLURBS = json.loads(ITEM_BLURBS_PATH.read_text(encoding="utf-8")) if ITEM_BLURBS_PATH.exists() else {}
CURRENT = ' aria-current="page"'  # kept out of f-strings for Python < 3.12
MYTH_GAP = 1.0    # win rate points from average before an item counts as over/underrated
HOME_SKIP = frozenset({"soul_booster", "bfury"})  # Borty: too familiar for the home page; /items/ keeps them
MYTH_BUYS = 300   # solid samples only (wpa_breakdown.SOLID_BUYS): a wide range isn't "no gain", just noise
HOME_MIN_BUYS = hb.HEADLINE_BUYS  # home page lists (top board, at a glance, win rate lies): only well-sampled items can rank there
BUILD = S.get("build")  # 5-minute window: 1st/2nd/3rd core item tables + timing curves (src/export_build.py)
MATCHUPS = json.loads(MATCHUPS_PATH.read_text(encoding="utf-8")) if MATCHUPS_PATH.exists() else {}  # src/export_matchups.py
DRAFT_VS = json.loads(DRAFT.read_text(encoding="utf-8")) if DRAFT.exists() else {}  # src/export_draft.py, for matchups pages
MATCHUP_ROWS = 5  # best and worst this many each
MATCHUP_LABEL = {"helps": "Clearly good", "hurts": "Clearly bad", "unsure": "Not sure yet"}
ORDINAL = {"1": "1st", "2": "2nd", "3": "3rd"}
DW5 = "ΔW 5 min"
CARD_W, CARD_H = share_card.W, share_card.H
CARD_CACHE = Path(os.environ.get("DOTAWPA_CARD_CACHE", SITE / ".card-cache"))  # unchanged cards are copied, not redrawn
SHARE_IMAGES = os.environ.get("DOTAWPA_SHARE_IMAGES", "1") != "0"  # 0 skips the share card PNGs (faster builds)


def signed(v: float, d: int = 1) -> str:
    v = round(v, d)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.{d}f}"


def verdict(s: dict) -> str:
    if s["n"] < MIN or s["lo"] is None or s["hi"] is None:
        return "thin"
    return "helps" if s["lo"] > 0 else "hurts" if s["hi"] < 0 else "unsure"


GLOSSARY_PATH = "/glossary/"
PRIVACY_PATH = "/privacy/"
CF_TOKEN = (cfg.get("cf_analytics_token") or "").strip()
# Cloudflare Web Analytics: cookieless, no personal data. Only emitted once a token is set in site_config.json.
ANALYTICS = (f'<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
             f'data-cf-beacon="{e(json.dumps({"token": CF_TOKEN}))}"></script>\n') if CF_TOKEN else ""
COUNTER_PATH = "/counter/"
COUNTER_MAX = 5    # enemy heroes you can pick
COUNTER_ROWS = 10  # heroes shown in the answer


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


def premium() -> str:
    p = cfg["premium"]
    if not p["enabled"]:
        return ""
    if founders_cfg()["enabled"]:
        head, cta = f"{FOUNDER_BADGE} Get more", f'<a class="btn" href="{FOUNDERS_PATH}">{e(founder_label())}</a>'
    else:
        head, cta = "Premium is coming", '<a class="btn" href="/premium/">See what\'s in it</a>'
    return f"""<section><div class="wrap"><div class="premium">
<div><h2>{head}</h2><p>{e(p['pitch'])} {e(price_line())}. <a href="/premium/">Free vs Founder</a></p></div>
{cta}
</div></div></section>"""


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


def name_attrs(name: str) -> str:
    """What the name filters in site.js match a row on: the name and its nicknames."""
    aliases = row_aliases(SITE).get(name)
    nick = f' data-alias="{e(" ".join(aliases))}"' if aliases else ""
    return f'data-name="{e(name.lower())}"{nick}'


def row_attrs(name: str, s: dict, v: str) -> str:
    return (f'class="{v}" data-v="{v}" data-dw="{s["dw"]}" '
            f'data-wr="{s["wr"]}" data-n="{s["n"]}" {name_attrs(name)}')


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


def table(first: str, rows: str, table_id: str = "", dw_label: str = "ΔW") -> str:
    id_attr = f' id="{table_id}"' if table_id else ""
    return f"""<div class="table-wrap"{id_attr}><table>
<thead><tr><th scope="col">{first}</th><th scope="col" class="col-bar">Win chance added (line = likely range)</th>
<th scope="col" class="r">{dw_label}</th><th scope="col" class="r col-wr">Win rate</th><th scope="col" class="r">Buys</th></tr></thead>
<tbody>{rows}</tbody></table></div>"""


def table_tools(table_id: str, noun: str, search: bool = False) -> str:
    """Filter and sort bar. Hidden until site.js wakes it, so no-JS pages stay clean."""
    chips = "".join(f'<button type="button" data-v="{k}" aria-pressed="{"true" if k == "all" else "false"}">{label}</button>'
                    for k, label in (("all", "All"), ("helps", "Helps"), ("hurts", "Hurts"), ("unsure", "Not sure"), ("thin", "Too few")))
    box = (f'<label class="tool-search"><span class="sr">Filter {noun}</span>'
           f'<input type="search" placeholder="Filter {noun}" autocomplete="off"></label>') if search else ""
    return f"""<div class="tools" data-tools="{table_id}" hidden>{box}
<div class="tool-chips" role="group" aria-label="Show">{chips}</div>
<label class="tool-sort"><span class="faint">Sort</span><select>
<option value="dw:1">Most win chance added</option><option value="dw:-1">Least win chance added</option>
<option value="wr:1">Highest win rate</option><option value="n:1">Most buys</option></select></label>
<span class="faint num" data-count aria-live="polite"></span></div>"""


def item_rows(rows: list[dict], scale: float, blurbs: bool = False, table_id: str = "", dw_label: str = "ΔW", chips: bool = False) -> str:
    out = []
    for s in rows:
        it = S["items"].get(s["key"], {"name": s["key"], "img": ""})
        v = verdict(s)
        extra = item_blurb(s["key"], it) if blurbs else ""
        out.append(f"""<tr {row_attrs(it['name'], s, v)}>
<td class="col-item"><div class="item"><img src="{e(it['img'])}" alt="" width="44" height="32" loading="lazy"><span><a class="name" href="{item_url(s['key'])}">{e(it['name'])}</a>{grade_chip(s['key']) if chips else ''}{vtag(v)}{extra}</span></div></td>
{stat_cells(s, scale, v)}""")
    return table("Item", "".join(out), table_id, dw_label)


def hero_rows(rows: list[tuple[dict, dict]], scale: float, table_id: str = "", dw_label: str = "ΔW") -> str:
    """One item across heroes: rows are (hero, stats) pairs."""
    out = []
    for h, s in rows:
        v = verdict(s)
        out.append(f"""<tr {row_attrs(h['name'], s, v)}>
<td class="col-item"><div class="item"><img src="{e(h['img'])}" alt="" width="44" height="25" loading="lazy"><span><a class="name" href="/heroes/{h['slug']}/">{e(h['name'])}</a>{vtag(v)}</span></div></td>
{stat_cells(s, scale, v)}""")
    return table("Hero", "".join(out), table_id, dw_label)


def myth_item(key: str) -> tuple[str, str]:
    """(name, icon url) for the win rate lies lists: the 7.42a item data first (it has the new items), else site.json."""
    old = S["items"].get(key) or {}
    if HB:
        return HB.item_name(key), HB.item(key).get("img") or old.get("img", "")
    return old.get("name", key), old.get("img", "")


def myth_rows(min_buys: int) -> tuple[list[dict], list[dict], str]:
    """(rows, all rows, what they are). The 7.42a 5-minute items when the herobuild export is there (same window as
    every other ΔW on the site), else the old first-core-item rows. Only items with a page. dw is the 5-minute ΔW in the first case."""
    if HB and HB.index.get("items"):
        pages = home_pages()
        pool = [dict(r, dw=r["dw5"], n=r.get("buys") or r.get("n") or 0) for r in HB.index["items"]
                if r.get("dw5") is not None and r.get("wr") is not None and r.get("key") in pages]
        best: dict[str, dict] = {}  # one row per item: keep only the most-bought Dagon level
        for r in pool:
            name = "dagon" if r["key"].startswith("dagon_") else r["key"]
            if name not in best or r["n"] > best[name]["n"]:
                best[name] = r
        pool = list(best.values())
        if pool:
            return [r for r in pool if r["n"] >= min_buys and hb.verdict(r) != "thin"], pool, "core item"
    return [s for s in S["overall"] if s["n"] >= min_buys and verdict(s) != "thin"], S["overall"], "first core item"


def myth_lists(min_buys: int = MYTH_BUYS, skip: frozenset[str] = frozenset(), fold: bool = False) -> str:
    """Win rate against ΔW: the items where the two disagree. fold: the lists sit in a <details> (closed on phones;
    site.js opens it on wider screens)."""
    rows, pool, what = myth_rows(min_buys)
    if not pool:
        return ""
    judge = verdict if pool is S["overall"] else hb.verdict
    rows = [r for r in rows if r["key"] not in skip]
    average = sum(s["wr"] * s["n"] for s in pool) / sum(s["n"] for s in pool)
    over = sorted((s for s in rows if s["wr"] > average + MYTH_GAP and judge(s) != "helps"), key=lambda s: -s["wr"])[:5]
    under = sorted((s for s in rows if s["wr"] < average - MYTH_GAP and judge(s) == "helps"), key=lambda s: s["wr"])[:5]

    def column(title: str, note: str, picks: list[dict]) -> str:
        if not picks:
            return ""
        lines = "".join(
            f'<li><img src="{e(myth_item(s["key"])[1])}" alt="" width="44" height="32" loading="lazy">'
            f'<a class="name" href="{item_url(s["key"])}">{e(myth_item(s["key"])[0])}</a>'
            f'<span class="num myth-wr">{s["wr"]:.0f}% win rate</span>'
            f'<b class="num {judge(s)}">{hb.dwp(s["dw"])}</b></li>' for s in picks)
        return f'<div class="myth"><h3>{title}</h3><p class="faint">{note}</p><ol>{lines}</ol></div>'

    columns = (column("Overrated", "Win rate looks good, but there's no clear gain once you count how far ahead buyers already were.", over)
               + column("Underrated", "Win rate looks poor, yet win chance goes up after the buy: its whole likely range is above 0.", under))
    if not columns:
        return ""
    lists = f'<div class="myths">{columns}</div>'
    if fold:
        lists = f'<details class="myth-fold" data-wide-open><summary>Overrated and underrated items</summary>{lists}</details>{OPEN_WIDE}'
    return f"""<div class="head gap"><h2>Where win rate lies</h2>
<p>The average {what} wins {average:.1f}% of games. These sit at least {MYTH_GAP:.0f} point from that, with {min_buys}+ buys, and ΔW tells a different story.</p></div>
{lists}"""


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


def site_matches() -> int:
    """The one ranked-games total the pages quote: the 7.42a export's when it is loaded (hero pages show it), else the build's."""
    return HB.meta["matches"] if HB and not HB.mock else S["totals"]["matches"]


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


def scope_bar(stats: dict, today: date | None = None, threshold: int | None = None) -> str:
    w = data_window(stats)
    plural = "Patches" if len(w["patches"]) > 1 else "Patch"
    return (f'<div class="scope-bar" role="region" aria-label="About the data"><div class="wrap num" tabindex="0">'  # it scrolls on phones
            f'<span>{plural} <b>{e(" and ".join(w["patches"]))}</b></span><span>Rank <b>{e(stats["scope"]["rank"])}</b></span>'
            f'<span>Games from <b>{e(date_range(w))}</b></span>'
            f'<span><b>{site_matches() if stats is S else w["matches"]:,}</b> ranked games</span><span class="upd">Updated <b>{stats["generated"][:10]}</b></span>'
            f'</div></div>{age_notice(w, today, threshold)}')


PROOF_JSON = Path(os.environ.get("DOTAWPA_PROOF", ROOT / "web" / "public" / "stats" / "proof.json"))  # src/proof_pack.py


@functools.lru_cache(maxsize=None)
def proof_body(path: Path) -> str:
    """The /proof/ page body, or "" when it can't be built; every link to /proof/ asks this first."""
    if not path.exists():
        return ""
    return proof_page.body(S, json.loads(path.read_text(encoding="utf-8")), NAME)


def proof_link(before: str, text: str, after: str = "") -> str:
    return f'{before}<a href="{proof_page.PATH}">{text}</a>{after}' if proof_body(PROOF_JSON) else ""


NAV_MAIN = (("home", "/", "Home"), ("heroes", "/heroes/", "Heroes"), ("items", "/items/", "Items"),
            ("tierlist", "/tier-list/", "Tier List"), ("tiers", "/tiers/", "Hero tiers"),
            ("draft", "/draft/", "Counter build"))
NAV_MORE = (("compare", "/compare/", "Compare heroes"), ("counter", "/counter/", "Counter picks"),
            ("method", "/how-dw-works/", "How ΔW works"), ("proof", proof_page.PATH, "Can you trust it?"))
SPONSOR = {"enabled": True, "name": "SecretLeague", "url": "https://secretshopdota.co.uk/", "logo": "/assets/secretleague.png",
           **(cfg.get("sponsor") or {})}  # the sidebar badge; the brand itself no longer leans on SecretLeague
# The sidebar's Site tour button (every page): the home replays the intro and then the tour (site/static/intro.js).
# Called "Site tour", not "Guide": a guide on this site is the in-game Dota 2 build guide download.
TOUR_PATH = "/?guide=1"
# Black tile, yellow delta, a rising line through it: the win chance going up after a buy.
LOGO_SVG = ('<svg class="logo" viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">'
            '<rect width="40" height="40" rx="9" fill="var(--logo-tile)"/>'
            '<path d="M20 7 L34 32 H6 Z" fill="var(--gold)"/>'
            '<path d="M4 30 L15 22 L21 25 L36 10" fill="none" stroke="var(--logo-tile)" stroke-width="3.2" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def wordmark(name: str) -> str:
    """The header wordmark: 'Borty' light, 'Dota' heavy in yellow, no space (brand.split)."""
    head, tail = brand.split(name)
    return (f'<span class="wm" translate="no"><span class="wm-a">{e(head)}</span>'
            + (f'<span class="wm-b">{e(tail)}</span>' if tail else "") + "</span>")


# Runs before paint: a saved choice wins, else the system setting, else dark.
THEME_BOOT = ("document.documentElement.classList.add('js');try{var t=localStorage.getItem('dotawpa-theme');"
              "if(t==='light'||t==='dark')document.documentElement.dataset.theme=t}catch(e){}")


OPEN_WIDE = hb.OPEN_WIDE
# /search/?q=: the filter and the note line are in place before the list is drawn (site.js then counts the matches).
SEARCH_BOOT = ("<script>var q=(new URLSearchParams(location.search).get('q')||'').trim();if(q){var s=document.createElement('style');s.id='search-pre';"
               "s.textContent='[data-search-page] li:not([data-name*=\"'+CSS.escape(q.toLowerCase())+'\"]){display:none}';"
               "document.head.append(s);document.getElementById('search-note').textContent='Matches for \"'+q+'\"'}</script>")


# /assets/ is served "immutable" for a year, so script and style links carry ?v=<hash of site/static>.
# Without it, returning visitors keep running old JS after a deploy (2026-12-02: /me/ showed a stale plan badge).
ASSET_REF = re.compile(r'(?<=")/assets/[\w.-]+\.(?:js|css)(?=")')


def asset_version() -> str:
    global _ASSET_V
    if _ASSET_V is None:
        import hashlib
        h = hashlib.sha256()
        for f in sorted((ROOT / "site" / "static").rglob("*")):
            if f.is_file():
                h.update(f.name.encode() + f.read_bytes())
        _ASSET_V = h.hexdigest()[:10]
    return _ASSET_V


_ASSET_V: str | None = None
# Nav items with a founder perk: shown in yellow with a star.
PREMIUM_NAV = {"draft"}
WORDMARK = wordmark(NAME)


def sponsor_badge() -> str:
    """The sidebar sponsor badge, from site_config.json "sponsor" (enabled=false: none)."""
    if not SPONSOR.get("enabled"):
        return ""
    return (f'<a class="sponsor" href="{e(SPONSOR["url"])}" rel="noopener sponsored"><img src="{e(SPONSOR["logo"])}" alt="" '
            f'width="40" height="40" loading="lazy"><span>Sponsored by <b translate="no">{e(SPONSOR["name"])}</b></span></a>')


def website_ld() -> str:
    """The home page's WebSite JSON-LD: the name search engines show for the site. alternateName keeps the spaced
    form and the old name, so searches for SecretStats still find us after the rename."""
    alt = [n for n in (brand.BRAND_SPACED, cfg.get("former_name")) if n and n != NAME]
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": NAME, "url": f"{BASE}/", **({"alternateName": alt} if alt else {})}
    data = json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c")  # outside the f-string: Python < 3.12
    return f'<script type="application/ld+json">{data}</script>'


def web_manifest() -> str:
    """/site.webmanifest: the name, icons and shortcut a phone uses when the site is added to the home screen."""
    def icon(file: str, size: int, **more: str) -> dict:
        return {"src": f"/assets/{file}", "sizes": f"{size}x{size}", "type": "image/png", **more}
    return json.dumps({"name": f"{brand.BRAND_SPACED}: {cfg['tagline']}", "short_name": brand.SHORT_NAME,
                       "description": cfg["tagline"], "start_url": "/", "scope": "/", "display": "standalone",
                       "background_color": "#121417", "theme_color": "#121417",
                       "icons": [{"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml"},
                                 icon("icon-192.png", 192), icon("icon-512.png", 512),
                                 icon("icon-maskable-512.png", 512, purpose="maskable")],
                       "shortcuts": [{"name": "Counter build", "url": "/draft/", "icons": [icon("icon-192.png", 192)]}]},
                      ensure_ascii=False)


def crumbs_ld(*trail: tuple[str, str]) -> str:
    """BreadcrumbList structured data from (name, path) pairs."""
    items = [{"@type": "ListItem", "position": i, "name": n, "item": f"{BASE}{p}"} for i, (n, p) in enumerate(trail, 1)]
    data = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items})
    return f'<script type="application/ld+json">{data}</script>'


def fit(first: str, *more: str) -> str:
    """A meta description: add each further sentence only while the whole stays within 160 characters."""
    for part in more:
        if part and len(first) + len(part) < 160:
            first += " " + part
    return first


def path_words(names: list[str]) -> str:
    """A build path in words; an item bought several times in a row (Alchemist's gift Scepters) is named once."""
    runs = [(n, len(list(g))) for n, g in itertools.groupby(names)]
    return ", ".join(n if c == 1 else f"{n} ×{c}" for n, c in runs)


def page(path: str, title: str, desc: str, body: str, active: str = "", extra_head: str = "",
         image: str = "", image_alt: str = "", scope: str | None = None, body_class: str = "", overlay: str = "") -> None:
    """image: a site path to a 1200x630 PNG for link previews (og:image); without one, a plain text preview.
    body_class: a page-wide hook for CSS (e.g. "pg-wide": a wider column on big screens, scope bar and footer included).
    overlay: fixed layers outside the page column, last in <body> (the home's first-visit intro)."""
    url = f"{BASE}{path}"
    for spare in (f" | {NAME}", f", patch {S['scope']['patch']}", f", patch {HB.meta['patch'] if HB else ''}",  # they differ on patch day
                  ": win chance added"):  # search results cut a title off at about 70
        if len(title) > 70:
            title = title.replace(spare, "")
    if not image:
        image = site_share_image()
        image_alt = f"{NAME}: {cfg['tagline']}" if image else ""
    og_image = (f'<meta property="og:image" content="{BASE}{image}"><meta property="og:image:width" content="{CARD_W}">'
                f'<meta property="og:image:height" content="{CARD_H}"><meta property="og:image:alt" content="{e(image_alt)}">'
                f'<meta property="og:image:type" content="image/png"><meta name="twitter:card" content="summary_large_image">'
                f'<meta name="twitter:image" content="{BASE}{image}"><meta name="twitter:image:alt" content="{e(image_alt)}">') if image else '<meta name="twitter:card" content="summary">'
    nav = "".join(
        (f'<a class="nav-prem" href="{href}"{CURRENT if key == active else ""} title="Founders get unlimited counter builds">{label}'
         f'<span class="prem-star vm vm-star" aria-hidden="true">★</span><span class="sr"> (unlimited for founders)</span></a>' if key in PREMIUM_NAV else
         f'<a href="{href}"{CURRENT if key == active else ""}>{label}</a>')
        for key, href, label in NAV_MAIN
    )
    more = "".join(f'<a href="{href}"{CURRENT if key == active else ""}>{label}</a>' for key, href, label in NAV_MORE
                   if key != "proof" or proof_body(PROOF_JSON))
    doc = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website"><meta property="og:site_name" content="{e(NAME)}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{url}">
<meta name="twitter:title" content="{e(title)}"><meta name="twitter:description" content="{e(desc)}">
{og_image}
<meta name="theme-color" content="#121417" media="(prefers-color-scheme: dark)">
<meta name="theme-color" content="#f7f6f2" media="(prefers-color-scheme: light)">
<script>{THEME_BOOT}</script>
<link rel="preconnect" href="https://cdn.cloudflare.steamstatic.com">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="manifest" href="/site.webmanifest">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<meta name="application-name" content="{e(NAME)}"><meta name="apple-mobile-web-app-title" content="{e(brand.SHORT_NAME)}">
<link rel="preload" href="/assets/fonts/unbounded-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/ibm-plex-sans-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/ibm-plex-sans-latin-600-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/assets/site.css"><link rel="stylesheet" href="/assets/sort.css">
<script src="/assets/site.js" defer></script><script src="/assets/sort.js" defer></script>
<script src="/assets/itemtip.js" defer></script>
{ANALYTICS}{extra_head}<link rel="stylesheet" href="/assets/fix.css"><link rel="stylesheet" href="/assets/jarvis.css">
</head><body{f' class="{e(body_class)}"' if body_class else ""}>
<a class="skip" href="#main">Skip to content</a>
<header class="side top">
<div class="side-bar">
<a class="mark" href="/" aria-label="{e(NAME)} home">{LOGO_SVG}{WORDMARK}</a>
<a class="findbtn" href="/search/" aria-label="Search heroes and items" data-search-open><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></a>
<button class="menu" type="button" aria-expanded="false" aria-controls="side-panel" data-menu>Menu</button>
</div>
<div class="side-panel" id="side-panel">
<form class="hsearch" role="search" action="/search/" method="get" data-site-search>
<label for="hq">Search heroes and items</label>
<input id="hq" name="q" type="search" placeholder="Search heroes, items" autocomplete="off">
<button type="submit">Search</button>
<ul id="hqres" aria-label="Search results"></ul>
</form>
<nav aria-label="Main">{nav}</nav>
<nav class="nav-more" aria-label="More">{more}</nav>
<div class="side-foot">
<a class="signin"{CURRENT if active == "me" else ""} href="/me/" data-signin><span>Sign in</span></a>
<a class="prem" data-nav-prem{CURRENT if active in ("premium", "founders") else ""} href="{FOUNDERS_PATH if founders_cfg()["enabled"] else "/premium/"}">{e(founder_label()) if founders_cfg()["enabled"] else "Premium"}</a>
<div class="side-duo"><button class="theme" type="button" data-theme-toggle aria-pressed="false">Light theme</button>
<a class="tourbtn" href="{TOUR_PATH}" data-tour-open>Site tour</a></div>
{sponsor_badge()}
</div>
</div>
</header>
<div class="page">
{scope_bar(S) if scope is None else scope}
<main id="main">{body}</main>
<footer><div class="wrap">
<span><span translate="no">{e(NAME)}</span> ranks Dota 2 items by the win chance they add. Ranked All Pick, {e(S['scope']['rank'])}, patch {e(S['scope']['patch'])}.</span>
<span><a href="/how-it-works/">How it works</a> · <a href="/how-dw-works/">How ΔW works</a> · <a href="/tiers/">Hero tiers</a> · <a href="/compare/">Compare heroes</a> · <a href="/compare-items/">Compare items</a> · <a href="/counter/">Counter picks</a> · <a href="/glossary/">Glossary</a> · <a href="/draft/">Counter build</a> · <a href="/premium/">{"Free vs Founder" if founders_cfg()["enabled"] else "Premium"}</a>{_founders_foot()} · <a href="/privacy/">Privacy</a></span>
<span class="credit">Powered by <a href="https://stratz.com/" rel="noopener">STRATZ</a> and <a href="https://www.opendota.com/" rel="noopener">OpenDota</a>. Dota 2 and its art belong to Valve. Not affiliated with Valve.</span>
</div></footer>
</div>
{overlay}</body></html>"""
    doc = ASSET_REF.sub(lambda m: f"{m.group(0)}?v={asset_version()}", doc)
    target = OUT / path.lstrip("/") / "index.html" if path.endswith("/") else OUT / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(doc, encoding="utf-8")


# A hero too new to have any numbers yet: a holding page, a home band and a search entry. The games count comes from
# web/public/stats/new_hero.json ({"hero_id": 150, "games": n}) when the collector has written it.
NEW_HERO = {"id": "150", "name": "Bex & Bogg", "slug": "bex-and-bogg", "released": "9 December 2026",
            "img": "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/bex.png"}
NEW_HERO_PATH = f"/heroes/{NEW_HERO['slug']}/"
NEW_HERO_COUNT = STATS.parent / "new_hero.json"
NEW_HERO_ITEMS = STATS.parent / "new_hero_items.json"  # early item builds (pipeline/export_new_hero.py)


def new_hero_games() -> int:
    """Games collected so far; 0 (shown as no number at all) when the file is missing or unreadable."""
    try:
        d = json.loads(NEW_HERO_COUNT.read_text(encoding="utf-8"))
        return max(0, int(d["games"])) if str(d.get("hero_id")) == NEW_HERO["id"] else 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return 0


def new_hero_img(cls: str) -> str:
    return f'<img class="{cls}" src="{NEW_HERO["img"]}" alt="" width="256" height="144">'


def new_hero_band() -> str:
    return (f'<section class="nh-band"><div class="wrap"><a href="{NEW_HERO_PATH}">{new_hero_img("nh-thumb")}'
            f'<span><b>New hero: {e(NEW_HERO["name"])}</b><span>We&#8217;re collecting games now. See what&#8217;s coming &#8594;</span></span></a></div></section>')


def new_hero_early(d: dict | None) -> str:
    """Early item builds from new_hero_items.json, or "" (the holding page alone) when the file or 7.42a stats are missing."""
    if not d:
        return ""
    pages = home_pages()
    return f'<div class="nh-early-builds">{hb_mod("newhero").render(HB, d, NEW_HERO["slug"], pages)}</div>'


def new_hero_items() -> dict | None:
    nh = hb_mod("newhero")
    return nh.load(NEW_HERO_ITEMS, NEW_HERO["id"]) if nh else None


def build_new_hero() -> str:
    items = new_hero_items()
    early = new_hero_early(items)
    # Two different counts: games collected (new_hero.json, live) and games the early numbers are built from.
    name, games = e(NEW_HERO["name"]), new_hero_games()
    built = (items.get("games") or 0) if early else 0
    from_n = f' · early numbers from <b class="num">{built:,}</b>' if built else ""
    # the early numbers can be newer than the collected count: then the bigger count alone, never "46,444 collected
    # · early numbers from 46,590"
    count = (f'<p class="nh-count"><b class="num">{games:,}</b> {name} {"game" if games == 1 else "games"} collected'
             f'{from_n}.</p>') if games and games >= built else (
        f'<p class="nh-count">Early numbers from <b class="num">{built:,}</b> {name} games.</p>' if built else "")
    body = f"""<section><div class="wrap nh-page"><p class="crumbs"><a href="/heroes/">Heroes</a> / {name}</p>
<h1 class="page-title">{name}</h1>
<p class="faint">New Dota 2 hero, released {NEW_HERO["released"]}.</p>
{new_hero_img("nh-art")}
<p class="nh-lede">We&#8217;re collecting {name} games now. {"Early item builds are below; they firm up as more games come in." if early else "Early item builds (what wins, not just what&#8217;s bought) appear here as games come in over the next few days."}</p>
{count}{early}<p><a href="/heroes/">Builds for every other hero</a> · <a href="/how-dw-works/">How we measure what wins</a></p></div></section>"""
    crumbs = crumbs_ld(("Heroes", "/heroes/"), (NEW_HERO["name"], NEW_HERO_PATH))
    page(NEW_HERO_PATH, f"{NEW_HERO['name']} build: new Dota 2 hero | {NAME}",
         f"{NEW_HERO['name']} is Dota 2's new hero. " + ("Early item builds: what clearly helps, what hurts, what is bought and the skill order."
                                                         if early else "Item builds ranked by win chance added are coming as games are collected."),
         body, active="heroes", extra_head=(hb_head() if early else "") + crumbs, scope="")
    return NEW_HERO_PATH


def search_aliases() -> dict[str, list[str]]:
    """{hero or item name: short names players type}, from search_aliases.json. A name that is no hero or item
    (a typo, or something renamed or removed) fails the build."""
    aliases = json.loads((SITE / "search_aliases.json").read_text(encoding="utf-8"))
    known = {h["name"] for h in json.loads(ROLES_PATH.read_text(encoding="utf-8"))["heroes"].values()}
    known |= {i["n"] for i in json.loads((SITE / "static" / "item-tips.json").read_text(encoding="utf-8")).values()}
    dead = sorted(set(aliases) - known)
    if dead:
        raise ValueError(f"search_aliases.json: no hero or item called {', '.join(dead)}")
    return aliases


def search_index(heroes: list[dict]) -> list[list]:
    """Names and page URLs only, as [name, url, kind] plus [aliases] where there are any. No match data."""
    rows = [[h["name"], f"/heroes/{h['slug']}/", "Hero"] for h in sorted(heroes, key=lambda h: h["name"])]
    items = {k: S["items"].get(k, {}).get("name") or HB.item_name(k) for k in sorted(home_pages())}
    rows.append([NEW_HERO["name"], NEW_HERO_PATH, "Hero"])
    rows += [[name, item_url(k), "Item"] for k, name in sorted(items.items(), key=lambda kv: kv[1].lower())]
    rows.append(["Hero tier list", TIERS_PATH, "Page"])
    rows.append(["Compare heroes", COMPARE_PATH, "Page"])
    rows.append(["Compare items", ICOMPARE_PATH, "Page"])
    rows.append(["Counter picks", COUNTER_PATH, "Page"])
    rows.append(["Glossary", GLOSSARY_PATH, "Page"])
    aliases = search_aliases()
    return [[*r, aliases[r[0]]] if r[0] in aliases else r for r in rows]


def build_search(heroes: list[dict]) -> None:
    """/assets/search-index.json for the header box, and /search/ as a plain link list (the no-JS fallback)."""
    idx = search_index(heroes)
    (OUT / "assets" / "search-index.json").write_text(json.dumps(idx, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

    def block(kind: str, title: str) -> str:
        links = "".join(f'<li data-name="{e(n.lower())}" data-alias="{e(" ".join(sum(a, [])))}"><a href="{u}">{e(n)}</a></li>'
                        for n, u, k, *a in idx if k == kind)
        return f'<h2>{title}</h2><ul class="plain-list">{links}</ul>'
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">Search</h1>
<p>Every hero and item page. Type a name below to jump to it, or press Search to filter this list.</p>
{home_search("page", "Search heroes and items")}</div>
<p id="search-note" class="faint" role="status" aria-live="polite"></p>{SEARCH_BOOT}
<div data-search-page>{block("Hero", "Heroes")}{block("Item", "Items")}{block("Page", "Pages")}</div></div></section>"""
    page("/search/", f"Search heroes and items | {NAME}", "Find a Dota 2 hero or item page.", body,
         extra_head='<meta name="robots" content="noindex,follow">')


def search_box(heroes: list[dict]) -> str:
    aliases = search_aliases()
    data = json.dumps([[h["name"], h["slug"], h["img"], aliases.get(h["name"], [])] for h in [NEW_HERO, *heroes]],
                      separators=(",", ":")).replace("<", "\\u003c")
    return f"""<div class="search" data-hero-search>
<label class="faint" for="q">Find your hero</label>
<input id="q" type="search" placeholder="Search a hero, like Sniper" autocomplete="off">
<ul id="qres"></ul>
</div>
<script type="application/json" id="hero-index">{data}</script>"""


def index_hero(hero_id: str | None) -> dict:
    """The 7.42a export's index row for a hero, the one source of hero games and win rate. {} without it."""
    return next((x for x in (HB.index.get("heroes") or []) if str(x.get("id")) == str(hero_id)), {}) if HB else {}


def hero_games(h: dict) -> int:
    return index_hero(h.get("id")).get("games") or h["buys"]


def hero_record(hero_id: str) -> tuple[int, float | None, int | None]:
    """(games, win rate, wins): from the export, else the matchup file (wins rebuilt from its rounded rate)."""
    x = index_hero(hero_id)
    if x:
        return x.get("games") or 0, x.get("wr"), x.get("wins")
    n, wr = (MATCHUPS.get("hero", {}).get(hero_id, {}).get("all") or [0, None])[:2]
    return n, wr, None if wr is None else round(n * wr / 100)


def hero_grid(heroes: list[dict]) -> str:
    top = max(map(hero_games, heroes))
    return '<div class="grid">' + "".join(
        f'<a class="tile" href="/heroes/{h["slug"]}/"><img src="{e(h["img"])}" alt="" width="256" height="144" loading="lazy">'
        f'<span class="meter" aria-hidden="true"><i style="width:{hero_games(h) / top * 100:.0f}%"></i></span>'
        f'<span><b>{e(h["name"])}</b><em class="num">{hero_games(h):,}</em></span></a>'
        for h in heroes) + "</div>"


def home_pages() -> set[str]:
    """Item keys that have a page: the old-shape items, the export-only ones and the new 7.42 items."""
    return {s["key"] for s in S["overall"]} | set(EXPORT_ONLY) | {r["key"] for r in new_items()}


def home_item_link(key: str, name: str, pages: set[str]) -> str:
    return f'<a href="{item_url(key)}">{e(name)}</a>' if key in pages else f"<span>{e(name)}</span>"


def home_board(pages: set[str], limit: int = 6) -> str:
    """The first thing on the site: items adding the most win chance right now (v1.2 export, 5-minute ΔW).
    Only items with SOLID+ buys whose likely range stays above zero, so the list never shows a thin number."""
    if not HB:
        return ""
    rows = [r for r in (HB.index.get("items") or []) if r.get("dw5") is not None
            and (r.get("buys") or r.get("n") or 0) >= HOME_MIN_BUYS
            and hb.verdict(dict(r, n=r.get("buys") or r.get("n") or 0)) == "helps"]
    rows = sorted(rows, key=lambda r: -r["dw5"])[:limit]
    if not rows:
        return ""
    top = rows[0]["dw5"]
    li = "".join(
        f'<li><span class="rk num">{i}</span><img src="{e(HB.item(r["key"]).get("img", ""))}" alt="" width="44" height="32">'
        f'<span class="bn">{home_item_link(r["key"], HB.item_name(r["key"]), pages)}'
        f'<span class="faint num">{(r.get("buys") or r.get("n") or 0):,} buys</span></span>'
        f'<span class="bb" aria-hidden="true"><i style="--w:{max(4, r["dw5"] / top * 100):.0f}%"></i></span>'
        f'<b class="num">{e(hb.dwp(r["dw5"]))}</b></li>'
        for i, r in enumerate(rows, 1))
    return (f'<div class="board"><div class="board-head"><h2>Adding the most win chance</h2>'
            f'<p class="faint">Win chance gained in the 5 minutes after the buy, vs where the buyer already was. All heroes. '
            f'Only items that clearly help, with {HOME_MIN_BUYS}+ buys.</p></div>'
            f'<ol class="board-list">{li}</ol><p class="board-more"><a href="/items/">Every item, ranked</a></p></div>')


# The first screen's main button. site_config.json "games_report_live": false points it at the free counter build
# while the /me/ games report is down (STRATZ blocks Cloudflare Workers); true brings back Steam sign-in.
GAMES_REPORT_LIVE = bool(cfg.get("games_report_live"))


def home_cta() -> str:
    """Steam sign-in to grade your games when the report works (site.js swaps it to /me/ once signed in), else the draft."""
    # an outline button: the home's one yellow action is the hero build (v2, 2026-12-15: three yellow buttons competed)
    if GAMES_REPORT_LIVE:
        return (f'<a class="btn line steam" href="/auth/steam/login" data-games-cta>{STEAM_SVG}'
                f'<span>Sign in with Steam to grade your games</span></a>')
    return '<a class="btn line steam" href="/draft/"><span>Try the free counter build</span></a>'


def home_hook() -> list[dict]:
    """The first screen's proof: three items a plain win rate can't tell you about, every number read from the export.
    A row is left out when the export no longer backs its claim (its likely range must be clear of zero)."""
    if not HB:
        return []

    def item(key: str) -> dict:
        return HB.item_file(key) or {}

    def state(f: dict, name: str) -> dict:
        return next((c for c in f.get("context") or [] if c.get("state") == name), {})

    def up(r: dict) -> bool:
        return r.get("dw5") is not None and r.get("lo") is not None and r["lo"] > 0

    rows = []
    f = item("rapier")
    behind, ahead = state(f, "behind"), state(f, "ahead")
    if up(behind) and ahead.get("hi") is not None and ahead["hi"] < 0:
        rows.append({"key": "rapier", "name": HB.item_name("rapier"), "word": "from behind", "dw": behind["dw5"],
                     "note": f"While ahead: {hb.dwp(ahead['dw5'])}"})
    f = item("refresher")
    behind = state(f, "behind")
    if up(behind) and f.get("wr") is not None and f.get("w0") is not None:
        rows.append({"key": "refresher", "name": HB.item_name("refresher"), "word": "from behind", "dw": behind["dw5"],
                     "note": f'<span class="num">{f["wr"]:.1f}%</span> win rate, but buyers were already at {f["w0"]:.1f}%'})
    first = (item("dagon").get("timing") or [{}])[0]
    if up(first) and first.get("tier") == "solid":
        rows.append({"key": "dagon", "name": HB.item_name("dagon"), "word": f"by {first['to']} min", "dw": first["dw5"],
                     "note": f"Bought at minute {first['from']} to {first['to']}"})
    return rows


def hook_row(s: dict, scale: float) -> str:
    """One item in the hook: when it was bought, and what that buy changed (ΔW)."""
    width = max(6, abs(s["dw"]) / scale * 50)
    return (f'<li class="hk-row helps"><img src="{e(myth_item(s["key"])[1])}" alt="" width="58" height="42">'
            f'<a class="hk-name" href="{item_url(s["key"])}">{e(s["name"])}</a>'
            f'<p class="hk-wr">{s["note"]}</p>'
            f'<p class="hk-dw"><span class="hk-word">{e(s["word"])}</span> <b class="num">{e(hb.dwp(s["dw"]))}</b> win chance</p>'
            f'<span class="hk-bar" aria-hidden="true"><i style="--w:{width:.0f}%"></i></span></li>')


def home_hook_card(caption: bool = True) -> str:
    """caption=False: the home says the same thing in the text beside the card."""
    rows = home_hook()
    if not rows:
        return ""
    scale = max(abs(s["dw"]) for s in rows)
    cap = ('<figcaption>One win rate per item can&#8217;t show this: when you buy it, and whether you&#8217;re ahead, change what it '
           'does. ΔW only counts what changes in the 5 minutes after the buy. '
           '<a href="/how-dw-works/">How ΔW works</a></figcaption>') if caption else ""
    return f'<figure class="hook"><ol class="hk-list">{"".join(hook_row(s, scale) for s in rows)}</ol>{cap}</figure>'


def home_search(prefix: str = "home", label: str = "Find a hero or item", button: str = "btn primary") -> str:
    """Heroes and items, the same index as the header box. Without JS it submits to /search/.
    Also on /search/ and the 404 page (prefix keeps the ids unique next to the header box). The home passes an outline
    button: yellow there is for the hero build."""
    return f"""<form class="search home-search" role="search" aria-label="{label}" action="/search/" method="get" data-site-search>
<label for="{prefix}-q">{label}</label>
<div class="hs-row"><input id="{prefix}-q" name="q" type="search" placeholder="Try Bex &amp; Bogg or Rapier…" autocomplete="off">
<button class="{button}" type="submit">Search</button></div>
<ul id="{prefix}-qres" aria-label="Search results"></ul>
</form>"""


HOME_PICKS = 12  # hero tiles on the home picker, most played first (phones show the first 6)


def home_preview(h: dict, pages: set[str]) -> tuple[str, str]:
    """(role, html) of what to build next on one hero: the hero page's answer bar rail and evidence, for the hero's
    default role. ("", "") without 7.42a data for the hero or when the data is too thin to name an order."""
    card = hb_mod("card")
    hero = HB.hero(h["id"]) if card and h.get("id") is not None else None
    if not hero:
        return "", ""
    pos = hb.default_position(hero)
    build = (hero.get("positions") or {}).get(pos) or {}
    back = card.pos_href(h["slug"], pos, pos)[len("/heroes/"):].rstrip("/")
    return hb.POS_NAME.get(pos, "All roles"), card.preview(HB, build, pos, back, pages)


def pick_tile(h: dict, i: int, preview: bool, on: bool) -> str:
    """One hero on the home picker. preview: there is a build pane for it (data-hp ties the two)."""
    attrs = (' class="pk on"' if on else ' class="pk"') + (f' data-hp="{e(h["slug"])}"' if preview else "")
    lazy = ' loading="lazy"' if i >= 6 else ""  # the first 6 are on the first screen at every width
    return (f'<li><a{attrs} href="/heroes/{e(h["slug"])}/"><img src="{e(h["img"])}" alt="" width="256" height="144"{lazy}>'
            f'<span class="pk-t"><b>{e(h["name"])}</b><em class="num">{hero_games(h):,} games</em>'
            f'</span></a></li>')


def home_pick(heroes: list[dict], total: int, pages: set[str]) -> tuple[str, str]:
    """(picker, preview): the home's main job, first. Pick a hero (search, or one of the most played) and see what to
    build next. Wide screens show the build beside the tiles, narrower ones between the search and the tiles: pointing
    at or focusing a tile swaps it (site.js); the tiles stay plain links to the hero page."""
    top = heroes[:HOME_PICKS]
    panes = [(h, *home_preview(h, pages)) for h in top]
    panes = [(h, role, html) for h, role, html in panes if html]
    has = {h["slug"] for h, _r, _x in panes}
    first = panes[0][0]["slug"] if panes else ""
    tiles = "".join(pick_tile(h, i, h["slug"] in has, h["slug"] == first) for i, h in enumerate(top))
    preview = ""
    if panes:
        body = "".join(
            f'<div class="hp-pane" id="hp-{e(h["slug"])}"{" hidden" if i else ""}>'
            f'<p class="hp-k">What to build next</p>'
            f'<h2 class="hp-h"><a href="/heroes/{e(h["slug"])}/">{e(h["name"])}</a> <span>{e(role)}</span></h2>{html}'
            f'<p class="hp-go"><a class="btn primary" href="/heroes/{e(h["slug"])}/">Full {e(h["name"])} build</a>'
            f'<span>ΔW = win chance gained in the 5 minutes after the buy. <a href="/how-dw-works/">How ΔW works</a></span></p></div>'
            for i, (h, role, html) in enumerate(panes))
        preview = (f'<aside class="hp hud" aria-label="Build preview" data-hp-box>'
                   f'<p class="hp-hint">Point at a hero to see their build here.</p>{body}</aside>')
    return (f'<div class="pick" role="group" aria-labelledby="pick-h"><div class="pick-head"><h2 id="pick-h">Pick your hero</h2>'
            f'<a href="/heroes/">All {total} heroes</a></div>'
            f'<ul class="pick-grid" aria-label="Most played heroes">{tiles}</ul>'
            f'<p class="pick-note">Most played first, with the games in our data. More games, sharper answers.</p></div>', preview)


def home_paths() -> str:
    # drawn, like the sidebar's star: the display font has no ★ glyph (it showed as a box)
    STAR = '<span class="prem-star vm vm-star" aria-hidden="true">★</span><span class="sr-only"> (premium feature)</span>'  # noqa: N806
    paths = (("/heroes/", "Heroes", "What to buy on your hero, by role and timing"),
             ("/items/", "Items", "Every item ranked by the win chance it adds"),
             (ITEM_TIER_LIST_PATH, "Tier list", "S to D, or make your own"),
             ("/draft/", "Counter build", "Your hero against their five: the items for that game"))
    links = "".join(
        f'<li><a href="{href}"><b>{title}{STAR if href == "/draft/" else ""}</b><span>{text}</span></a></li>'
        for href, title, text in paths)
    return f'<nav class="paths" aria-label="Start here"><ul>{links}</ul></nav>'


def home_trust(games: int, buys: int, acc: float) -> str:
    steps = (
        ("Real games", f'<b class="num" data-count="{games}">{games:,}</b> ranked {e(S["scope"]["rank"])} games on patch '
                       f'{e(S["scope"]["patch"])}, <b class="num" data-count="{buys}">{buys:,}</b> item buys.'),
        ("A win chance for every minute", f'A model reads each game state and calls the winner '
                                          f'<b class="num">{round(acc)}%</b> of the time.'),
        ("Before and after the buy", "ΔW is the buyer's win chance 5 minutes after the buy, minus where they already were."),
    )
    lis = "".join(f'<li><h3>{t}</h3><p>{body}</p></li>' for t, body in steps)
    return (f'<div class="trust-how"><div class="head"><h2>How it works</h2>'
            f'<p>Not a win rate: a before and after for every buy.</p></div><details class="myth-fold" data-wide-open>'
            f'<summary>The {len(steps)} steps</summary><ol class="hsteps">{lis}</ol></details>{OPEN_WIDE}'
            f'<p class="more"><a href="/how-dw-works/">How ΔW works</a>{proof_link(" · ", "Can you trust it?")}</p>'
            f'</div>')


def home_founders() -> str:
    """The founder offer beside the proof: price, what stays free, the three founder features (Live or Coming soon in
    words, each linking to its section on /go-premium/). Links only: nothing on the home charges."""
    f = founders_cfg()
    if not f["enabled"]:
        return ""
    live = go_premium.live_features(SITE / "static")
    feats = "".join(
        f'<li><a href="{go_premium.PATH}#{anchor}">{e(name)}</a>{go_premium.state(fid in live)}<span>{e(founder)}</span></li>'
        for fid, name, _ex, _free, founder, anchor in go_premium.FEATURES)
    return (f'<div class="fnd"><h2>Founders: {e(f["price"])}, first {f["limit"]}</h2>'
            f'<p>Every site page stays free. Founders get their full games report, no ads, and the price locked.</p>'
            f'<ul class="fnd-list">{feats}</ul>'
            f'<p class="more"><a href="{FOUNDERS_PATH}">What founders get</a> · <a href="{go_premium.PATH}">See all three up close</a></p></div>')


def home_why(hook: str) -> str:
    """The hook (items a win rate gets wrong) beside what it means, then the second actions: your own games, rankings."""
    act = f'<div class="lead-cta">{home_cta()}<a class="lead-alt" href="/items/">See the item rankings</a></div>'
    if not hook:
        return f'<section class="tight"><div class="wrap">{act}</div></section>'
    return (f'<section class="why"><div class="wrap why-duo"><div class="why-text"><h2>A win rate can&#8217;t show this</h2>'
            f'<p>When you buy an item, and whether you&#8217;re ahead or behind, change what it does. A win rate mixes all of '
            f'that into one number. ΔW only counts what changes in the 5 minutes after each buy.</p>'
            f'<p class="more"><a href="/how-dw-works/">How ΔW works</a></p>{act}</div>{hook}</div></section>')


# ---- First-visit intro and site tour (D2, 2026-12-15; docs/design/intro-concepts.md, concept A "HUD drop") ----
# The intro is a see-through layer over the finished home page: it plays once, at most 2.5 s, Skip from the first
# frame, any click/key/scroll ends it. The boot (site/static/intro-boot.js) is inlined in <head> so it starts with the
# first paint; intro.css and intro.js are linked on the home only. Words come from site_config.json.
BRAND_SPACED = brand.BRAND_SPACED
SLOGAN = brand.SLOGAN
INTRO_CFG = {"enabled": True, "signature": "", **(cfg.get("intro") or {})}
INTRO_BOOT_FILE = SITE / "static" / "intro-boot.js"


def intro_boot() -> str:
    """intro-boot.js for a <script> in <head>: comments and indents dropped (it is a few hundred bytes)."""
    src = re.sub(r"/\*.*?\*/", "", INTRO_BOOT_FILE.read_text(encoding="utf-8"), flags=re.S)
    return "".join(line.strip() for line in src.splitlines())


def brand_lockup(name: str) -> str:
    """'Borty Dota' in the wordmark's two weights: the last word heavy and yellow, the rest light."""
    head, _sp, tail = name.rpartition(" ")
    return (f'<span class="wm-a">{e(head)}</span> ' if head else "") + f'<span class="wm-b">{e(tail)}</span>'


def intro_layer() -> str:
    """The logo-drop layer. Shown only while <html> has intro-on (the boot sets it). The stage is aria-hidden: it says
    the brand, and the page itself is all there underneath. Skip is a real button, on screen from the first frame."""
    logo = LOGO_SVG.replace('class="logo"', 'class="in-logo"', 1)
    shards = "".join(f'<i style="--a:{a}deg"></i>' for a in (20, 80, 140, 200, 260, 320))
    sig = INTRO_CFG.get("signature") or ""
    return (f'<div class="intro"><button class="in-skip" type="button" data-intro-skip>'
            f'<span class="sk-f">Skip intro</span><span class="sk-g">Skip to the tour</span></button>'
            f'<div class="in-stage" aria-hidden="true"><div class="in-scrim"></div>'
            f'<div class="in-hit"><span class="in-flash"></span><b class="in-ring"></b><b class="in-ring in-ring2"></b>'
            f'<span class="in-shards">{shards}</span>{logo}</div>'
            f'<div class="in-copy"><p class="in-l1"><span class="in-wel">Welcome to</span> '
            f'<span class="in-brand" translate="no">{brand_lockup(BRAND_SPACED)}</span></p>'
            + (f'<p class="in-l2">{e(SLOGAN)}</p>' if SLOGAN else "")
            + (f'<p class="in-l3">{e(sig)}</p>' if sig else "")
            + "</div></div></div>")


def tour_steps() -> list[dict]:
    """The site tour (intro.js): a heading, a sentence or two, and where to point. "at" lists [selector, text]: the
    first one on screen wins, and its text (when set) replaces the step's, so phones point at what they show.
    Facts come from the same config as the pages: the founder price, what's free, whether the games report is live."""
    steps = [
        {"h": "Find your hero", "t": "Type a hero or an item. Or pick one of the most played heroes below.",
         "at": [[".pg-home .home-search .hs-row", ""]]},
        {"h": "What to build next",
         "t": "Start items, then the core items in order, each with the win chance it adds (ΔW). "
              "Games and confidence sit underneath, so you can see how sure it is.",
         "at": [[".pg-home [data-hp-box]", ""],
                [".pg-home .pick-grid", "Tap a hero for their build: start items, then the core items in order, each "
                                        "with the win chance it adds (ΔW), plus how many games it comes from."]]},
        {"h": "When to buy it",
         "t": "The minute beside each core item is when players usually get it. A hero's page shows how the win chance "
              "changes when it comes later.",
         "at": [[".pg-home [data-hp-box] .hp-pane:not([hidden]) .r-core", ""],
                [".pg-home .hook", "Timing changes what an item does. These items help most at a certain minute, or "
                                   "from behind. A hero's page shows each item's timing."]]},
    ]
    live = go_premium.live_features(SITE / "static")
    if GAMES_REPORT_LIVE:
        card = ("Sign in with Steam and your latest game gets a grade from A to F, with up to 3 takeaways like "
                "“Black King Bar 5\u00a0min past its best time”. Free.") if "card" in live else (
                "Sign in with Steam to see your own item buys next to the ΔW numbers. Game grades are coming soon.")
        steps.append({"h": "Your games, graded", "t": card,
                      "at": [[".pg-home [data-games-cta]", ""], [".side-foot .signin", ""],
                             [".side [data-menu]", card.replace("Sign in with Steam", "Sign in with Steam (in the menu)", 1)]]})
    f = founders_cfg()
    if f["enabled"]:
        prem = (f"Every page on the site stays free. Founders ({f['price']}, first {f['limit']}) get their full games "
                f"report, no ads, and the price locked.")
        prem_at = [[".pg-home .fnd", ""], ["[data-nav-prem]", ""]]
        prem_h = "Free, or founder"
    else:
        p = cfg.get("premium") or {}
        prem = f"Every page on the site stays free. {p.get('pitch', '')}".strip()
        prem_at = [["[data-nav-prem]", ""]]
        prem_h = "Free, or premium"
    steps.append({"h": prem_h, "t": prem, "at": prem_at})
    steps.append({"h": "Find your way around",
                  "t": "Search, heroes, items, tier lists and the counter build are all in this sidebar. Site tour, at "
                       "the bottom, plays this again.",
                  "at": [[".side .side-panel", ""],
                         [".side [data-menu]", "Heroes, items, tier lists and the counter build are in the menu. "
                                               "Site tour, in the menu, plays this again."]]})
    return steps


def tour_data() -> str:
    """The tour and the offer card's words for intro.js, as JSON in the page (no extra request)."""
    data = {"intro": bool(INTRO_CFG["enabled"]), "steps": tour_steps(),
            "offer": {"h": "New here?", "t": "See where the builds, timings and game reports are.",
                      "go": "Take the 30-second tour", "no": "No thanks",
                      "calm_h": f"Welcome to {BRAND_SPACED}", "calm_t": SLOGAN}}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/json" id="tour-data">{blob}</script>'


def intro_head() -> str:
    """The home's <head> additions: intro.css, the inline boot (only when the intro is on) and intro.js."""
    boot = f"<script>{intro_boot()}</script>" if INTRO_CFG["enabled"] else ""
    return f'<link rel="stylesheet" href="/assets/intro.css">{boot}<script src="/assets/intro.js" defer></script>'


def intro_overlay() -> str:
    return (intro_layer() if INTRO_CFG["enabled"] else "") + tour_data()


def build_home(heroes: list[dict]) -> None:
    """v2 (2026-12-15): the main job first (pick a hero, see what to build next), then related blocks side by side on
    wide screens: the hook with what it means, the top items with where win rate lies, the proof with the founder
    offer. Phones get the same order in one column."""
    t = S["totals"]
    m = (HB.meta if HB else {}) or {}
    games, buys = site_matches(), m.get("buys") or t["buys"]  # games: same count as the scope bar on every page
    acc = (m.get("model") or {}).get("cf_accuracy") or S["model"]["accuracy"]
    by_data = sorted(heroes, key=lambda h: -hero_games(h))
    pages = home_pages()
    pick, preview = home_pick(by_data, len(heroes), pages)
    body = f"""<section class="lead"><div class="wrap home-lead{" has-hp" if preview else ""}">
<div class="hl-main"><h1><s>Win rate</s> lies.</h1>
<p class="lede">See what to build next on your hero. Dota 2 items ranked by the win chance they add after the buy, not by win rate.</p>
{home_search(button="btn line")}</div>
{pick}
{preview}
</div></section>
{new_hero_band()}
{home_why(home_hook_card(caption=False))}
{ad('home-top')}
<section><div class="wrap duo">{home_board(pages)}<div class="duo-myths">{myth_lists(HOME_MIN_BUYS, HOME_SKIP, fold=True)}</div></div></section>
<section class="tight"><div class="wrap">{home_paths()}</div></section>
<section class="trust"><div class="wrap proof-duo">{home_trust(games, buys, acc)}{home_founders()}</div></section>
{ad('home-bottom')}"""
    page("/", f"{NAME}: Dota 2 items ranked by win chance added, patch {S['scope']['patch']}",
         f"Which Dota 2 items gain the most win chance? {buys:,} item buys from {games:,} ranked "
         f"{S['scope']['rank']} games, ranked by the win chance they add, not win rate.", body, active="home",
         extra_head=hb_css(["hb-base.css"]) + intro_head() + website_ld(),
         scope=scope_bar(S).replace('class="scope-bar"', 'class="scope-bar scope-home"', 1), body_class="pg-wide pg-home",
         overlay=intro_overlay())


def timing_block(hero_id: str, s: dict) -> str:
    t = S["timing"].get(f"{hero_id}:{s['key']}", {})
    if not t:
        return ""
    def cell(key, label):
        c = t.get(key)
        if not c:
            return f'<div><b>–</b><span>{label}, too few</span></div>'
        v = verdict({**s, **c})
        return f'<div class="{v}"><b class="num">{hb.dwp(c["dw"])}</b><span class="num">{label}, {c["n"]:,} buys</span></div>'
    name = e(S["items"][s["key"]]["name"])
    return f"""<h3 class="sub">{name}: when it's bought</h3>
<div class="timing">{''.join(cell(*p) for p in PHASES)}</div>
<div class="timing three">{''.join(cell(*p) for p in STATES)}</div>"""


def order_rows(order: str, hero_id: str | None = None) -> list[dict]:
    """5-minute rows for the 1st/2nd/3rd core item, all heroes or one hero. Empty without build data."""
    if not BUILD:
        return []
    part = BUILD["order"][order]
    return sort_rows(part["by_hero"].get(hero_id, []) if hero_id else part["overall"])


def five_min_scale(rows: list[dict]) -> float:
    """Bar scale from rows with enough buys, so one thin row's huge range can't flatten the rest."""
    solid = [max(abs(r["lo"]), abs(r["hi"])) for r in rows if verdict(r) != "thin"]
    return max(3, *solid) if solid else 3


def curve_verdict(p: list) -> str:
    return "helps" if p[2] > 0 else "hurts" if p[3] < 0 else "unsure"


def svg_curve(points: list[list], label: str) -> str:
    """dW against the minute bought: the likely range as a band, the mean as a line, one dot per bin.
    Points are [minute, dW, low, high, buys] (src/export_build.py)."""
    W, H, L, R, T, BOT = 420, 230, 40, 12, 12, 34
    xs = [p[0] for p in points]
    x0, x1 = 5 * (min(xs) // 5), 5 * -(-max(xs) // 5)
    lo, hi = min(0, *[p[2] for p in points]), max(0, *[p[3] for p in points])
    step = next((s for s in (0.5, 1, 2, 5, 10) if (hi - lo) / s <= 5), 20)
    y0, y1 = step * (lo // step), step * -(-hi // step)

    def sx(v: float) -> float:
        return L + (v - x0) / (x1 - x0) * (W - L - R)

    def sy(v: float) -> float:
        return T + (y1 - v) / (y1 - y0) * (H - T - BOT)

    ticks = [y0 + i * step for i in range(int(round((y1 - y0) / step)) + 1)]
    grid = "".join(f'<line class="{"zero" if t == 0 else "grid"}" x1="{L}" x2="{W - R}" y1="{sy(t):.1f}" y2="{sy(t):.1f}"/>'
                   f'<text x="{L - 6}" y="{sy(t) + 4:.1f}" text-anchor="end">{signed(t, 0 if step >= 1 else 1)}%</text>'
                   for t in ticks)
    xticks = "".join(f'<text x="{sx(m):.1f}" y="{H - BOT + 18}" text-anchor="middle">{m}</text>'
                     for m in range(int(x0), int(x1) + 1, 10 if x1 - x0 > 30 else 5))
    band = " ".join([f"{sx(p[0]):.1f},{sy(p[3]):.1f}" for p in points]
                    + [f"{sx(p[0]):.1f},{sy(p[2]):.1f}" for p in reversed(points)])
    line = " ".join(f"{sx(p[0]):.1f},{sy(p[1]):.1f}" for p in points)
    dots = "".join(f'<circle class="{curve_verdict(p)}" cx="{sx(p[0]):.1f}" cy="{sy(p[1]):.1f}" r="4"/>' for p in points)
    return (f'<svg class="curve" viewBox="0 0 {W} {H}" role="img" aria-label="{e(label)}">{grid}{xticks}'
            f'<text class="axis" x="{W - R}" y="{H - 2}" text-anchor="end">minute bought</text>'
            f'<polygon class="band" points="{band}"/><polyline class="mean" points="{line}"/>{dots}</svg>')


def timing_curve(key: str, hero: dict | None = None) -> str:
    """Timing curve for one hero's item (falls back to all heroes), with the numbers as a list for screen readers."""
    if not BUILD:
        return ""
    points = BUILD["curves"]["hero_item"].get(f"{hero['id']}:{key}") if hero else None
    scope = f"On {e(hero['name'])}" if points else "All heroes"
    points = points or BUILD["curves"]["item"].get(key)
    if not points:
        return ""
    name = S["items"][key]["name"]
    top = max(points, key=lambda p: p[1])
    points_text = "".join(f"<li>{p[0]:.0f} min: {hb.dwp(p[1])} ({span(p[2], p[3])}), {p[4]:,} buys</li>" for p in points)
    return f"""<figure class="chart"><figcaption><h3 class="sub">{e(name)}: win chance added by the minute it's bought</h3>
<p class="faint num">{scope}, as any core item, {sum(p[4] for p in points):,} buys. Highest when bought around
<b>{top[0]:.0f} min</b> ({hb.dwp(top[1])}). The line is the average ΔW in the 5 minutes after the buy, the band the likely range.</p></figcaption>
{svg_curve(points, f"{name}: win chance added by the minute it's bought")}
<ul class="sr">{points_text}</ul></figure>"""


def timing_states(hero_id: str, s: dict) -> str:
    """Behind / even / ahead cells (until sold or game end) to sit under a timing curve."""
    t = S["timing"].get(f"{hero_id}:{s['key']}", {})
    if not t:
        return ""
    cells = []
    for key, label in STATES:
        c = t.get(key)
        if not c:
            cells.append(f'<div><b>–</b><span>{label}, too few</span></div>')
            continue
        v = verdict({**s, **c})
        cells.append(f'<div class="{v}"><b class="num">{hb.dwp(c["dw"])}</b><span class="num">{label}, {c["n"]:,} buys</span></div>')
    return f"""<p class="faint states-note">{e(S["items"][s["key"]]["name"])} as a first core item, until sold or the game ends:</p>
<div class="timing three">{''.join(cells)}</div>"""


def hero_later(h: dict) -> str:
    """The 2nd and 3rd core item tables on a hero page."""
    parts = []
    for o in ("2", "3"):
        rows = order_rows(o, h["id"])
        if rows:
            parts.append(f"""<div class="head{' gap' if parts else ''}" id="order-{o}"><h2>{e(h['name'])}'s {ORDINAL[o]} core item</h2>
<p>What comes {ORDINAL[o]}, after the earlier core items are already bought. Same 5-minute window.</p></div>
{table_tools(f'hero-table-{o}', 'items')}
{item_rows(rows, five_min_scale(rows), table_id=f'hero-table-{o}', dw_label=DW5)}""")
    return f'<section><div class="wrap">{"".join(parts)}</div></section>' if parts else ""


BUILD_SLOT_ROWS = 3  # most-bought items shown per core slot in "Common core builds"


def common_slot_rows(hero_id: str, order: str) -> list[dict]:
    """The most-bought items in one core slot for one hero, with a Wilson win-rate range.
    Rows under the min-games rule are left out. Aggregate rows only (BUILD['order'])."""
    rows = ((BUILD or {}).get("order", {}).get(order, {}).get("by_hero", {}).get(hero_id, []))
    keep = [r for r in rows if r["n"] >= MIN and r["key"] in S["items"]]
    out = []
    for r in sorted(keep, key=lambda r: (-r["n"], r["key"]))[:BUILD_SLOT_ROWS]:
        wlo, whi = wilson_pct(round(r["n"] * r["wr"] / 100), r["n"])
        out.append({**r, "wlo": wlo, "whi": whi})
    return out


def common_builds(h: dict) -> str:
    """"Common core builds": per core slot 1-3, the most-bought items. The aggregates keep each slot
    separately, not the order a player bought them in, so these are slots, not full build paths."""
    if not BUILD:
        return ""
    name = e(h["name"])
    cols = ""
    for o in ("1", "2", "3"):
        rows = common_slot_rows(h["id"], o)
        if rows:
            body = "".join(
                f'<tr><th scope="row" class="col-item"><a class="name" href="{item_url(r["key"])}">{e(S["items"][r["key"]]["name"])}</a>'
                f'{vtag(verdict(r))}</th><td class="r">{r["n"]:,}</td>'
                f'<td class="r col-wr">{r["wr"]:.1f}%<br><span class="range">{r["wlo"]:.0f}% to {r["whi"]:.0f}%</span></td></tr>'
                for r in rows)
            cols += (f'<div class="table-wrap"><table><caption>{ORDINAL[o]} core item</caption><thead><tr>'
                     f'<th scope="col">Item</th><th scope="col" class="r">Games</th>'
                     f'<th scope="col" class="r col-wr">Win rate (95% range)</th></tr></thead><tbody>{body}</tbody></table></div>')
        else:
            cols += f'<p class="faint">{ORDINAL[o]} core item: Not sure yet. Fewer than {MIN} games for any item.</p>'
    return (f'<section><div class="wrap"><div class="head" id="builds"><h2>Common core builds</h2>'
            f'<p>The most-bought items in each of {name}&#39;s first three core slots ({core_rule_text()}). '
            f'Only items with {MIN}+ games. We keep each slot on its own, not the order bought, so read down a slot, not across.</p></div>'
            f'{cols}</div></section>')


def core_rule_text() -> str:
    """'2,000+ gold' from the build data's core item rule (src/core_items.py)."""
    rule = (BUILD or {}).get("rule")
    return f"{rule['min_cost']:,}+ gold" if rule else ""


def under_core_cost(key: str) -> bool:
    """True if the item costs less than the core rule's threshold (and isn't on its include list)."""
    rule = (BUILD or {}).get("rule")
    cost = S["items"].get(key, {}).get("cost")
    return bool(rule and key not in rule.get("include", []) and isinstance(cost, (int, float)) and cost < rule["min_cost"])


def first_item_rows(hero_id: str) -> list[dict]:
    """The old 1st item view (extraction rule, 1,900+ plus Drum, Mek...) for one hero, 5-minute window."""
    part = (BUILD or {}).get("first_item")
    return sort_rows(part["by_hero"].get(hero_id, [])) if part else []


def first_views(h: dict, rows: list[dict], scale: float, five: bool) -> str:
    """The hero's 1st item table, with a toggle to the old 'first item bought' view when the build has it.
    Without JS both views show, one under the other."""
    table_now = table_tools('hero-table', 'items') + item_rows(rows, scale, table_id='hero-table', dw_label=DW5 if five else 'ΔW')
    old = first_item_rows(h["id"]) if five else []
    if not old:
        return table_now
    rule = core_rule_text()
    old_scale = five_min_scale(old)
    return f"""<div class="view-toggle" role="group" aria-label="Which items count as the 1st item" data-view-toggle hidden>
<button type="button" data-show="core" aria-pressed="true">Core items <span class="faint">{rule}</span></button>
<button type="button" data-show="first" aria-pressed="false">First item bought <span class="faint">old rule</span></button>
</div>
<div class="view" data-view="core"><p class="faint view-note">Core items: anything worth {rule}, ranked by when it was bought.
Cheap pickups like Mask of Madness or Drum don't take the 1st slot.</p>
{table_now}</div>
<div class="view" data-view="first"><p class="faint view-note">First item bought, old rule: the first item worth 1,900+ gold,
or Drum, Vanguard, Veil, Distiller or Mekansm. Across all heroes, the core rule moves {BUILD['rule']['moved']:.0%} of these 1st items down.</p>
{table_tools('hero-table-first', 'items')}
{item_rows(old, old_scale, table_id='hero-table-first', dw_label=DW5)}</div>"""


GRADES = {"A": "Clearly helps, a lot", "B": "Clearly helps", "C": "Not sure yet", "D": "Clearly hurts", "F": "Clearly hurts, a lot", "?": "Too few games"}
CORE_CONFIG = ROOT / "config" / "core_items.json"
GRADE_DEFAULTS = {"a_min_dw": 1.5, "f_max_dw": -1.5, "min_buys": None}


def grade_cutoffs(path: Path = CORE_CONFIG) -> dict:
    """The report card cut-offs from config/core_items.json's "grades" (docs/report-card-grades.md).
    min_buys None means the site's usual floor (MIN)."""
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8")).get("grades", {})
    except (OSError, ValueError):
        cfg = {}
    out = {k: cfg.get(k, v) for k, v in GRADE_DEFAULTS.items()}
    if out["min_buys"] is None:
        out["min_buys"] = MIN
    if not out["a_min_dw"] > 0 > out["f_max_dw"]:
        raise SystemExit(f"{path}: grades need a_min_dw above 0 and f_max_dw below 0, got {out}")
    return out


GRADE_CUT = grade_cutoffs()


def grade(s: dict, cut: dict | None = None) -> str:
    """A to F from the 5-minute ΔW and its range: A/B clearly helps, C unsure, D/F clearly hurts, ? too few games.
    A and F also need the ΔW itself past the cut-offs in config/core_items.json."""
    cut = cut or GRADE_CUT
    if s["n"] < cut["min_buys"] or s["lo"] is None or s["hi"] is None:
        return "?"
    if s["lo"] > 0:
        return "A" if s["dw"] >= cut["a_min_dw"] else "B"
    if s["hi"] < 0:
        return "F" if s["dw"] <= cut["f_max_dw"] else "D"
    return "C"


def any_row(key: str) -> dict | None:
    """The item as any core item (1st, 2nd, 3rd...), all heroes, 5 minutes."""
    return next((r for r in (BUILD or {}).get("any", []) if r["key"] == key), None)


HERO_LIST = 5  # heroes per side in the "by hero" top and bottom lists


def pool_rows(rs: list[dict]) -> dict | None:
    """Pool aggregate rows (same item, any slot or hero): n adds up, dW and win rate are buy-weighted,
    the range pools each row's standard error. None when under the min-games rule or a row has no range."""
    n = sum(r["n"] for r in rs)
    if not rs or n < MIN or any(r["lo"] is None or r["hi"] is None for r in rs):
        return None
    dw = sum(r["dw"] * r["n"] for r in rs) / n
    se = math.sqrt(sum((r["n"] * (r["hi"] - r["lo"]) / (2 * 1.96)) ** 2 for r in rs)) / n
    wr = sum(r["wr"] * r["n"] for r in rs) / n
    wlo, whi = wilson_pct(round(n * wr / 100), n)
    return {"n": n, "dw": dw, "lo": dw - 1.96 * se, "hi": dw + 1.96 * se, "wr": wr, "wlo": wlo, "whi": whi}


def pool_item_heroes(key: str) -> list[dict]:
    """One item per hero as any core item: the 1st, 2nd and 3rd core item rows pooled.
    n adds up, ΔW and win rate are buy-weighted, the range pools each row's standard error
    (slots treated as independent, a small approximation). The win rate gets a Wilson range.
    Built from the aggregate tables only. Heroes under the site's min-games rule are left out."""
    parts: dict[str, list[dict]] = {}
    for o in ORDINAL:
        for hid, rows in (BUILD or {}).get("order", {}).get(o, {}).get("by_hero", {}).items():
            parts.setdefault(hid, []).extend(r for r in rows if r["key"] == key)
    out = []
    for hid, rs in parts.items():
        pooled = pool_rows(rs)
        if pooled:
            out.append({"hero": hid, **pooled})
    return sorted(out, key=lambda r: (-r["dw"], r["hero"]))


def split_top_bottom(rows: list[dict], k: int = HERO_LIST) -> tuple[list[dict], list[dict]]:
    """Best k and worst k (worst first), never the same hero twice."""
    top = rows[:k]
    return top, list(reversed(rows[len(top):]))[:k]


def unsure_tag(r: dict) -> str:
    return '<br><span class="faint">Not sure yet</span>' if r["lo"] <= 0 <= r["hi"] else ""


def item_heroes_section(key: str) -> str:
    """Top and bottom heroes for an item, any core slot, with buys and ranges. Plain tables, no JS needed."""
    heroes = {h["id"]: h for h in S["heroes"]}
    found = [r for r in pool_item_heroes(key) if str(r["hero"]) in heroes]
    top, bottom = split_top_bottom(found)
    if not top:
        return (f'<section><div class="wrap"><div class="head" id="top-heroes"><h2>Heroes it suits most and least</h2>'
                f'<p class="faint">Not sure yet: no hero has {MIN}+ buys of this item.</p></div></div></section>')

    def block(title: str, rows: list[dict]) -> str:
        if not rows:
            return ""
        body = "".join(
            f'<tr><th scope="row" class="col-item"><a class="name" href="/heroes/{heroes[str(r["hero"])]["slug"]}/">'
            f'{e(heroes[str(r["hero"])]["name"])}</a></th>'
            f'<td class="r"><span class="dw">{hb.dwp(r["dw"])}</span><br><span class="range">{hb.dw_range(r["lo"], r["hi"])}</span>'
            f'{unsure_tag(r)}</td>'
            f'<td class="r col-wr">{r["wr"]:.1f}%<br><span class="range">{r["wlo"]:.0f}% to {r["whi"]:.0f}%</span></td>'
            f'<td class="r">{r["n"]:,}</td></tr>' for r in rows)
        return (f'<div class="table-wrap"><table><caption>{title}</caption><thead><tr><th scope="col">Hero</th>'
                f'<th scope="col" class="r">{DW5}</th><th scope="col" class="r col-wr">Win rate (95% range)</th>'
                f'<th scope="col" class="r">Buys</th></tr></thead><tbody>{body}</tbody></table></div>')
    return (f'<section><div class="wrap"><div class="head" id="top-heroes"><h2>Heroes it suits most and least</h2>'
            f'<p>As any core item ({core_rule_text()}), 5 minutes after the buy. Only heroes with {MIN}+ buys. '
            f'Ranges are 95%. {len(found)} {"hero qualifies" if len(found) == 1 else "heroes qualify"}. Not sure yet means the range crosses zero.</p></div>{block("Biggest win chance added", top)}{block("Smallest win chance added", bottom)}'
            f'</div></section>')


def card_facts_new(key: str) -> dict | None:
    """The report card from the item's 7.42a file, the same numbers as the rest of its page. None without one."""
    f = HB.item_file(key) if HB else None
    if not f or f.get("dw5") is None:
        return None
    s = {"n": f.get("buys") or 0, "dw": f["dw5"], "lo": f.get("lo"), "hi": f.get("hi")}
    heroes = {str(h["id"]): h for h in S["heroes"]}

    def spread(r: dict) -> str:
        return f"{hb.dwp(r['dw5'])} from {r['n']:,} buys"

    def solid(rows: list[dict] | None) -> list[dict]:
        return [r for r in rows or [] if (r.get("n") or 0) >= MIN and r.get("lo") is not None and r.get("hi") is not None]
    rng = f", range {span(s['lo'], s['hi'])}" if s["lo"] is not None and s["hi"] is not None else ""
    cells = [("Any core slot", hb.dwp(s["dw"]), f"{s['n']:,} buys{rng}")]
    slots = [r for r in solid(f.get("by_order")) if r.get("order") in (1, 2, 3)]
    if slots:
        r = max(slots, key=lambda x: x["dw5"])
        cells.append(("Best as", f"{ORDINAL[str(r['order'])]} item", spread(r)))
    bins = solid(f.get("timing"))
    if bins:
        r = max(bins, key=lambda x: x["lo"])  # best low end of the range, so a noisy bin can't win
        cells.append(("Strongest bin", f"{r['from']:.0f}–{r['to']:.0f} min", spread(r)))  # evidence, not a set minute

    def picks(rows: list[dict]) -> list[tuple[dict, float]]:
        return [(heroes[str(r["hero"])], r["dw5"]) for r in rows if str(r.get("hero")) in heroes][:3]
    hurt = [r for r in solid((f.get("heroes") or {}).get("worst")) if r["hi"] < 0]
    g = grade(s)
    return {"key": key, "name": S["items"][key]["name"], "grade": g, "label": GRADES[g], "row": s, "cells": cells,
            "best": picks(hb_mod("itempage").clear_heroes(HB, f, key, k=None)),
            "worst": picks(sorted(hurt, key=lambda r: r["dw5"]))}


def card_facts(key: str) -> dict | None:
    """Everything on an item's report card, for the page box and the share image. None without build data."""
    new = card_facts_new(key)
    if new:
        return new
    s = any_row(key)
    if not s:
        return None
    heroes = {h["id"]: h for h in S["heroes"]}
    cells = [("Any core slot", hb.dwp(s["dw"]), f"{s['n']:,} buys, range {span(s['lo'], s['hi'])}")]
    slots = [(o, r) for o in ORDINAL if (r := next((x for x in order_rows(o) if x["key"] == key), None)) and verdict(r) != "thin"]
    if slots:
        o, r = max(slots, key=lambda p: p[1]["dw"])
        cells.append(("Best as", f"{ORDINAL[o]} item", f"{hb.dwp(r['dw'])} from {r['n']:,} buys"))
    points = BUILD["curves"]["item"].get(key)
    if points:
        top = max(points, key=lambda p: p[2])  # best low end of the range, so a thin bin can't win on noise
        cells.append(("Strongest bin", f"~{top[0]:.0f} min", f"{hb.dwp(top[1])} from {top[4]:,} buys"))
    card = BUILD.get("cards", {}).get(key, {})

    def picks(entries: list) -> list[tuple[dict, float]]:
        return [(heroes[str(hid)], dw) for hid, dw, *_ in entries if str(hid) in heroes]
    g = grade(s)
    return {"key": key, "name": S["items"][key]["name"], "grade": g, "label": GRADES[g], "row": s, "cells": cells,
            "best": picks(card.get("best", [])), "worst": picks(card.get("worst", []))}


def report_card(key: str, image: str = "") -> str:
    """One box per item page: grade, any-order ΔW, best slot, best minute, heroes it helps and hurts most.
    image: the share image's URL, if one was made."""
    f = card_facts(key)
    if not f:
        return ""
    g = f["grade"]

    def names(found: list) -> str:
        return ", ".join(f'<a href="/heroes/{h["slug"]}/">{e(h["name"])}</a> <span class="num">{hb.dwp(dw)}</span>' for h, dw in found)
    best, worst = names(f["best"]), names(f["worst"])
    cell_html = "".join(f'<div><span class="k">{k}</span><b class="num">{v}</b><span class="faint num">{sub}</span></div>' for k, v, sub in f["cells"])
    share = (f'<p class="card-share"><a href="{image}" download="{f["key"].replace("_", "-")}-report-card.png">Save the card as an image</a>'
             f' <span class="faint">or share this page: the link shows the card.</span></p>') if image else ""
    return f"""<section><div class="wrap"><div class="card" id="report-card" aria-label="Report card">
<div class="grade g-{'q' if g == '?' else g.lower()}"><b>{g}</b><span>{f['label']}</span></div>
<div class="card-body"><h2>Report card</h2>
<p class="faint">As any core item ({core_rule_text()}), all heroes, win chance added in the 5 minutes after the buy.
<a href="/how-it-works/#grades">How grades work</a></p>
<div class="card-cells">{cell_html}</div>
<p class="card-heroes"><span class="k">Helps most</span> {best or '<span class="faint">no hero clearly yet</span>'}</p>
<p class="card-heroes"><span class="k">Hurts most</span> {worst or '<span class="faint">no hero clearly</span>'}</p>
{share}</div></div></div></section>"""


def fold(label: str, inner: str) -> str:
    """A closed section of the item page. A link to an id inside opens it (the browser, or site.js)."""
    return f'<details class="ifold"><summary class="wrap">{label}</summary>{inner}</details>'


def jump_links(links: list[tuple[str, str]]) -> str:
    return '<nav class="jump" aria-label="On this page">' + "".join(f'<a href="#{a}">{t}</a>' for a, t in links) + "</nav>"


def matchup_rows(hero_id: str) -> list[dict]:
    """Enemy heroes this hero has met at least MIN times, with the win rate against each.
    Verdict from the 95% range: clearly good only if the whole range sits above the hero's
    overall win rate, clearly bad only if it sits below."""
    entry = MATCHUPS.get("hero", {}).get(str(hero_id))
    if not entry:
        return []
    base = (entry.get("all") or [0, None])[1]
    if base is None:
        return []
    names = {h["id"]: h for h in S["heroes"]}
    rows = []
    for eid, (n, wr, lo, hi) in (entry.get("vs") or {}).items():
        if n < MIN or eid not in names:
            continue
        v = "helps" if lo > base else "hurts" if hi < base else "unsure"
        rows.append({"enemy": names[eid], "n": n, "wr": wr, "lo": lo, "hi": hi, "edge": round(wr - base, 1), "v": v, "base": base})
    return rows


PEEK_ROWS = 3  # Build tab: best and worst this many


def matchup_peek(rows: list[dict], n: int = PEEK_ROWS) -> tuple[list[dict], list[dict]]:
    """Best and worst n enemies for the Build tab, from matchup_rows (thin ones are already gone). Best only has
    edges above zero, worst only below, so a hero with one good matchup never lists it twice."""
    good = sorted((r for r in rows if r.get("edge", 0) > 0), key=lambda r: -r["edge"])[:n]
    bad = sorted((r for r in rows if r.get("edge", 0) < 0), key=lambda r: r["edge"])[:n]
    return good, bad


def matchup_peek_html(h: dict, href: str, worst_first: bool = False) -> str:
    """Compact best 3 and worst 3 matchups with signed ranges, linking to the Matchups tab. "" when no rows."""
    if not MATCHUPS:
        return ""
    good, bad = matchup_peek(matchup_rows(h["id"]))
    if not (good or bad):
        return ""

    def col(title: str, rows: list[dict], cls: str) -> str:
        if not rows:
            return ""
        lis = "".join(
            f'<li class="{r["v"]}"><img src="{e(r["enemy"]["img"])}" alt="" width="44" height="25" loading="lazy">'
            f'<span class="mn"><a class="name" href="/heroes/{r["enemy"]["slug"]}/">{e(r["enemy"]["name"])}</a>'
            f'<span class="faint num">{r["n"]:,} games · {MATCHUP_LABEL[r["v"]].lower()}</span></span>'
            f'<span class="me num"><b class="{r["v"]}">{hb.dwp(r["edge"])}</b>'
            f'<span class="range">{hb.dw_range(r["lo"] - r["base"], r["hi"] - r["base"])}</span></span></li>' for r in rows)
        return f'<div class="mcol {cls}"><h3>{title}</h3><ol>{lis}</ol></div>'

    cols = [col("Best against", good, "good"), col("Worst against", bad, "bad")]
    return (f'<div class="mpeek">{"".join(cols[::-1] if worst_first else cols)}</div>'
            f'<p class="more"><a href="{e(href)}">See every matchup</a></p>')


def matchup_table(rows: list[dict], scale: float) -> str:
    body = []
    for r in rows:
        s = {"dw": r["edge"], "lo": r["lo"] - r["base"], "hi": r["hi"] - r["base"]}
        h = r["enemy"]
        body.append(f"""<tr class="{r['v']}"><td class="col-item"><div class="item"><img src="{e(h['img'])}" alt="" width="44" height="25" loading="lazy"><span><a class="name" href="/heroes/{h['slug']}/">{e(h['name'])}</a><span class="v {r['v']}">{MATCHUP_LABEL[r['v']]}</span></span></div></td>
<td class="col-bar">{bar(s, scale, r['v'])}</td>
<td class="r col-dw"><span class="dw">{hb.dwp(r['edge'])}</span><br><span class="range">{hb.dw_range(s['lo'], s['hi'])}</span></td>
<td class="r col-wr">{r['wr']:.1f}%</td><td class="r col-n">{r['n']:,}</td></tr>""")
    # "games" so the phone cards say "326 games", not "buys"; "mu" gives best and worst the same column widths
    return ("""<div class="table-wrap games"><table class="mu"><thead><tr><th scope="col">Enemy hero</th><th scope="col" class="col-bar">Against their usual win rate (line = likely range)</th>
<th scope="col" class="r">Edge (likely range)</th><th scope="col" class="r col-wr">Win rate</th><th scope="col" class="r">Games</th></tr></thead><tbody>"""
            + "".join(body) + "</tbody></table></div>")


def matchup_card_rows(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Worst and best 3 for the share card: only clear rows among those the page's tables show.
    Both empty unless each side has one, so the page keeps the site card."""
    good, bad = matchup_peek(rows, MATCHUP_ROWS)
    good = [r for r in good if r["v"] == "helps"][:PEEK_ROWS]
    bad = [r for r in bad if r["v"] == "hurts"][:PEEK_ROWS]
    return (bad, good) if good and bad else ([], [])


def matchups_share_image(h: dict) -> tuple[str, str]:
    """Draw the matchups card next to its page; returns (URL, alt text), or ("", "") without clear rows or Pillow."""
    worst, best = matchup_card_rows(matchup_rows(h["id"]))
    if not worst or not SHARE_IMAGES or not share_card.available(FONTS):
        return "", ""
    url = f"/heroes/{h['slug']}/matchups/share-card.png"
    facts = {"name": h["name"], "worst": [(r["enemy"]["name"], r["edge"]) for r in worst],
             "best": [(r["enemy"]["name"], r["edge"]) for r in best]}
    scope = f"Patch {HB.meta['patch']} · {HB.meta['rank_floor']}"
    share_card.cached("matchups", facts, scope, NAME, FONTS, OUT / url.lstrip("/"), CARD_CACHE)

    def words(picks: list) -> str:
        return ", ".join(f"{n} {hb.dwp(v)}" for n, v in picks)
    return url, f"{h['name']} matchups. Worst against {words(facts['worst'])}. Best against {words(facts['best'])}."


def matchups_body(h: dict) -> str:
    """Best and worst enemy heroes for this hero (no section wrapper). Empty if the matchup file isn't built."""
    if not MATCHUPS:
        return ""
    rows = matchup_rows(h["id"])
    name = e(h["name"])
    if not rows:
        return f"<p>Not enough games against any single enemy hero yet. A matchup needs {MIN} or more games before we show it.</p>"
    base = rows[0]["base"]
    good = sorted((r for r in rows if r["edge"] > 0), key=lambda r: -r["edge"])[:MATCHUP_ROWS]
    bad = sorted((r for r in rows if r["edge"] < 0), key=lambda r: r["edge"])[:MATCHUP_ROWS]
    scale = max([10.0] + [max(abs(r["lo"] - base), abs(r["hi"] - base)) for r in good + bad])
    parts = (f"<h3>Best against</h3>{matchup_table(good, scale)}" if good else "")
    parts += (f"<h3>Worst against</h3>{matchup_table(bad, scale)}" if bad else "")
    return f"""{parts}<p class="faint">{name} wins <strong>{base:.1f}%</strong> of games overall. This is how that changes when one enemy hero is on the other team.
Only enemies met {MIN}+ times are listed ({len(rows)} of them), and a matchup is only called good or bad when the whole likely range of the edge is above or below zero.
It&#8217;s win rate, not ΔW: player skill and the rest of the draft are mixed in, so treat it as a hint, not a rule.</p>
{compare_links(h)}"""


def matchups_answer(h: dict) -> str:
    """Top of the matchups page: worst and best 3 with games, then the counter build with this enemy loaded."""
    rows = matchup_rows(h["id"])
    usual = (f'<p class="faint">Edge is against {e(h["name"])}&#8217;s usual {rows[0]["base"]:.1f}% win rate. '
             f'Win rate, not ΔW: a hint, not a rule.</p>') if rows else ""
    return (f'<div class="mu-answer">{matchup_peek_html(h, "#matchups", worst_first=True)}{usual}'
            f'<a class="btn primary" href="/draft/?vs={h["slug"]}">Counter build against {e(h["name"])}</a></div>')


def compare_links(h: dict) -> str:
    """Links to this hero's built /compare/ pages. Empty when it has none."""
    links = "".join(f'<a href="{path}">{e(other)}</a>' for other, path in COMPARE_LINKS.get(h["id"], ()))
    return f'<p>Compare {e(h["name"])} with:</p><p class="jump">{links}</p>' if links else ""


VERSUS_LINKS = 3


def hero_versus(h: dict) -> str:
    """A hero page's links about single enemies, hardest first: its built /compare/ pages, topped up with the
    matchups pages of the enemies it does worst against. Empty when there are none."""
    hard = sorted(matchup_rows(h["id"]), key=lambda r: r["edge"])
    rank = {r["enemy"]["name"]: i for i, r in enumerate(hard)}
    pairs = sorted(COMPARE_LINKS.get(h["id"], ()), key=lambda c: rank.get(c[0], len(rank)))
    links = [(path, f"{h['name']} vs {other}") for other, path in pairs[:VERSUS_LINKS]]
    for r in hard:
        href = hero_matchups_href(r["enemy"])
        if len(links) < VERSUS_LINKS and r["edge"] < 0 and href.endswith("/matchups/"):
            links.append((href, f"{r['enemy']['name']} matchups"))
    if not links:
        return ""
    body = "".join(f'<a href="{path}">{e(text)}</a>' for path, text in links)
    return f'<section class="hbblock quiet" id="versus"><h2>{e(h["name"])} matchup pages</h2><p class="jump">{body}</p></section>'


# "What to buy against" (matchups page): which of draft.json's item-vs-enemy numbers are clear enough to show.
BUY_AGAINST_MIN_BUYS = 300   # smaller pairs are mostly noise
BUY_AGAINST_MIN_TENTHS = 5   # half a point: smaller is not worth reading
BUY_AGAINST_Z = 3.5          # about 4 of the ~8,800 pairs with enough buys would pass by luck alone
BUY_AGAINST_SD = 190         # spread of one buy's 5-minute dW in tenths of a point (published ranges imply 15 to 19 points)


@functools.cache
def buy_against_offsets() -> dict[str, float]:
    """Each item's average leftover over all enemies (not exactly zero), so a pair is tested against the item's own usual."""
    k = DRAFT_VS["method"]["k_enemy"]
    return {key: sum(adj * (n + k) for adj, n in v.values()) / sum(n for _, n in v.values()) for key, v in DRAFT_VS["vs"].items()}


def clear_pair(key: str, adj: int, n: int) -> bool:
    """One item-vs-enemy number worth showing. adj is shrunk toward zero; the test undoes that and asks for
    BUY_AGAINST_Z standard errors from the item's usual."""
    if n < BUY_AGAINST_MIN_BUYS or abs(adj) < BUY_AGAINST_MIN_TENTHS:
        return False
    z = (adj * (n + DRAFT_VS["method"]["k_enemy"]) / n - buy_against_offsets()[key]) * math.sqrt(n) / BUY_AGAINST_SD
    return abs(z) >= BUY_AGAINST_Z and z * adj > 0


def buy_against(hero_id: int) -> tuple[list[tuple[str, int, int]], list[tuple[str, int, int]]]:
    """(better, worse) items against this enemy hero as (key, adj in tenths, buys), strongest first."""
    found = []
    for key, v in DRAFT_VS["vs"].items():
        adj, n = v.get(str(hero_id), (0, 0))
        if key in DRAFT_VS["items"] and clear_pair(key, adj, n):
            found.append((key, adj, n))
    found.sort(key=lambda r: -abs(r[1]))
    return [r for r in found if r[1] > 0][:6], [r for r in found if r[1] < 0][:4]


def buy_against_body(h: dict) -> str:
    """The matchups page's item section (no section wrapper). Empty when draft.json has no `vs`."""
    if not DRAFT_VS.get("vs"):
        return ""
    name, pages = e(h["name"]), home_pages()
    better, worse = buy_against(h["id"])

    def col(title: str, rows: list, cls: str) -> str:
        if not rows:
            return ""
        lis = ""
        for key, adj, n in rows:
            item, img = DRAFT_VS["items"][key][:2]
            item = e(hb.level_name(key, item))
            label = f'<a class="name" href="{item_url(key)}">{item}</a>' if key in pages else f"<b>{item}</b>"
            lis += (f'<li class="{cls}"><img src="{e(img)}" alt="" width="44" height="32" loading="lazy">'
                    f'<span class="mn">{label}<span class="faint num">{n:,} buys</span></span>'
                    f'<span class="me num"><b class="{cls}">{hb.dwp(adj / 10)}</b></span></li>')
        return f'<div class="mcol"><h3>{title}</h3><ol>{lis}</ol></div>'

    found = (f'<div class="mpeek">{col("Did better than usual", better, "helps")}{col("Did worse than usual", worse, "hurts")}</div>'
             if better or worse else f"<p>No item has done clearly better or worse than usual against {name} yet.</p>")
    return f'{found}<p><a class="btn line" href="/draft/?vs={h["slug"]}">Counter build against {name}</a></p>'


def item_against(key: str) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int]]]:
    """(better, worse) enemy heroes for one item as (hero id, adj in tenths, buys), strongest first."""
    found = [(int(hid), adj, n) for hid, (adj, n) in DRAFT_VS.get("vs", {}).get(key, {}).items() if clear_pair(key, adj, n)]
    found.sort(key=lambda r: -abs(r[1]))
    return [r for r in found if r[1] > 0][:6], [r for r in found if r[1] < 0][:6]


def item_against_section(key: str, name: str) -> str:
    """The item page's enemy-hero block. Empty when no pair is clear: no weak filler."""
    heroes = {int(h["id"]): h for h in S["heroes"]}
    better, worse = ([r for r in rows if r[0] in heroes] for rows in item_against(key))
    if not (better or worse):
        return ""

    def col(title: str, rows: list, cls: str) -> str:
        if not rows:
            return ""
        lis = "".join(
            f'<li class="{cls}"><img src="{e(heroes[hid]["img"])}" alt="" width="48" height="27" loading="lazy">'
            f'<span class="mn"><a class="name" href="{hero_matchups_href(heroes[hid])}">{e(heroes[hid]["name"])}</a>'
            f'<span class="faint num">{n:,} buys</span></span>'
            f'<span class="me num"><b class="{cls}">{hb.dwp(adj / 10)}</b></span></li>' for hid, adj, n in rows)
        return f'<div class="mcol"><h3>{title}</h3><ol>{lis}</ol></div>'

    return (f'<section><div class="wrap"><div class="head" id="against"><h2>Who it does better and worse against</h2>'
            f"<p>Enemy heroes {name} did better or worse than usual against, in points of win chance added. "
            "All buyers together: linked in past games, not proof of cause.</p></div>"
            f'<div class="mpeek iagainst">{col("Did better than usual", better, "helps")}{col("Did worse than usual", worse, "hurts")}</div>'
            "</div></section>")


def fit_title(head: str, *tails: str) -> str:
    """A <title> of at most 60 characters: head, then each tail (most important first) that still fits."""
    for tail in tails:
        if len(head + tail) <= 60:
            head += tail
    return head


def item_title(name: str, patch: str, when: bool, against: bool) -> str:
    """The item page's <title>: what the page answers, as far as it fits."""
    asks = ", ".join(x for x in ("when to buy" * when, "against whom" * against) if x)
    if len(f"{name} Dota 2: {asks}") > 60:
        asks = asks.replace("when to buy", "when")
    return fit_title(f"{name} Dota 2", f": {asks}" if asks else " item stats", ", by hero", f", {patch}", f" | {NAME}")


def matchups_section(h: dict) -> str:
    """Matchups as a full-width page section (old one-page hero page)."""
    body = matchups_body(h)
    if not body:
        return ""
    return (f'<section><div class="wrap"><div class="head" id="matchups"><h2>{e(h["name"])}&#8217;s best and worst matchups</h2>'
            f"</div>{body}</div></section>")


def hero_matchups_href(h: dict) -> str:
    """Split hero pages have /heroes/<slug>/matchups/; the old one-page hero page has #matchups."""
    if HB and HB.hero(h["id"]) and hb_mod("card"):
        return f"/heroes/{h['slug']}/matchups/"
    return f"/heroes/{h['slug']}/#matchups"


def hero_role_links(roles: list[str]) -> str:
    if not roles:
        return ""
    known = set(HERO_ROLES["roles"])
    links = ", ".join(f'<a href="/heroes/role/{role_slug(r)}/">{e(r)}</a>' if r in known else e(r) for r in roles)
    return f'<p class="roles">Roles: {links}.</p>'


HB_PARTS = ("card", "tables", "timing")
GUIDE_CSS = '<link rel="stylesheet" href="/assets/guide.css">'  # the Dota 2 guide download (hero pages, draft)
HB_ASSETS = ["hb-base.css"] + [f"hb-{p}.{x}" for p in HB_PARTS for x in ("css", "js")] + ["hb-item.css", "hb-index.css"]


def hb_modules() -> dict:
    """The new hero page parts that exist (builders add them one by one)."""
    import importlib
    mods = {}
    for part in HB_PARTS + ("sixslot",):
        try:
            mods[part] = importlib.import_module(f"herobuild.{part}")
        except ModuleNotFoundError:
            pass
    return mods


def hb_scope() -> str:
    m = HB.meta
    w = m.get("window", {})
    mock = ('<div class="mockbar"><div class="wrap">Mock data while 7.42a games come in: these hero numbers are '
            'not real results yet.</div></div>') if HB.mock else ""
    return (f'<div class="scope-bar" role="region" aria-label="About the data"><div class="wrap num" tabindex="0"><span>Patch <b>{e(m["patch"])}</b></span>'
            f'<span>Rank <b>{e(m["rank_floor"])}</b></span><span>Games from <b>{e(date_range({"first": str(w.get("from", ""))[:10], "last": str(w.get("to", ""))[:10]}))}</b></span><span><b>{m["matches"]:,}</b> ranked games</span><span class="upd">Updated <b>{S["generated"][:10]}</b></span></div></div>{mock}')


def hb_css(files: list[str]) -> str:
    return "".join(f'<link rel="stylesheet" href="/assets/{a}">' for a in files if (SITE / "static" / a).exists())


def hb_mod(name: str):
    """herobuild.<name> when 7.42a stats are loaded, else None."""
    if not HB:
        return None
    import importlib
    try:
        return importlib.import_module(f"herobuild.{name}")
    except ModuleNotFoundError:
        return None


def hb_head() -> str:
    return "".join(f'<link rel="stylesheet" href="/assets/{a}">' if a.endswith(".css") else f'<script src="/assets/{a}" defer></script>'
                   for a in HB_ASSETS if (SITE / "static" / a).exists())


def hb_path(slug: str, pos: str, default: str, mods: dict) -> str:
    if "card" in mods:
        return mods["card"].pos_href(slug, pos, default)
    if pos == default:
        return f"/heroes/{slug}/"
    return f"/heroes/{slug}/all/" if pos == "all" else f"/heroes/{slug}/pos-{pos}/"


HERO_SUBS = (  # (sub-page slug, nav label, nav hint). "" is the overview.
    ("", "Build", "quick guide"),
    ("skills/", "Skills & talents", "order and talents"),
    ("matchups/", "Matchups", "best and worst enemies"),
    ("items/", "All items", "every item ranked"),
    ("timing/", "Detailed data", "when to buy each item"),
)
HB_KEY = ('<p class="hbkey faint">ΔW = win chance gained in the 5 minutes after the buy, vs where the buyer already was. '
          '<span class="dwchip v-helps"><span class="vm vm-helps" aria-hidden="true">✓</span> clearly helps</span> '
          '<span class="dwchip v-hurts"><span class="vm vm-hurts" aria-hidden="true">✗</span> clearly hurts</span> '
          '<span class="dwchip v-unsure"><span class="vm vm-unsure" aria-hidden="true">~</span> not sure yet</span> '
          '<span class="dwchip v-thin"><span class="vm vm-thin" aria-hidden="true">·</span> too few games (under 100)</span> '
          '<a href="/how-dw-works/">How ΔW works</a></p>')


def hb_block(bid: str, title: str, what: str, inner: str) -> str:
    """One yellow-edged section: heading, a one-line 'what this shows', then the content."""
    return (f'<section class="hbblock" id="{bid}" aria-labelledby="{bid}-h"><h2 id="{bid}-h">{e(title)}</h2>'
            f'<p class="hbwhat">{e(what)}</p>{inner}</section>')


def hb_fold(bid: str, title: str, what: str, inner: str, wide_open: bool = False) -> str:
    """An hb_block that starts closed: the heading and 'what this shows' line stay visible.
    wide_open: site.js opens it on screens wider than a phone."""
    return (f'<details class="hbblock hbfold" id="{bid}"{" data-wide-open" if wide_open else ""}><summary><h2>{e(title)}</h2>'
            f'<span class="hbwhat">{e(what)}</span></summary>{inner}</details>')


def hero_nav(name: str, hrefs: dict[str, str], current: str, anchors: list[tuple[str, str]]) -> str:
    """Section nav: a tab bar under the hero header at every width (Jarvis pass, 2026-12-15; it was a right rail on
    wide screens). Each section is its own page; the current page's blocks follow as an "On this page" row."""
    items = []
    for sub, label, hint in HERO_SUBS:
        if sub not in hrefs:
            continue
        cur = ' aria-current="page"' if sub == current else ""
        inner = (f'<a href="{hrefs[sub]}"{cur}><span class="hbnav-l">{label}</span>'
                 f'<span class="hbnav-h">{hint}</span></a>')
        if cur and len(anchors) > 1:
            inner += '<ol class="hbnav-sub">' + "".join(f'<li><a href="#{a}">{e(t)}</a></li>' for a, t in anchors) + "</ol>"
        items.append(f"<li>{inner}</li>")
    onpage = ""
    if len(anchors) > 1:
        onpage = ('<nav class="hbonpage" aria-label="On this page"><span>On this page:</span>'
                  + "".join(f'<a href="#{a}">{e(t)}</a>' for a, t in anchors) + "</nav>")
    return (f'<div class="wrap hbnav-wrap"><nav class="hbnav" aria-label="{e(name)} sections"><p class="hbnav-t">{e(name)}</p>'
            f'<ol class="hbnav-list">{"".join(items)}</ol></nav>{onpage}</div>')


def hb_relink(html: str, base: str, sub: str, has_items_anchor: bool) -> str:
    """The card and tables link to #timing-<item> and #items; on split pages those live on other pages."""
    if sub != "timing/":
        html = html.replace('href="#timing-', f'href="{base}timing/#timing-')
    if sub != "items/":
        html = html.replace('href="#items"', f'href="{base}items/#items"' if has_items_anchor else f'href="{base}items/"')
    return html


def timing_share_image(slug: str, facts: dict) -> str:
    """The card for /heroes/<slug>/timing/, or "" (the page then shows the site card)."""
    if not SHARE_IMAGES or not share_card.available(FONTS):
        return ""
    url = f"/heroes/{slug}/timing/share-card.png"
    m = HB.meta
    scope = f"Patch {m['patch']} · {m['rank_floor']} · {m['matches']:,} ranked games"
    share_card.cached("timing", facts, scope, NAME, FONTS, OUT / url.lstrip("/"), CARD_CACHE)
    return url


def build_hero_v2(h: dict, neighbours: list[dict], mods: dict) -> list[str]:
    """Split hero pages, one set per position: Build (overview), Items, Skills, When to buy; plus one Matchups page
    per hero (matchups don't depend on position). Returns the paths written (for the sitemap)."""
    hero = HB.hero(h["id"])
    default = hb.default_position(hero)
    written: list[str] = []
    name = h["name"]
    slug = h["slug"]
    patch = HB.meta["patch"]
    matchups = matchups_body(h) if MATCHUPS else ""
    match_href = f"/heroes/{slug}/matchups/"
    item_pages_built = home_pages()
    updated = S["generated"][:10]
    tbl = mods.get("tables")
    card = mods.get("card")
    all_base, all_hrefs, all_items_anchor = "", {}, False  # the all-roles page set, which thin-role pages link to
    for pos, build in hb.positions(hero):
        base = hb_path(slug, pos, default, mods)
        tparts = tbl.parts(HB, h["id"], pos, {k: item_url(k) for k in item_pages_built}) if tbl else {}
        item_secs = [(k, *tparts[k]) for k in tbl.ITEM_PARTS if k in tparts] if tbl else []
        skill_secs = [(k, *tparts[k]) for k in tbl.SKILL_PARTS if k in tparts] if tbl else []
        has_items_anchor = "items" in tparts
        hrefs = {"": base}
        if item_secs:
            hrefs["items/"] = base + "items/"
        if skill_secs:
            hrefs["skills/"] = base + "skills/"
        if "timing" in mods:
            hrefs["timing/"] = base + "timing/"
        if matchups:
            hrefs["matchups/"] = match_href
        role = "" if pos == "all" else f" {hb.POS_NAME[pos].lower()}"
        best = hb.best_path(build)
        lead = f"Best build by win chance added: {path_words([HB.item_name(k) for k in best['path']])}." if best else ""
        sample = f"patch {patch}, from {build.get('games') or 0:,} ranked games."

        def emit(sub: str, blocks: list[tuple[str, str, str]], title: str, desc: str, extra: str = "",
                 tabs: bool = True, image: str = "", image_alt: str = "") -> None:
            """blocks: (anchor id, nav title, html). The overview (sub == "") opens with the quick guide."""
            cp = card.render_parts(HB, h["id"], pos, sub if tabs else None, updated, item_pages_built,
                                   title=card.SUB_TITLE.get(sub)) if card else {}
            path = match_href if sub == "matchups/" else base + sub
            nav = hero_nav(name, hrefs, sub, [(a, t) for a, t, _ in blocks])
            main = "".join(x for _, _, x in blocks)
            get = guide_data.button_html(h["id"], name, pos) if pos in GUIDES.get(str(h["id"]), ()) else ""
            # the ΔW key only where the page shows ΔW chips (skills and matchups are shares and win rates)
            key = f'<div class="wrap">{HB_KEY}</div>' if 'class="dwchip' in main else ""
            play = f'<div class="wrap"><p class="more">{playing_link(h, "" if pos == default else pos)}</p></div>'
            top = (cp.get("quick", "") + play + get + cp.get("situational", "")) if sub == "" else key
            # the quick guide explains ΔW itself, with an example: no long method copy under it as well
            why = "" if sub == "" else explainer()
            answer = cp.get("answer", "") if sub == "" else ""
            head = cp.get("head", "")
            if sub == "matchups/":  # the title asks who counters this hero: answer under it, before the quick build
                at = '<p class="hbanswer' if '<p class="hbanswer' in head else "</div></section>"
                head = head.replace(at, matchups_answer(h) + at, 1)
            end = "" if sub == "" else (f'<section><div class="wrap">{why}<p class="more"><a href="/draft/?hero={slug}">'
                                       f'Counter build with {e(name)}</a></p></div></section>')
            body = f"""{head}
{nav}
{answer}
{top}
{ad('hero-top')}
<div class="wrap hbl"><div class="hbmain">{main}{extra}</div></div>
{end}
{ad('hero-bottom')}"""
            body = hb_relink(body, base, sub, has_items_anchor)
            trail = [("Heroes", "/heroes/"), (name, f"/heroes/{slug}/")]
            if sub:
                trail.append((next(lb for sb, lb, _ in HERO_SUBS if sb == sub), path))
            page(path, title, desc, body, active="heroes",
                 extra_head=hb_head() + GUIDE_CSS + crumbs_ld(*trail), image=image, image_alt=image_alt, scope=hb_scope())
            written.append(path)

        # Build (overview): the quick guide (in emit), then the rest behind clear section names
        cp = card.render_parts(HB, h["id"], pos, "", updated, item_pages_built) if card else {}
        blocks = []
        if cp.get("firstcore"):
            blocks.append(("first", "Most bought vs best ΔW", cp["firstcore"]))
        if cp.get("skills"):
            more = f'<p class="more"><a href="{hrefs["skills/"]}">Every level and talent</a></p>' if "skills/" in hrefs else ""
            blocks.append(("skills", "Skills & talents", hb_fold(
                "skills", "Skills & talents", "The most common skill order, and the talent picked at each level.",
                cp["skills"] + more, wide_open=True)))
        if cp.get("early"):
            blocks.append(("early", "Early items and boots", hb_fold(
                "early", "Early items and boots", "Small items bought early, and which boots.", cp["early"])))
        six = mods.get("sixslot")
        if six:
            hpos = (HB.hero(h["id"]) or {}).get("positions") or {}
            six_html, six_what = six.render(HB, hpos.get(pos) or hpos.get("all") or {}, name, hrefs.get("items/"))
            if six_html:
                blocks.append(("six", "Best 6-slot build", hb_fold("six", "Best 6-slot build", six_what, six_html)))
        peek = matchup_peek_html(h, match_href) if matchups else ""
        if peek:
            blocks.append(("peek", "Best and worst matchups", hb_fold(
                "peek", f"{name}’s best and worst matchups",
                "Win rate against each enemy hero compared with this hero's usual win rate (likely range under each). "
                "Win rate, not ΔW.", peek)))
        more_heroes = f'<section class="hbblock quiet" id="heroes"><h2>More heroes</h2>{hero_grid(neighbours)}</section>'
        more_heroes = hero_versus(h) + more_heroes
        emit("", blocks, fit_title(f"{name}{role} Dota 2 build", f" {patch}", ": items, skills, timings", f" | {NAME}"),
             fit(f"{name}{role} build, {sample}", lead, "Items, skills and timings."), more_heroes)
        if item_secs:
            emit("items/", item_secs, fit_title(f"{name}{role} Dota 2 items", f" {patch}", ": every item ranked by ΔW", f" | {NAME}"),
                 fit(f"Every item {name}{role} buys, {sample}", "Ranked by win chance added, not win rate.", lead))
        if skill_secs:
            emit("skills/", skill_secs, fit_title(f"{name}{role} Dota 2 skills and talents", f" {patch}", f" | {NAME}"),
                 f"{name}{role} skill order, max order and talents, {sample}")
        if "timing" in mods:
            curves = (BUILD or {}).get("curves", {}).get("hero_item")
            top = mods["timing"].strongest(HB, h["id"], pos, curves)
            said, image, image_alt = "", "", ""
            if top:
                top["dw"] = hb.dwp(top["dw"])
                # a role page borrowing an all-roles chart says so: the number isn't that role's own
                said = (f"{top['item']} bought {top['when']}: {top['dw']} win chance added "
                        f"({top['n']:,} buys{', all roles' if top['all_roles'] else ''}).")
                if pos == default:
                    image = timing_share_image(slug, {"name": name, **top})
                    image_alt = f"{name} item timings: {said}" if image else ""
            first = f"When to buy {name}{role} items, patch {patch}."
            emit("timing/", [("timing", "When to buy", mods["timing"].render(HB, h["id"], pos, curves=curves))],
                 fit_title(f"{name}{role} Dota 2 item timings", ": when to buy", f" {patch}", f" | {NAME}"),
                 fit(first, said) if said else
                 fit(f"When to buy {name}{role} items, {sample}", "Win chance added by the minute bought."),
                 image=image, image_alt=image_alt)
        if matchups and pos == default:
            blocks = [("matchups", "Matchups", hb_block(
                "matchups", f"{name}’s best and worst matchups",
                "Which enemy heroes make this hero win more or less often. All positions together.", matchups))]
            buys = buy_against_body(h)
            if buys:
                blocks.append(("buy-against", "What to buy", hb_block(
                    "buy-against", f"What to buy against {name}",
                    f"Items that did better or worse than usual against {name}, in points of win chance added. "
                    "All buyers together: a pattern in past games, not proof.", buys)))
            n_enemies = len(matchup_rows(h["id"]))
            lead = f"Who counters {name}? Best and worst matchups, patch {patch}: win rate against {n_enemies} enemy heroes"
            tail = "With the likely range."
            if buys and any(buy_against(h["id"])):
                long = len(f"{lead}, and items to buy against {name}. {tail}") > 160  # a long name is said once, not twice
                lead += f", and items to buy against {'them' if long else name}"
            image, image_alt = matchups_share_image(h)
            emit("matchups/", blocks, fit_title(f"{name} Dota 2 counters", f" {patch}", ": best and worst matchups", f" | {NAME}"),
                 fit(f"{lead}.", tail), tabs=False, image=image, image_alt=image_alt)
        if pos == "all":
            all_base, all_hrefs, all_items_anchor = base, dict(hrefs), has_items_anchor
    if card and all_base:
        build_thin_roles(h, hero, neighbours, mods, all_base, all_hrefs, all_items_anchor)
    return written


def playing_link(h: dict, pos: str = "") -> str:
    """The quiet way from a hero's build to /draft/'s "Playing now" panel. Opening it spends no free use."""
    role = f"&amp;pos={pos}" if pos else ""
    return f'<a href="/draft/?hero={h["slug"]}{role}">Playing {e(h["name"])} now? See what to buy next</a>'


def article(word: str) -> str:
    """"a" or "an" before a hero, item or role name."""
    return "an" if word[:1].lower() in "aeiou" else "a"


def build_thin_roles(h: dict, hero: dict, neighbours: list[dict], mods: dict, all_base: str, all_hrefs: dict,
                     all_items_anchor: bool) -> None:
    """One page per role that has games but no export block (fewer than the export's position_min_games): the role's own game
    count, a "numbers are rough" banner, and the all-roles quick build labelled as such. Every other link goes to
    the all-roles pages: this role has no items, skills or timing pages of its own. Roles with 0 games get nothing.
    These pages are noindex and not returned for the sitemap. A role with a block again is built by build_hero_v2,
    so it is indexed again on that build."""
    card = mods["card"]
    name, slug, patch = h["name"], h["slug"], HB.meta["patch"]
    default = hb.default_position(hero)
    for pos, games in hb.missing_roles(HB, h["id"], hero):
        path = hb_path(slug, pos, default, mods)
        tp = card.render_thin(HB, h["id"], pos, games, S["generated"][:10], home_pages())
        if not tp:
            continue
        role = hb.POS_NAME[pos].lower()
        hrefs = {**all_hrefs, "": path}
        nav = hero_nav(name, hrefs, "", [])
        more_heroes = f'<section class="hbblock quiet" id="heroes"><h2>More heroes</h2>{hero_grid(neighbours)}</section>'
        body = f"""{tp["head"]}
{nav}
{tp.get("answer", "")}
{tp["quick"]}
<div class="wrap"><p class="more">{playing_link(h, pos)}</p></div>
<div class="wrap"><p class="more hbthin-more"><a href="{all_base}">Full all-roles build for {e(name)}</a>: items, skills and timings from every role.</p></div>
{ad('hero-top')}
<div class="wrap hbl"><div class="hbmain">{more_heroes}</div></div>
<section><div class="wrap"><p class="more"><a href="/how-it-works/">How it works</a> · <a href="{METHOD_PATH}">How ΔW works</a></p></div></section>
{ad('hero-bottom')}"""
        body = hb_relink(body, all_base, "", all_items_anchor)
        page(path, fit_title(f"{name} {role} Dota 2 build", f" {patch}", ": few games so far", f" | {NAME}"),
             fit(f"{name} as {role} in patch {patch}: only {games:,} ranked games so far, too few for {article(role)} {role} build.",
                 "Shows the all-roles build."),
             body, active="heroes",
             extra_head='<meta name="robots" content="noindex,follow">' + hb_head()
             + crumbs_ld(("Heroes", "/heroes/"), (name, f"/heroes/{slug}/")),
             scope=hb_scope())


def build_hero(h: dict, meta: dict, neighbours: list[dict]) -> None:
    end_rows = sort_rows(S["by_hero"][h["id"]])
    rows = order_rows("1", h["id"]) or end_rows
    five = rows is not end_rows  # 5-minute window from the build data, else "until sold or game end"
    total = sum(r["n"] for r in rows)
    main_item = max(rows, key=lambda r: r["n"])
    end_main = next((r for r in end_rows if r["key"] == main_item["key"]), None)
    mv = verdict(main_item)
    clear = [r for r in rows if verdict(r) in ("helps", "hurts")]
    best = next((r for r in rows if verdict(r) == "helps"), None)
    def iname(r: dict) -> str:
        return e(S["items"][r["key"]]["name"])
    window = "In the 5 minutes after the buy it" if five else "It"
    answer = (f"Most players open with <strong>{iname(main_item)}</strong> ({main_item['n']:,} of {total:,} games). "
              f"{window} changes win chance by <strong>{hb.dwp(main_item['dw'])}</strong>, {LABEL[mv].lower()}.")
    if best and best["key"] != main_item["key"]:
        answer += f" The clearest gain is <strong>{iname(best)}</strong> at <strong>{hb.dwp(best['dw'])}</strong>."
    if not clear:
        answer += " No item is clearly better or worse yet: more games will sharpen this."
    if five and end_main:
        answer += f" Counted until it's sold or the game ends, {iname(main_item)} is {hb.dwp(end_main['dw'])}."
    if five:
        later = hero_later(h)
        timing = (timing_curve(main_item["key"], h) + (timing_states(h["id"], end_main) if end_main else "")
                  + (timing_curve(best["key"], h) if best and best["key"] != main_item["key"] else ""))
        links = [("first", "1st item")] + [(f"order-{o}", f"{ORDINAL[o]} item") for o in ("2", "3") if order_rows(o, h["id"])]
        links += [("builds", "Common builds")] if common_slot_rows(h["id"], "1") else []
        jump = jump_links(links + ([("timing", "Timing")] if timing else []) + ([("matchups", "Matchups")] if MATCHUPS else []))
    else:
        later, jump = "", ""
        timing = timing_block(h["id"], main_item) + (timing_block(h["id"], best) if best and best["key"] != main_item["key"] else "")
    role_list = hero_roles(h["id"]) or meta.get("roles", [])
    roles = ", ".join(role_list[:3])
    blurb = f"{e(h['name'])} is a {meta.get('attack_type', '').lower()} {ATTR.get(h['attr'], '')} hero" + (f" ({e(roles)})." if roles else ".")
    custom = BLURBS.get(str(h["id"])) or BLURBS.get(h["slug"])
    if custom:
        blurb = e(custom)
    scale = five_min_scale(rows) if five else max(10, *[max(abs(r["lo"] or 0), abs(r["hi"] or 0)) for r in rows])
    body = f"""<section><div class="wrap">
<div class="hp"><img src="{e(h['img'])}" alt="{e(h['name'])}" width="256" height="144">
<div><p class="crumbs"><a href="/heroes/">Heroes</a> / {e(h['name'])}</p>
<h1>{e(h['name'])}: {'core items' if five else 'first core items'} that win</h1>
<p class="answer num">{answer}</p>
{hero_role_links(role_list)}<p class="faint">{blurb} {total:,} first core items scored at {e(S['scope']['rank'])}, patch {e(S['scope']['patch'])}.</p>
{jump}</div></div>
</div></section>
{ad('hero-top')}
<section><div class="wrap"><div class="head" id="first"><h2>{e(h['name'])}'s first core items</h2>
<p>{gl("delta-w", "ΔW")} is the win chance gained{' in the 5 minutes after the buy' if five else ' while the item was held'}, vs where the buyer already was. The line is the {gl("wilson-range", "range")} the real value very likely sits in.
Items under {MIN} buys on {e(h['name'])} are early signs only (see {gl("sample-size", "sample size")}). Not sure what a {gl("core-item", "core item")} is? <a href="{GLOSSARY_PATH}">Read the glossary</a>.</p></div>
{first_views(h, rows, scale, five)}
<p class="more">{playing_link(h)}</p>
{'' if five else timing}
</div></section>
{later}
{common_builds(h) if five else ''}
{f'<section><div class="wrap" id="timing">{timing}</div></section>' if five and timing else ''}
{matchups_section(h)}
{embed_block(h)}
<section><div class="wrap">{explainer(five)}</div></section>
{premium()}
<section><div class="wrap"><div class="head"><h2>More heroes</h2></div>{hero_grid(neighbours)}</div></section>
{ad('hero-bottom')}"""
    desc = fit(f"{h['name']}'s most bought first core item, {S['items'][main_item['key']]['name']}, changes win chance by "
               f"{hb.dwp(main_item['dw'])}.", f"Patch {S['scope']['patch']}.", f"Ranked {S['scope']['rank']}.")
    facts = {"name": h["name"], "item": S["items"][main_item["key"]]["name"], "dw": main_item["dw"], "label": LABEL[mv],
             "n": main_item["n"],
             "best": (S["items"][best["key"]]["name"], best["dw"]) if best and best["key"] != main_item["key"] else None}
    image = hero_share_image(h, facts)
    page(f"/heroes/{h['slug']}/", fit_title(f"{h['name']} Dota 2 first core item", f" {S['scope']['patch']}", f" | {NAME}"), desc, body,
         active="heroes", extra_head=crumbs_ld(("Heroes", "/heroes/"), (h["name"], f"/heroes/{h['slug']}/")),
         image=image, image_alt=f"{h['name']}: {facts['item']} {hb.dwp(facts['dw'])} win chance added, patch {S['scope']['patch']}")


def role_slug(role: str) -> str:
    return role.lower().replace(" ", "-")


def hero_roles(hero_id: str) -> list[str]:
    """OpenDota role tags for a hero (config/hero_roles.json). Unknown hero: no roles, never an error."""
    return list(HERO_ROLES["heroes"].get(str(hero_id), {}).get("roles", []))


def site_roles(heroes: list[dict]) -> list[str]:
    """Roles that at least one listed hero has, in file order. Only these get a filter page."""
    have = {r for h in heroes for r in hero_roles(h["id"])}
    return [r for r in HERO_ROLES["roles"] if r in have]


def role_nav(current: str, base: str, roles: list[str], all_label: str) -> str:
    """Plain links to the static role pages (no JS). base is '/tiers/' or '/heroes/'."""
    links = [(base, all_label, current == "")] + [(f"{base}role/{role_slug(r)}/", r, current == r) for r in roles]
    return ('<nav class="jump" aria-label="Filter by role">'
            + "".join(f'<a href="{u}"{CURRENT if on else ""}>{e(lab)}</a>' for u, lab, on in links) + "</nav>")


ROLE_ITEM_ROWS = 5  # best and worst this many items per role


def export_core_rows(hero_id: str) -> list[dict]:
    """One hero's core items (all positions) from the 7.42a export, the same numbers as the hero and item pages.
    Empty when the export has no file for the hero."""
    hero = HB.hero(hero_id) if HB else None
    items = (((hero or {}).get("positions") or {}).get("all") or {}).get("items", [])
    return [dict(r, dw=r["dw5"]) for r in items if HB.item(r["key"]).get("is_core")
            and r.get("dw5") is not None and r.get("lo") is not None and r.get("wr") is not None]


def pool_role_items(role: str) -> list[dict]:
    """Items for one role: every role hero's core item rows pooled per item, from the 7.42a export
    (site.json's 1st/2nd/3rd core item tables without it). Items under the min-games rule are left out."""
    ids = {hid for hid, v in HERO_ROLES["heroes"].items() if role in v.get("roles", [])}
    parts: dict[str, list[dict]] = {}
    if HB:
        for hid in sorted(ids):
            for r in export_core_rows(hid):
                parts.setdefault(r["key"], []).append(r)
    else:
        for o in ORDINAL:
            for hid, rows in (BUILD or {}).get("order", {}).get(o, {}).get("by_hero", {}).items():
                if hid in ids:
                    for r in rows:
                        parts.setdefault(r["key"], []).append(r)
    out = [{"key": k, **p} for k, rs in parts.items() if k in S["items"] and (p := pool_rows(rs))]
    return sorted(out, key=lambda r: (-r["dw"], r["key"]))


def role_items_section(role: str) -> str:
    """"Items that suit this role": best and worst items by dW across the role's heroes. Plain tables, no JS."""
    rows = pool_role_items(role)
    head = (f'<div class="head" id="role-items"><h2>Items that suit this role</h2>'
            f'<p>As any core item ({core_rule_text()}), 5 minutes after the buy, across {e(role)} heroes. '
            f'Only items with {MIN}+ buys. Ranges are 95%.</p></div>')
    if not rows:
        return f'<section><div class="wrap">{head}<p class="faint">Not sure yet: too few games for {e(role)} heroes.</p></div></section>'
    top, bottom = split_top_bottom(rows, ROLE_ITEM_ROWS)

    def block(title: str, part: list[dict]) -> str:
        if not part:
            return ""
        body = "".join(
            f'<tr><th scope="row" class="col-item"><a class="name" href="{item_url(r["key"])}">{e(S["items"][r["key"]]["name"])}</a>'
            f'{vtag(verdict(r))}</th>'
            f'<td class="r"><span class="dw">{hb.dwp(r["dw"])}</span><br><span class="range">{hb.dw_range(r["lo"], r["hi"])}</span>'
            f'{unsure_tag(r)}</td>'
            f'<td class="r col-wr">{r["wr"]:.1f}%<br><span class="range">{r["wlo"]:.0f}% to {r["whi"]:.0f}%</span></td>'
            f'<td class="r">{r["n"]:,}</td></tr>' for r in part)
        return (f'<div class="table-wrap"><table><caption>{title}</caption><thead><tr><th scope="col">Item</th>'
                f'<th scope="col" class="r">{DW5}</th><th scope="col" class="r col-wr">Win rate (95% range)</th>'
                f'<th scope="col" class="r">Buys</th></tr></thead><tbody>{body}</tbody></table></div>')
    return (f'<section><div class="wrap">{head}{block("Biggest win chance added", top)}'
            f'{block("Smallest win chance added", bottom)}</div></section>')


def hb_has_positions() -> bool:
    return bool(HB) and any(h.get("positions") for h in HB.index.get("heroes", []))


def build_heroes_pos(ix) -> list[str]:
    """7.42a heroes index: /heroes/ grid is built in build_heroes_index; this writes /heroes/pos-<n>/ lists."""
    paths = []
    if not hb_has_positions():
        return paths  # early data: no position counts yet, so no empty position pages
    for pos in ("1", "2", "3", "4", "5"):
        name = hb.POS_NAME[pos]
        body = (f'<section><div class="wrap"><div class="head"><h1 class="page-title">{e(name)} heroes</h1>'
                f'<p>Heroes played at position {pos} in patch {e(HB.meta["patch"])}, most games first. Each tile shows the '
                f'item that adds the most win chance (ΔW) for them, from {hb.HEADLINE_BUYS}+ buys.</p>{ix.positions_nav(pos)}</div>{ix.hero_grid(HB, pos)}</div></section>')
        path = f"/heroes/pos-{pos}/"
        page(path, fit_title(f"Best Dota 2 {name.lower()} heroes", f", patch {HB.meta['patch']}", ": builds by win chance added", f" | {NAME}"),
             f"Dota 2 {name.lower()} heroes in patch {HB.meta['patch']}, with each hero's item that adds the most win chance.",
             body, active="heroes", extra_head=hb_css(ix.head_assets()), scope=hb_scope())
        paths.append(path)
    return paths


def build_heroes_index(heroes: list[dict]) -> None:
    roles = site_roles(heroes)
    ix = hb_mod("indexpage")
    for role in [""] + roles:
        part = [h for h in heroes if not role or role in hero_roles(h["id"])]
        nav = role_nav(role, "/heroes/", roles, "All roles") if roles else ""
        title = f"{role} heroes" if role else "Heroes"
        intro = f"{len(part)} heroes tagged {e(role)} by OpenDota. " if role else ""
        tags = ""
        if not role:
            # Search and positions come first; the OpenDota role tags are tucked away.
            tags, nav = (f'<details class="role-tags"><summary>Filter by role tag</summary>{nav}</details>' if nav else ""), ""
        body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">{e(title)}</h1>
<p>{intro}Pick a hero to see which first core items add win chance. Each tile shows the item that adds the most win chance (ΔW) for that hero, from {hb.HEADLINE_BUYS}+ buys, then games and win rate.{" Roles are OpenDota's tags: a hero can have several." if role else ""}</p>{nav}</div>
{search_box(heroes) if not role else ''}<div class="spacer"></div>{((ix.positions_nav("all") if hb_has_positions() else "") + ix.hero_grid(HB, "all")) if ix and not role else hero_grid(sorted(part, key=lambda h: h['name']))}{tags}</div></section>{role_items_section(role) if role else ''}{ad('heroes-index')}"""
        page(f"/heroes/role/{role_slug(role)}/" if role else "/heroes/",
             fit_title(f"{role} Dota 2 heroes" if role else "All Dota 2 heroes", ": first core items" if role else ": best first core items",
                       f", patch {S['scope']['patch']}", f" | {NAME}"),
             (f"Dota 2 heroes tagged {role}, with their first core items ranked by win chance added." if role else
              f"Every Dota 2 hero's first core items ranked by win chance added, from {site_matches():,} ranked {S['scope']['rank']} games."),
             body, active="heroes", extra_head=hb_css(ix.head_assets()) if ix and not role else "")


def items_now() -> list[dict]:
    """Every item with a page, on the numbers its page leads with: the 7.42a export, every buy at any time.
    Parts built straight into a bigger item count as the bigger item. Empty without that export."""
    if not HB:
        return []
    rows = [dict(r, dw=r["dw5"], n=r.get("buys") or 0) for r in HB.index.get("items") or []
            if r.get("key") in S["items"] and not r.get("is_new") and r.get("dw5") is not None and r.get("wr") is not None]
    return sort_rows(rows)


def grade_chip(key: str) -> str:
    """The item page's report card letter as a small link; "" when that page has no card."""
    f = card_facts_new(key) if any(r["key"] == key for r in order_rows("1")) or (key in EXPORT_ONLY and not under_core_cost(key)) else None
    if not f:
        return ""
    g = f["grade"]
    return (f'<a class="gchip g-{"q" if g == "?" else g.lower()}" href="{item_url(key)}#report-card" '
            f'title="Report card: {GRADES[g]}" aria-label="Report card grade {g}, {GRADES[g]}">{g}</a>')


# /items/ "All games / Behind / Even / Ahead". The limits are export_v2.context_rows' net worth lead at the buy.
ITEM_STATES = ("behind", "even", "ahead")


def item_states(rows: list[dict]) -> dict:
    """{state: {lower-cased item name: row numbers and cells}} for the items list, from each item file's context[].
    static/site.js swaps these into the table; the cells are built here so they match the rest of the site."""
    ctx = {r["key"]: {c.get("state"): c for c in (HB.item_file(r["key"]) or {}).get("context") or []} for r in rows}
    if not any(ctx.values()):
        return {}
    out = {}
    for state in ITEM_STATES:
        part = []
        for r in rows:
            c = ctx[r["key"]].get(state) or {}
            part.append({"key": r["key"], "n": c.get("n") or 0, "dw": c.get("dw5"), "lo": c.get("lo"), "hi": c.get("hi")})
        solid = [s for s in part if s["dw"] is not None and hb.verdict(dict(s, dw5=s["dw"])) != "thin"]
        scale = five_min_scale(solid)
        out[state] = {}
        for s in part:
            v = hb.verdict(s)
            bars = bar(s, scale, v) if s["dw"] is not None else ""
            rng = "too few games" if v == "thin" else span(s["lo"], s["hi"])
            out[state][S["items"][s["key"]]["name"].lower()] = {
                "n": s["n"], "dw": s["dw"] if s["dw"] is not None else 0, "v": v, "tag": vtag(v), "bar": bars,
                "cell": f'<span class="dw">{hb.dwp(s["dw"])}</span><br><span class="range">{rng}</span>'}
    return out


def state_switch() -> str:
    """Hidden until site.js wakes it, like the filter bar, so the page without JS is unchanged."""
    buttons = "".join(f'<button type="button" data-state="{k}" aria-pressed="{"false" if k else "true"}">{label}</button>'
                      for k, label in (("", "All games"), ("behind", "Behind"), ("even", "Even"), ("ahead", "Ahead")))
    return f"""<div data-states="/items/states.json" data-for="items-table" hidden>
<div class="view-toggle" role="group" aria-label="Game state when the item was bought">{buttons}</div>
<p class="faint view-note">Behind, Even and Ahead: the buyer's team was over 3,000 net worth behind, within 3,000, or over 3,000 ahead
when the item was bought. A pattern in past games, not proof. Items with overlapping likely ranges are too close to call, so don't read much into one place up or down.</p>
<p class="faint" role="status"></p></div>"""


def item_list_views(rows_old: list[dict]) -> str:
    """The items list: core items (1st core item under the rule, 5 minutes) with a toggle to the old
    'first item bought' view, like the hero pages. Without build data, the old table only."""
    now = items_now()
    if now:
        return f"""<p class="faint view-note">Every buy of each item, at any time in the game, ranked by the win chance it added in
the 5 minutes after. A part built straight into a bigger item counts as the bigger item. The letter is the item's
<a href="/how-it-works/#grades">report card grade</a>.</p>
{state_switch() if item_states(now) else ""}
{table_tools('items-table', 'items', search=True)}
{item_rows(now, five_min_scale(now), blurbs=True, table_id='items-table', dw_label=DW5, chips=True)}"""
    core = order_rows("1")
    first = sort_rows(BUILD["first_item"]["overall"]) if BUILD and "first_item" in BUILD else []
    if not core or not first:
        return f"{table_tools('items-table', 'items', search=True)}\n{item_rows(rows_old, 12, blurbs=True, table_id='items-table')}"
    rule = core_rule_text()
    return f"""<div class="view-toggle" role="group" aria-label="Which items count as the 1st item" data-view-toggle hidden>
<button type="button" data-show="core" aria-pressed="true">Core items <span class="faint">{rule}</span></button>
<button type="button" data-show="first" aria-pressed="false">First item bought <span class="faint">old rule</span></button>
</div>
<div class="view" data-view="core"><p class="faint view-note">Core items: each player's first item worth {rule}, ranked by
the win chance it added in the 5 minutes after the buy. Each item's page also has a <a href="/how-it-works/#grades">report card grade</a>
for it as any core item, which can differ.</p>
{table_tools('items-table', 'items', search=True)}
{item_rows(core, five_min_scale(core), blurbs=True, table_id='items-table', dw_label=DW5)}</div>
<div class="view" data-view="first"><p class="faint view-note">First item bought, old rule: the first item worth 1,900+ gold,
or Drum, Vanguard, Veil, Distiller or Mekansm, 5 minutes after the buy. The core rule moves {BUILD['rule']['moved']:.0%} of these 1st items down.</p>
{table_tools('items-table-first', 'items', search=True)}
{item_rows(first, five_min_scale(first), blurbs=True, table_id='items-table-first', dw_label=DW5)}</div>"""


def build_items() -> None:
    rows = sort_rows(S["overall"])
    now = items_now()
    five = bool(now or order_rows("1"))
    count = len(now or order_rows("1")) or len(rows)
    kind = "items" if now else "first core items"
    new, myths = new_items_section(), myth_lists(fold=True)
    below = [("why", "Why not win rate?")] + [(a, t) for a, t, part in (("new-h", "New items", new), ("myths", "Where win rate lies", myths)) if part]
    body = f"""<section><div class="wrap items-page"><div class="head"><h1 class="page-title">{"Every item" if now else "Every first core item"}</h1>
<p>All heroes together, ranked by the win chance each item added{"" if now else " as a first core item"}. Compare it with the win rate:
the two disagree more often than you'd think.</p></div>
{jump_links(below)}<div class="spacer"></div><div class="items-list">{item_list_views(rows)}</div>
<div id="why">{explainer(five)}</div>{new}<div id="myths">{myths}</div></div></section>{premium()}{ad('items-bottom')}"""
    page("/items/", fit_title(f"Dota 2 {kind} ranked by win chance added", f", patch {S['scope']['patch']}", f" | {NAME}"),
         f"{count} Dota 2 items ranked by the win chance they add, next to their win rate. Ranked {S['scope']['rank']}.",
         body, active="items", extra_head=hb_css(["hb-base.css"]) if new_items() else "")
    states = item_states(now)
    if states:
        (OUT / "items" / "states.json").write_text(json.dumps(states, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")


# --- new 7.42 items: STRATZ doesn't report their buys, so they come only from the OpenDota-parsed sample ---
NEW_BADGE = '<span class="newbadge">New in 7.42</span>'


def new_items() -> list[dict]:
    """v1.2 index rows marked is_new that have an item file, most bought first. Empty without 7.42a stats."""
    if not HB:
        return []
    rows = [r for r in (HB.index.get("items") or []) if r.get("is_new") and HB.item_file(r["key"])]
    return sorted(rows, key=lambda r: -(r.get("buys") or 0))


def new_sample() -> dict:
    return (HB.meta.get("new_items_sample") or {}) if HB else {}


def new_items_section() -> str:
    """The /items/ list of new items, with the sample note. Their numbers aren't comparable to the big table."""
    rows = new_items()
    if not rows:
        return ""
    li = "".join(f'<li><a href="{item_url(r["key"])}"><img src="{e(HB.item(r["key"]).get("img", ""))}" alt="" width="44" '
                 f'height="32" loading="lazy"><span>{e(HB.item_name(r["key"]))}</span></a> {hb.dw_chip(dict(r, n=r.get("buys", 0)))}'
                 f'<span class="faint num">{r.get("buys", 0):,} buys</span></li>' for r in rows)
    note = new_sample().get("note", "")
    return (f'<section class="newitems" aria-labelledby="new-h"><h2 id="new-h">{NEW_BADGE} New items</h2>'
            f'<details class="myth-fold" data-wide-open><summary>{len(rows)} new items, small sample</summary>'
            f'<p class="faint">{e(note)}</p><ul class="newlist">{li}</ul></details>{OPEN_WIDE}</section>')


def build_new_item(r: dict) -> str:
    """A page for one new item from the v1.2 export alone (it isn't in the old-shape site data). Returns its path."""
    key = r["key"]
    name = HB.item_name(key)
    f = HB.item_file(key) or {}
    smp = f.get("sample") or new_sample()
    games, pool = f.get("matches") or r.get("matches") or 0, smp.get("matches") or 0
    rate = f" ({games / pool:.0%})" if pool else ""
    ip = hb_mod("itempage")
    top = ip.top_block(HB, key, heroes_anchor="#when") if ip else ""
    when = ip.render(HB, key, split=not top) if ip else ""
    body = f"""<section><div class="wrap">
<div class="hp item-head"><img src="{e(HB.item(key).get('img', ''))}" alt="{e(name)}" width="88" height="64">
<div><p class="ifrom" data-from hidden></p><p class="crumbs"><a href="/items/">Items</a> / {e(name)}</p>
<h1>{e(name)} {NEW_BADGE}</h1>
<p class="answer num">Bought in {games:,} of the {pool:,} games where we can see its buys{rate}, {(f.get('buys') or 0):,} buys in all.</p>
<p class="faint">{e(smp.get('note', ''))} Treat these numbers as early: the sample is small.</p></div></div>
{top}</div></section>
<div class="wrap">{when}</div>
{'' if top else f'<section><div class="wrap">{explainer()}</div></section>'}"""
    path = item_url(key)
    page(path, fit_title(f"{name} Dota 2 item", " (new in 7.42)", ": win chance added", f", {S['scope']['patch']}", f" | {NAME}"),
         f"{name}, new in Dota 2 7.42: win chance added in the 5 minutes after the buy, from {pool:,} parsed ranked games.",
         body, active="items",
         extra_head=(hb_css(ip.head_assets()) if when else "") + crumbs_ld(("Items", "/items/"), (name, path)))
    return path


def item_pages(heroes: list[dict], order: str | None = None) -> dict[str, list[tuple[dict, dict]]]:
    """(hero, stats) pairs per item: first core item until sold or game end, or one core order at 5 minutes."""
    pairs: dict[str, list[tuple[dict, dict]]] = {}
    for h in heroes:
        for s in (order_rows(order, h["id"]) if order else S["by_hero"][h["id"]]):
            pairs.setdefault(s["key"], []).append((h, s))
    return {key: sorted(rows, key=lambda p: (verdict(p[1]) == "thin", -p[1]["dw"])) for key, rows in pairs.items()}


def order_summary(key: str) -> str:
    """One item as the 1st, 2nd and 3rd core item, all heroes, 5-minute window."""
    out = []
    for o in ORDINAL:
        s = next((r for r in order_rows(o) if r["key"] == key), None)
        if s:
            v = verdict(s)
            out.append(f"""<tr {row_attrs(ORDINAL[o], s, v)}>
<td class="col-item"><div class="item"><span><span class="name">{ORDINAL[o]} core item</span>{vtag(v)}</span></div></td>
{stat_cells(s, five_min_scale(order_rows(o)), v)}""")
    return table("Bought as", "".join(out), "", DW5) if out else ""


def later_by_hero(key: str, name: str, later: dict[str, dict]) -> str:
    """The item as 2nd and 3rd core item by hero, folded so the page stays short."""
    parts = []
    for o in ("2", "3"):
        rows = later[o].get(key, [])
        if rows:
            parts.append(f"""<details class="more-table" id="order-{o}"><summary>{name} as the {ORDINAL[o]} core item, by hero <span class="faint num">({len(rows)} heroes)</span></summary>
{hero_rows(rows, five_min_scale([s for _, s in rows]), f'item-table-{o}', DW5)}</details>""")
    return "".join(parts)


def hero_pairs_now(key: str) -> list[tuple[dict, dict]]:
    """(hero, stats) for one item from the 7.42a hero files: the same numbers as the rest of its page."""
    if not HB:
        return []
    heroes = {str(h["id"]): h for h in S["heroes"]}
    pairs = [(heroes[r["hero"]], {"key": key, "n": r["n"], "dw": r["dw5"], "lo": r["lo"], "hi": r["hi"], "wr": r["wr"], "w0": r["w0"]})
             for r in HB.item_heroes(key) if r["hero"] in heroes and None not in (r["dw5"], r["wr"], r["w0"])]
    return sorted(pairs, key=lambda p: (verdict(p[1]) == "thin", -p[1]["dw"]))


def build_item(key: str, rows: list[tuple[dict, dict]], overall: dict, later: dict[str, dict] | None = None,
               not_core: bool = False) -> None:
    """later: {"2": pairs, "3": pairs} from item_pages(heroes, order); given, rows are 5-minute 1st-item pairs too.
    not_core: the item is under the core rule's cost, so the page says its numbers use the old first-item rule."""
    it = S["items"][key]
    name = e(it["name"])
    first5 = next((r for r in order_rows("1") if r["key"] == key), None)
    five = later is not None and first5 is not None
    end = overall
    if five:
        overall = first5
    v = verdict(overall)
    ip = hb_mod("itempage")
    top = ip.top_block(HB, key) if ip else ""  # the answer first
    when = ip.render(HB, key, split=not top) if ip else ""  # the 7.42a section: timing, heroes, core slot
    now_rows = hero_pairs_now(key) if when else []
    rows = now_rows or rows
    solid = [(h, s) for h, s in rows if verdict(s) != "thin"]
    lead = (f"As a first core item <strong>{name}</strong> changes win chance by <strong>{hb.dwp(overall['dw'])}</strong>"
            f"{' in the 5 minutes after the buy' if five else ''}, "
            f"{LABEL[v].lower()}, from {overall['n']:,} buys. Its win rate is {overall['wr']:.1f}%, "
            f"and buyers already had a {overall['w0']:.0f}% chance when they bought it.")
    if solid:
        h, s = max([p for p in solid if p[1]["n"] >= HOME_MIN_BUYS] or solid, key=lambda p: p[1]["dw"])
        lead += f" Best on <strong>{e(h['name'])}</strong> at <strong>{hb.dwp(s['dw'])}</strong>."
    if five:
        lead += f" Counted until it's sold or the game ends, it's {hb.dwp(end['dw'])}."
        scale = five_min_scale([s for _, s in rows])
    else:
        scale = max(10, *[max(abs(s["lo"] or 0), abs(s["hi"] or 0)) for _, s in rows]) if rows else 10
    blurb = ITEM_BLURBS.get(key)
    facts = card_facts(key) if five or (key in EXPORT_ONLY and not not_core) else None
    image = share_image(facts) if facts else ""
    table_html = (hero_rows(rows, scale, "item-table", DW5 if five or now_rows else "ΔW") if rows
                  else '<p class="muted">Too few games on any one hero yet.</p>')
    orders = ""
    if five and not now_rows:
        table_html += later_by_hero(key, name, later)
    if five and not when:  # the same ground from the older export; showing both gave two different answers
        summary, curve = order_summary(key), timing_curve(key)
        orders = f"""<section><div class="wrap"><div class="head" id="orders"><h2>{name} as 1st, 2nd or 3rd item</h2>
<p>All heroes, 5 minutes after the buy. An item can be strong early in a build and weak later, or the other way round.</p></div>
{summary}<div id="timing">{curve}</div></div></section>"""
    against = item_against_section(key, name)
    body = f"""<section><div class="wrap">
<div class="hp item-head"><img src="{e(it['img'])}" alt="{name}" width="88" height="64">
<div><p class="ifrom" data-from hidden></p><p class="crumbs"><a href="/items/">Items</a> / {name}</p>
<h1>{name}: which heroes it helps</h1>
{'' if top else f'<p class="answer num">{lead}</p>'}
</div></div>
{top}{f'<p class="faint" id="not-core">{name} costs under {BUILD['rule']['min_cost']:,} gold, so it is not counted as a core item. The by hero table below uses the old first-item rule (1,900+ gold, or Drum, Vanguard, Veil, Distiller, Mekansm), counted until it is sold or the game ends.</p>' if not_core and not now_rows and key not in EXPORT_ONLY else ''}{f'<p class="faint" id="not-core">{name} costs under {BUILD['rule']['min_cost']:,} gold, so builds don&#8217;t count it as a core item.</p>' if not_core and now_rows else ''}{f'<p class="faint small iblurb">What it does: {e(blurb)}</p>' if blurb else ''}{jump_links([("when", "Timing")] * bool(when) + [("against", "Against heroes")] * bool(against) + [("by-hero", "All heroes")] + [("report-card", "Report card")] * bool(facts))}</div></section>
{ad('item-top')}
{against}
{fold(f"Report card: grade {facts['grade']}", report_card(key, image)) if facts else ''}
{item_heroes_section(key) if five and not when else ''}
{orders}
<details class="ifold"><summary class="wrap">All heroes: {len(rows)} in the table</summary><section><div class="wrap"><div class="head" id="by-hero"><h2>{name} by hero</h2>
<p>{'Every buy, at any time in the game, 5 minutes after it. ' if now_rows else 'As the first ' + gl("core-item", "core item") + ', 5 minutes after the buy. ' if five else ''}Heroes with {MIN}+ buys come first. Below that it's an early sign only ({gl("sample-size", "sample size")}). Terms: {gl("delta-w", "ΔW")}, {gl("win-rate", "win rate")}, {gl("not-sure-yet", "not sure yet")}.</p></div>
{table_tools('item-table', 'heroes', search=True) if len(rows) > 8 else ''}
{table_html}</div></section></details>
{'' if top else f'<section><div class="wrap">{explainer(five)}</div></section>'}
{premium()}"""
    new = card_facts_new(key)  # the headline's row, also for items under the core cost
    shown = new["row"] if new else overall
    helped = [(s["n"] >= HOME_MIN_BUYS, s["dw"], h["name"]) for h, s in solid if verdict(s) == "helps"]  # 500+ buys first
    card = f"Report card {facts['grade']} ({facts['label'].lower()}). " if facts else ""
    asks = " and ".join(["when to buy"] * bool(when) + ["who it did better or worse against"] * bool(against))
    desc = fit(f"{card}{it['name']}{': ' + asks if asks else ' item stats'}, patch {S['scope']['patch']}.",
               f"{hb.dwp(shown['dw'])} win chance added from {shown['n']:,} buys.",
               f"Best on {max(helped)[2]}." if helped else "", f"{S['scope']['rank']}.")
    if when:  # after the head (title + data sentence), before the report card
        cut = body.find("</section>")
        cut = cut + len("</section>") if cut >= 0 else 0
        body = body[:cut] + fold("When to buy: chart and numbers", f'<div class="wrap">{when}</div>') + body[cut:]
    page(item_url(key), item_title(it["name"], S["scope"]["patch"], bool(when), bool(against)), desc, body, active="items",
         extra_head=hb_css((ip.head_assets() if when else []) + ["hb-card.css"] * bool(against)) + crumbs_ld(("Items", "/items/"), (it["name"], item_url(key))), image=image, image_alt=f"{it['name']} report card: grade {facts['grade']}, {facts['label'].lower()}" if facts else "")


SITE_CARD_PATH = "/share-card.png"


def site_share_image() -> str:
    """The link-preview image for pages without their own card: "" if Pillow or the fonts are missing."""
    if not SHARE_IMAGES or not share_card.available(FONTS):
        return ""
    target = OUT / SITE_CARD_PATH.lstrip("/")
    if not target.exists():
        scope = f"Patch {S['scope']['patch']} · {S['scope']['rank']} · {site_matches():,} ranked games"
        share_card.cached("site", {"tagline": cfg["tagline"]}, scope, NAME, FONTS, target, CARD_CACHE)
    return SITE_CARD_PATH


def share_image(facts: dict) -> str:
    """Draw the item's report card PNG next to its page and return its URL, or "" if Pillow or the fonts are missing."""
    if not SHARE_IMAGES or not share_card.available(FONTS):
        return ""
    url = item_url(facts["key"]) + "report-card.png"
    scope = (f"Patch {S['scope']['patch']} · {S['scope']['rank']} · {site_matches():,} ranked games · "
             f"core items {core_rule_text()}")
    share_card.cached("item", facts, scope, NAME, FONTS, OUT / url.lstrip("/"), CARD_CACHE)
    return url


def hero_share_image(h: dict, facts: dict) -> str:
    """Draw the hero's share card next to its page and return its URL, or "" if Pillow or the fonts are missing."""
    if not SHARE_IMAGES or not share_card.available(FONTS):
        return ""
    url = f"/heroes/{h['slug']}/share-card.png"
    scope = f"Patch {S['scope']['patch']} · {S['scope']['rank']} · {site_matches():,} ranked games"
    share_card.cached("hero", facts, scope, NAME, FONTS, OUT / url.lstrip("/"), CARD_CACHE)
    return url


def svg_line(points: list[tuple[float, float]], x_max: float, y_min: float, y_max: float, color: str, diag: bool, label: str) -> str:
    W, H, L, B = 420, 260, 40, 30
    def sx(v: float) -> float:
        return L + v / x_max * (W - L - 10)

    def sy(v: float) -> float:
        return H - B - (v - y_min) / (y_max - y_min) * (H - B - 10)

    grid = "".join(f'<line x1="{L}" x2="{W - 10}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#252c4a"/>'
                   f'<text x="{L - 6}" y="{sy(v) + 4:.1f}" fill="#6b7398" font-size="11" text-anchor="end">{v:.0f}%</text>'
                   for v in (y_min, (y_min + y_max) / 2, y_max))
    d = f'<line x1="{sx(0)}" y1="{sy(y_min)}" x2="{sx(x_max)}" y2="{sy(y_max)}" stroke="#6b7398" stroke-dasharray="4 4"/>' if diag else ""
    pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in points)
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{e(label)}" style="width:100%;max-width:520px;height:auto">'
            f'{grid}{d}<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.5"/></svg>')


def grades_section() -> str:
    """How the item report card grades work, with the live cut-offs from config/core_items.json."""
    if not BUILD or "any" not in BUILD:
        return ""
    c = GRADE_CUT
    return f"""<section><div class="wrap prose" id="grades"><h2 class="bone">Report card grades</h2>
<p>Each item page grades the item as any core item ({core_rule_text()}), all heroes, over the 5 minutes after the buy.</p>
<p><strong>A</strong>: clearly helps (the whole likely range is above 0) and adds at least {signed(c['a_min_dw'])} points.
<strong>B</strong>: clearly helps, by less. <strong>C</strong>: the range crosses 0, so we can't tell yet.
<strong>D</strong>: clearly hurts. <strong>F</strong>: clearly hurts by {signed(c['f_max_dw'])} points or more.
<strong>?</strong>: under {c['min_buys']:,} buys.</p>
<p>More on sample sizes, core items and grades: <a href="/how-dw-works/">How ΔW works</a>.</p></div></section>"""


def window_note() -> str:
    if not BUILD:
        return "<p><strong>The window.</strong> Every ΔW counts from the buy until the item is upgraded, sold or the game ends.</p>"
    return ("<p><strong>One window.</strong> Every headline ΔW on the site is the 5 minutes after the buy: it's about 2.3x less noisy "
            "than counting until the item is sold or the game ends. A few pages also show that longer number as a second figure, "
            "and say so when they do.</p>")


def core_note() -> str:
    """What "core item" means on this build, for /how-it-works/."""
    if not (BUILD or {}).get("rule"):
        return f"<p><strong>What counts as a first core item:</strong> {e(S['scope']['item_rule'])}.</p>"
    return (f'<p><strong>Core items.</strong> Any item worth {e(core_rule_text())}, counted as a player&#8217;s 1st, 2nd or 3rd. '
            f'Details: <a href="{METHOD_PATH}#core">what counts as a core item</a>.</p>')


def build_how() -> None:
    m = S["model"]
    cal = svg_line([(c["p"], c["won"]) for c in m["calibration"]], 100, 0, 100, "#e8b54a", True,
                   "Predicted win chance against how often those teams won")
    acc = svg_line([(r["m"], r["acc"]) for r in m["by_minute"]], max(r["m"] for r in m["by_minute"]), 50, 100, "#179dac", False,
                   "How often the model calls the winner, by game minute")
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">How it works</h1>
<p>Win rate tells you who bought an item and won. We want to know whether the item helped them win.</p>
<p>This page covers the win chance model and how it is checked. For what a ΔW number means, sample sizes, core items and grade cut-offs, see <a href="/how-dw-works/">How ΔW works</a>.</p></div>
<ol class="steps">
<li><span><strong>Read the game state</strong>Every minute of {site_matches():,} ranked games: gold, XP, net worth, wards and buildings for all ten players.</span></li>
<li><span><strong>Estimate win chance</strong>A model trained on those games gives each team's chance to win at any moment. It never sees items, so the item can't sneak into the answer.</span></li>
<li><span><strong>Measure the change</strong>For each core item, the buyer's win chance when they buy it, then 5 minutes later. Averaged over every buy. Every game is scored by a model that never trained on it.</span></li>
</ol></div></section>
<section><div class="wrap"><div class="head"><h2>Can you trust the win chance?</h2>
<p>On the dashed line, "70%" means teams win 70% of the time. Ours sits close, a little too confident at the edges.</p></div>{cal}
<div class="head gap"><h2>How often it calls the winner</h2>
<p>About {max(r['acc'] for r in m['by_minute']):.0f}% by minute 30. Long games are the close ones, so it dips after.</p></div>{acc}
{proof_link('<p class="more">Full checks, sanity tests and limits: ', "Can you trust these numbers?", "</p>")}</div></section>
<section><div class="wrap prose"><h2 class="bone">What it can't tell you</h2>
<p><strong>It's not cause and effect.</strong> We remove the "bought when already winning" effect, but not player skill or the enemy draft.</p>
<p><strong>Small samples wobble.</strong> Every number carries a verdict, and thin ones say so.</p>
{window_note()}
{core_note()}</div></section>
{guide_data.how_section()}
{grades_section()}"""
    page("/how-it-works/", f"How {NAME} ranks Dota 2 items | {NAME}",
         "How we measure the win chance a Dota 2 item adds: a calibrated win probability model, item-blind scoring and honest uncertainty.",
         body, active="how")


METHOD_PATH = "/how-dw-works/"
PROOF_CSS = """<style>
.proof-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:18px 0 22px}
.proof-stats div{border:1px solid var(--line);border-radius:12px;padding:14px;background:var(--slate)}
.proof-stats b{display:block;font-family:var(--display);font-size:1.5rem;color:var(--gold-text)}
.proof-stats span{color:var(--haze);font-size:.875rem}
.proof-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:24px;margin:22px 0}
.proof-grid figure{margin:0}.proof-grid h3{margin:0 0 4px}.proof-grid figcaption p{margin:0 0 8px;color:var(--haze)}
.proof-chart{width:100%;height:auto;max-width:520px;display:block}
.proof-key{font-size:.85rem;color:var(--haze);display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center}
.proof-key span{display:inline-block;width:18px;height:3px;margin-right:-8px}.k-gold{background:var(--gold)}
.k-arcane{background:repeating-linear-gradient(90deg,var(--arcane) 0 6px,transparent 6px 10px)}
.dim{color:var(--dusk)}.proof-table td{vertical-align:top;min-width:150px}.proof-list{padding-left:20px}.proof-list li{margin:0 0 14px}
</style>"""


def method_examples() -> tuple[dict | None, dict | None]:
    """Two real rows for the methodology page: the most bought core item and the least bought one that still
    has a range (MIN buys or more), so the page can show a range shrinking as buys pile up."""
    rows = []
    for r in (BUILD or {}).get("any", []):
        if r["key"] not in S["items"]:
            continue
        f = HB.item_file(r["key"]) if HB else None
        if f and f.get("dw5") is not None:  # the same numbers as the item's own page
            r = {"key": r["key"], "n": f.get("buys") or 0, "dw": f["dw5"], **{k: f.get(k) for k in ("lo", "hi", "wr", "w0")}}
        rows.append(r)
    if not rows:
        return None, None
    big = max(rows, key=lambda r: r["n"])
    small = [r for r in rows if MIN <= r["n"] and r["lo"] is not None and r["hi"] is not None and r is not big]
    return big, (min(small, key=lambda r: r["n"]) if small else None)


def grade_counts() -> dict[str, int]:
    """How many core items get each grade today (as any core item, all heroes, 5 minutes)."""
    counts = {g: 0 for g in GRADES}
    for r in (BUILD or {}).get("any", []):
        new = card_facts_new(r["key"])  # the same letter the item's page shows
        counts[new["grade"] if new else grade(r)] += 1
    return counts


def build_method() -> None:
    """How ΔW works: a plain-English methodology page. Every number comes from site.json or config/core_items.json,
    so it stays right when the data or the cut-offs change."""
    c, rule = GRADE_CUT, (BUILD or {}).get("rule")
    big, small = method_examples()
    five = "the 5 minutes after the buy" if BUILD else "the time until the item is upgraded, sold or the game ends"

    example = ""
    if big:
        name = e(S["items"][big["key"]]["name"])
        example = f"""<p class="explain"><strong>A real example.</strong> {name} is the most bought core item:
{big['n']:,} buys. When it was bought, the buyer's team had on average a <strong>{big['w0']:.1f}%</strong> chance to win.
Five minutes later that chance had moved by <strong>{signed(big['dw'])} points</strong>. That {signed(big['dw'])} is {name}'s ΔW.
Its final win rate was {big['wr']:.1f}%, but that mostly shows the buyers were already {"ahead" if big['w0'] >= 50 else "behind"}, not what the item did.</p>"""

    sizes = ""
    if big and small:
        sname = e(S["items"][small["key"]]["name"])
        sizes = f"""<div class="method-table"><table><thead><tr><th scope="col">Item</th><th scope="col" class="r">Buys</th>
<th scope="col" class="r">ΔW</th><th scope="col" class="r">Likely range</th></tr></thead><tbody>
<tr><td>{e(S['items'][big['key']]['name'])}</td><td class="r num">{big['n']:,}</td><td class="r num">{hb.dwp(big['dw'])}</td><td class="r num">{span(big['lo'], big['hi'])}</td></tr>
<tr><td>{sname}</td><td class="r num">{small['n']:,}</td><td class="r num">{hb.dwp(small['dw'])}</td><td class="r num">{span(small['lo'], small['hi'])}</td></tr>
</tbody></table></div>
<p>Same data, same maths. The item with more buys has a much tighter range{
f", and {sname}'s range crosses 0, so it says {vtag(verdict(small))}" if verdict(small) == "unsure" else ""}.</p>"""

    if rule:
        extra = []
        if rule.get("include"):
            extra.append("plus " + ", ".join(rule["include"]))
        if rule.get("exclude"):
            extra.append("but never " + ", ".join(rule["exclude"]))
        core = f"""<p>A <strong>core item</strong> is any item worth <strong>{rule['min_cost']:,} gold or more</strong>{(' (' + '; '.join(extra) + ')') if extra else ''}.
Each player's core items are numbered 1st, 2nd, 3rd by the time they were bought.</p>
<p>{"Cheap pickups like Magic Wand, Mask of Madness or Drum never count, so they" if not rule.get("include") else "Cheap pickups"} can't take the "1st item" slot from the item the build is really about.
Under the old rule (1,900+ gold plus a few cheaper items), {rule['moved']:.0%} of 1st items were cheap pickups that now move down.</p>"""
    else:
        core = f"<p>A <strong>first core item</strong> is: {e(S['scope']['item_rule'])}.</p>"

    pn = hb.parts_note(HB.meta) if HB else ""  # 7.42a hero pages: parts built straight into a bigger item
    parts = f"<p>On hero pages: {e(pn[0].lower() + pn[1:])}</p>" if pn else ""
    counts = grade_counts() if BUILD else {}
    today = ", ".join(f"{n} {g}" for g, n in counts.items() if g != "?") if counts else ""
    grades = f"""<div class="method-table"><table><thead><tr><th scope="col">Grade</th><th scope="col">Rule</th>
<th scope="col" class="r">Items today</th></tr></thead><tbody>
<tr><td><b>A</b> {GRADES['A']}</td><td>Whole range above 0, and ΔW is {hb.dwp(c['a_min_dw'])} or more</td><td class="r num">{counts.get('A', '–')}</td></tr>
<tr><td><b>B</b> {GRADES['B']}</td><td>Whole range above 0, ΔW under {hb.dwp(c['a_min_dw'])}</td><td class="r num">{counts.get('B', '–')}</td></tr>
<tr><td><b>C</b> {GRADES['C']}</td><td>Range crosses 0</td><td class="r num">{counts.get('C', '–')}</td></tr>
<tr><td><b>D</b> {GRADES['D']}</td><td>Whole range below 0, ΔW above {hb.dwp(c['f_max_dw'])}</td><td class="r num">{counts.get('D', '–')}</td></tr>
<tr><td><b>F</b> {GRADES['F']}</td><td>Whole range below 0, and ΔW is {hb.dwp(c['f_max_dw'])} or less</td><td class="r num">{counts.get('F', '–')}</td></tr>
<tr><td><b>?</b> {GRADES['?']}</td><td>Fewer than {c['min_buys']:,} buys</td><td class="r num">{counts.get('?', '–')}</td></tr>
</tbody></table></div>"""

    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">How ΔW works</h1>
<p>Item verdicts, grades and build advice on {e(NAME)} come from ΔW. Hero tiers, counter picks and hero compare use plain win rate instead, and say so. Here is what ΔW means, how sure we are about it, and how the grades are set. No maths needed.</p>
<p>This page explains the numbers. For short definitions, see the <a href="/glossary/">glossary</a>. For how the win chance model is built and checked, see <a href="/how-it-works/">How it works</a>.</p></div>
{jump_links([("what", "What ΔW means"), ("sizes", "Sample sizes"), ("core", "Core items"), ("grades-cut", "Grades")])}</div></section>
<section><div class="wrap prose" id="what"><h2 class="bone">What ΔW means</h2>
<p>At every moment of a game, our model gives each team a chance to win, from gold, XP, net worth, wards and buildings.
It never sees items, so an item can't sneak into its own score.</p>
<p><strong>ΔW</strong> (say "delta W") is how much the buyer's win chance changes over {five}, averaged over every buy of that item.
It's in <strong>win chance points</strong>: {hb.dwp(2.0)} means a team at 50% ends up at 52%.</p>
<p>Why not just win rate? Good items get bought by teams that are already winning, so their win rate flatters them.
ΔW starts the clock at the buy, so being ahead already doesn't count.</p>
{example}</div></section>
<section><div class="wrap prose" id="sizes"><h2 class="bone">Sample sizes and how sure we are</h2>
<p>The data is {site_matches():,} ranked games ({e(S['scope']['mode'])}, {e(S['scope']['rank'])}, patch {e(S['scope']['patch'])}).
Every row on the site says how many buys it comes from.</p>
<p>Each ΔW comes with a <strong>likely range</strong> (the thin line on each bar). Ranges worked out this way catch the true answer
95 times out of 100. Each game counts once, so ten buys in one stomp can't fake a result.</p>
<p>The range decides the label: <span class="v helps">{LABEL['helps']}</span> when the whole range is above 0,
<span class="v hurts">{LABEL['hurts']}</span> when it's all below 0, <span class="v unsure">{LABEL['unsure']}</span> when it crosses 0,
and <span class="v thin">{LABEL['thin']}</span> under {MIN:,} buys, where we don't show a verdict at all.</p>
{sizes}
<p>Under about 300 buys a range is still wide, so we keep those items out of lists like "Where win rate lies".</p>
<p>The same rules sort heroes on the <a href="/tiers/">hero tier list</a>: a hero is only "clearly" above or below average when the whole 95% range is, and under {MIN:,} games there is no verdict.</p></div></section>
<section><div class="wrap prose" id="core"><h2 class="bone">What counts as a core item</h2>
{core}{parts}</div></section>
<section><div class="wrap prose" id="grades-cut"><h2 class="bone">Report card grades</h2>
<p>Each item page has a grade from A to F. It uses the item as any core item (1st, 2nd or 3rd), all heroes, over {five}.
The grade follows the range first, then the size of the ΔW.</p>
{grades}
<p>{f"Today: {today}. " if today else ""}Almost every core item adds some win chance, so D and F are rare: buying a big item is rarely a mistake,
the question is which one adds most. The cut-offs live in one settings file, so we can tune them without touching the data.</p></div></section>
<section><div class="wrap prose"><h2 class="bone">What ΔW can't tell you</h2>
<p><strong>It's not cause and effect.</strong> We take out "bought it while already winning", but not player skill or the enemy draft.</p>
<p><strong>It's an average.</strong> An item can be great on one hero and poor on another. Hero pages split it out.</p>
<p>How the win chance model is built and checked: <a href="/how-it-works/">How it works</a>.</p></div></section>"""
    page(METHOD_PATH, f"How ΔW works: sample sizes, core items and grades | {NAME}",
         f"What ΔW means on {NAME}, how sample sizes and likely ranges work, what counts as a core item, and how A to F grades are set.",
         body, active="method")


def build_proof() -> None:
    """/proof/: model checks, sanity checks, ΔW vs win rate, limits and the STRATZ cross-check (site/proof_page.py)."""
    body = proof_body(PROOF_JSON)
    if not body:
        print("No proof.json (run src/proof_pack.py); skipping /proof/")
    if body:
        page(proof_page.PATH, f"Can you trust {NAME}? Model checks and sanity tests | {NAME}",
             f"How accurate and calibrated the {NAME} win chance model is on games it never saw, sanity checks against what good players know, and the limits.",
             body, active="proof", extra_head=PROOF_CSS)


def glossary_terms() -> list[tuple[str, str, str]]:
    """(anchor, term, plain-English entry HTML). Numbers come from the live config, so they stay right."""
    cut, rule = GRADE_CUT, core_rule_text()
    gold = f"worth {rule}" if rule else "above the cost cut-off on the methodology page"
    return [
        ("delta-w", "ΔW", f"""<p>Say &#8220;delta W&#8221;. It is how many points of win chance the buyer's team gained in the 5 minutes after the buy, vs where they already were, averaged over every buy.
A team at 50% that is at 52% five minutes later has a ΔW of {hb.dwp(2.0)}. Above 0 is good, below 0 is bad.</p>
<p>It starts the clock at the buy, so a team that was already winning gets no credit. More in <a href="{METHOD_PATH}">How ΔW works</a>.</p>"""),
        ("win-rate", "Win rate", """<p>The share of games a team won. On item pages it is the win rate of the buyers.
It flatters good items, because teams that are already ahead buy more of them. That is why we show ΔW next to it.</p>
<p>Hero tiers and hero compare use plain win rate, and say so.</p>"""),
        ("wilson-range", "Wilson range (likely range)", """<p>A win rate from a few games can be luck. The Wilson range is the band the real value very likely sits in: 95 times out of 100.
We draw it as the thin line on a bar, and write it like &#8220;52.1% to 54.3%&#8221;.</p>
<p>Narrow means we are sure. Wide means we are not. If the range crosses 50% (or 0 for ΔW), we can&#8217;t say which side the truth is on. ΔW ranges are worked out a little differently, but read the same way.</p>"""),
        ("sample-size", "Sample size", f"""<p>How many games or buys a number comes from. Bigger is steadier. Every row says its count (&#8220;Buys&#8221; or &#8220;Games&#8221;).</p>
<p>Under {MIN:,} we show no verdict at all. Under about 300, a range is still wide.</p>"""),
        ("core-item", "Core item", f"""<p>A big purchase that defines a build, not a cheap pickup. Here, any item {gold}. Cheap pickups don&#8217;t count.
A player&#8217;s core items are numbered 1st, 2nd and 3rd by when they were bought.</p>
<p>Item grades A to F use the range first, then size (A is {hb.dwp(cut['a_min_dw'])} or more). See <a href="{METHOD_PATH}#core">what counts as a core item</a>.</p>"""),
        ("tier", "Tier", """<p>A group of heroes on the <a href="/tiers/">hero tier list</a>. A hero is &#8220;clearly above average&#8221; or &#8220;clearly below&#8221; only when the whole win rate range is above or below 50%.
Otherwise it is &#8220;about average&#8221;. Order inside a tier is just by win rate, so close neighbours are not really different.</p>"""),
        ("not-sure-yet", "Not sure yet", """<p>The range crosses 0 (or 50%), so the data can&#8217;t say whether the item or hero helps or hurts. It is not a bad score: it just means more games are needed.</p>
<p>It is different from &#8220;Too few games&#8221;, where there is no range to show at all.</p>"""),
    ]


def build_glossary() -> None:
    terms = glossary_terms()
    sections = "".join(f'<section><div class="wrap prose" id="{a}"><h2 class="bone">{e(t)}</h2>{b}</div></section>' for a, t, b in terms)
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">Glossary</h1>
<p>The words on {e(NAME)}, in plain English. Each term has its own link, so you can point someone straight at it.</p></div>
{jump_links([(a, e(t.split(" (")[0])) for a, t, _ in terms])}</div></section>
{sections}"""
    page(GLOSSARY_PATH, f"Glossary: ΔW, win rate, Wilson range and more | {NAME}",
         f"Plain-English meanings of ΔW, win rate, Wilson range, sample size, core item, tier and not sure yet on {NAME}.", body, active="glossary")


DRAFT_ROLES = (("1", "Carry"), ("2", "Mid"), ("3", "Offlane"), ("4", "Support"), ("5", "Hard support"))
DRAFT_CONF = {"solid": "Plenty of games", "fair": "Fair sample", "early": "Early sign"}   # draft.js confidence()
# The empty Counter build page shows the real answer for one lineup, the same one "Load ..." opens.
DRAFT_EXAMPLE = ("Juggernaut", "1", ("Axe", "Lion"))   # hero, role, enemies
# Runs draft.js's own scoring and formatting, so the box can't differ from what the link gives.
DRAFT_TOP_JS = """
const d = require(process.argv[1]), q = JSON.parse(require("fs").readFileSync(0, "utf8"));
const {main, early} = d.splitRows(d.scoreDraft(q.D, q.hero, q.enemies, q.pos));
console.log(JSON.stringify([...main, ...early].slice(0, 3).map(r => ({
  key: r.key, n: r.n, fallback: r.fallback, minute: r.minute > 0 ? Math.round(r.minute) : 0,
  buys: r.n.toLocaleString("en-GB"), up: Math.sign(r.score), score: d.signedTenths(r.score), usual: d.signedTenths(r.base),
  adj: r.adj.filter(a => Math.abs(a.v) >= 3).map(a => ({id: a.id, n: a.n, up: a.v > 0, v: d.signedTenths(a.v)}))}))));
"""


def draft_example(d: dict, roles: dict) -> str:
    """The top three for the example lineup, in the same markup draft.js draws. Empty if the data can't answer it."""
    ids = {h[1]: h[0] for h in d["heroes"]}
    heroes = {h[0]: h for h in d["heroes"]}
    hero, pos, vs = DRAFT_EXAMPLE
    if hero not in ids or any(v not in ids for v in vs):
        return ""
    query = {"D": {**d, "roles": roles}, "hero": ids[hero], "enemies": [ids[v] for v in vs], "pos": pos}
    rows = json.loads(subprocess.run(["node", "-e", DRAFT_TOP_JS, str(SITE / "static" / "draft.js")],
                                     input=json.dumps(query), capture_output=True, text=True, check=True).stdout)
    if not rows:
        return ""
    lis = ""
    for i, r in enumerate(rows, 1):
        name, img = d["items"][r["key"]][0], d["items"][r["key"]][1]
        level = "solid" if r["n"] >= 300 else "fair" if r["n"] >= 100 else "early"   # draft.js confidence()
        chips = "".join(
            f'<span class="ac {"helps" if a["up"] else "hurts"}{" weak" if a["n"] < 100 else ""}">'
            f'<img src="{e(heroes[a["id"]][3])}" alt="{e(heroes[a["id"]][1])}" width="28" height="16" loading="lazy">{a["v"]}</span>'
            for a in r["adj"])
        when = f'<span class="when">bought ~{r["minute"]} min</span>' if r["minute"] else ""
        lis += (f'<li class="rec"><span class="rk">{i}</span><img src="{e(img)}" alt="" width="44" height="32" loading="lazy">'
                f'<div class="rn"><span class="rnm"><b>{e(name)}</b>{when}</span>'
                f'<span class="conf {level}">{DRAFT_CONF[level]} · {r["buys"]} buys{" · all roles" if r["fallback"] else ""}</span></div>'
                f'<div class="rs {"helps" if r["up"] > 0 else "hurts" if r["up"] < 0 else ""}"><b>{r["score"]}</b>'
                f'<span>usually {r["usual"]}</span></div><div class="adj">{chips}</div></li>')
    return (f'<aside class="draft-eg" aria-labelledby="draft-eg-h"><p class="eg-tag">Example from real games</p>'
            f'<h2 id="draft-eg-h">{e(hero)}, Pos {pos} {e(dict(DRAFT_ROLES)[pos])}, against {" and ".join(e(v) for v in vs)}</h2>'
            f'<ol class="recs">{lis}</ol>'
            '<p class="faint">The big number is the win chance the item adds against these enemies, in points. '
            'The hero tags show who pushes it up or down. The bars show how many games back it: '
            'three for plenty, two for a fair sample, one for an early sign.</p></aside>')


def draft_try(d: dict) -> str:
    """One tap to the example lineup with the real numbers: a plain share link, so it fills the picks and nothing else."""
    slugs = {h[1]: h[2] for h in d["heroes"]}
    hero, pos, vs = DRAFT_EXAMPLE
    if hero not in slugs or any(v not in slugs for v in vs):
        return ""
    query = f"hero={slugs[hero]}&pos={pos}&vs={','.join(slugs[v] for v in vs)}"
    return (f'<p class="draft-try" id="try">Just looking? <a href="/draft/?{e(query)}">Load {e(hero)} against '
            f'{" and ".join(e(v) for v in vs)}</a></p>')


def ingame_slim(hero: dict) -> dict:
    """All /draft/'s "Playing now" panel needs: {all|"1".."5": {item: [dW, {state: [buys, dW]}]}}, in points.
    Roles carry only the cells the page can use (100+ buys), to keep the file small."""
    def block(pos: str, floor: int) -> dict:
        out = {}
        for i in hero["positions"].get(pos, {}).get("items", []):
            cells = {c["state"]: [c["n"], c["dw5"]] for c in i.get("context") or [] if c["dw5"] is not None and c["n"] >= floor}
            if i.get("dw5") is not None and (cells or not floor):
                out[i["key"]] = [i["dw5"], cells]
        return out
    return {"all": block("all", 0), **{p: b for p in "12345" if (b := block(p, 100))}}


def build_draft() -> None:
    if not DRAFT.exists():
        print("No draft.json (run src/export_draft.py); skipping the draft page")
        return
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    d = json.loads(DRAFT.read_text(encoding="utf-8"))
    for key, item in d["items"].items():
        item[0] = hb.level_name(key, item[0])
    (OUT / "data" / "draft.json").write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    roles = {}
    if HB and not HB.mock:   # per-role item numbers for the role picker; without them the page falls back to all-role numbers
        data = draft_roles.draft_roles(d, HB.hero)
        roles = data["roles"]
        (OUT / "data" / "draft-roles.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        (OUT / "data" / "ingame").mkdir(exist_ok=True)
        for hero_id in d["hero"]:   # one small file per hero, fetched only when the panel's state switch is used
            hero = HB.hero(hero_id)
            if hero:
                (OUT / "data" / "ingame" / f"{hero_id}.json").write_text(json.dumps(ingame_slim(hero), separators=(",", ":")), encoding="utf-8")
    free = int(cfg["premium"].get("free_draft_uses_per_day", 3))
    role_buttons = "".join(f'<button type="button" data-pos="{p}" aria-pressed="false">Pos {p} {e(n)}</button>' for p, n in DRAFT_ROLES)
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">Counter build</h1>
<p>Pick your hero, your role and up to five enemies. We rank your items by the win chance they add on your hero in that role,
adjusted for each enemy.</p></div>
<noscript><p>Counter build needs JavaScript. Without it, each <a href="/heroes/">hero page</a> has its own build, all items and matchups.</p>
<style>#draft {{ display: none; }}</style></noscript>
<div class="draft-lay"><script>if (location.search) document.currentScript.parentNode.classList.add("loading"); if (["hero", "pos", "vs"].every(k => new URLSearchParams(location.search).get(k))) document.currentScript.parentNode.classList.add("full")</script><div class="draft" id="draft" data-free="{free}" data-founders="{FOUNDERS_PATH if founders_cfg()["enabled"] else "/premium/"}">
<div class="pick"><h3>Your hero</h3><div id="mine" class="chips"></div>
<div class="search" id="mine-box"><label class="sr-only" for="q-mine">Search your hero</label>
<input id="q-mine" type="search" placeholder="Like Sniper" autocomplete="off"><ul id="r-mine"></ul></div>{draft_try(d)}</div>
<div class="pick" id="role-box"><h3>Your role <span class="faint">(needed)</span></h3>
<div class="tool-chips" id="roles" role="group" aria-label="Your role">{role_buttons}</div>
<p class="faint" id="role-note" role="status"></p></div>
<div class="pick"><h3>Enemy heroes <span class="faint" id="ecount">0 of 5</span></h3><div id="enemies" class="chips"></div>
<div class="search" id="enemy-box"><label class="sr-only" for="q-enemy">Add an enemy</label>
<input id="q-enemy" type="search" placeholder="Like Phantom Assassin" autocomplete="off"><ul id="r-enemy"></ul></div></div>
<div class="go-row"><button id="go" class="btn primary" type="button" disabled>Recommend items</button><button id="clear" class="btn line" type="button" hidden>Clear</button><span class="faint" id="quota"></span></div>
<p class="go-row" id="share-row" hidden><button id="share" class="btn line" type="button">Copy link</button><span class="faint" id="share-status" role="status"></span><input id="share-url" type="text" readonly aria-label="Link to this lineup" hidden></p>
<p class="faint draft-from">Numbers come from {d['totals']['buys']:,} core-item buys in {d['totals']['matches']:,} ranked games with a scored buy, a slightly different sample from the rest of the site.</p>
</div>{draft_example(d, roles)}</div>
<div id="out" class="out" aria-live="polite"></div>
<div id="limit" class="premium" hidden><div><h2>That's today's free counter builds</h2>
<p>You get {free} free counter builds a day. {FOUNDER_BADGE} gives unlimited counter builds, your full games report and no ads, ever. {e(price_line())}.</p></div>
{f'<a class="btn" href="{FOUNDERS_PATH}">{e(founder_label())}</a>' if founders_cfg()["enabled"] else '<a class="btn" href="/premium/">See Premium</a>'}</div>
</div></section>{ad('draft-bottom')}
<script src="/assets/usual.js" defer></script><script src="/assets/draft.js" defer></script><script src="/assets/guide.js" defer></script>{GUIDE_CSS}"""
    page("/draft/", f"Dota 2 counter build: what to buy against their team | {NAME}",
         "Put in your Dota 2 hero, your role and the five enemy heroes. Get items ranked by the win chance they add against that lineup, with honest sample sizes.",
         body, active="draft")


TIERS_PATH = "/tiers/"
ATTR_PAGES = [("strength", "Strength"), ("agility", "Agility"), ("intelligence", "Intelligence"), ("universal", "Universal")]
TIER_DEFS = [
    ("above", "Clearly above average", "helps", "The whole 95% range is above 50%."),
    ("avg", "About average", "unsure", "The range includes 50%, so we can't say they win more or less than a coin flip."),
    ("below", "Clearly below average", "hurts", "The whole 95% range is below 50%."),
]
TIER_AVG = 50.0  # every game has one winning team, so the average hero win rate is 50% by construction


def wilson_pct(wins: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson range for a win rate, in percent."""
    if n <= 0:
        return 0.0, 100.0
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - half) * 100, min(1.0, c + half) * 100


def tier_rows() -> list[dict]:
    """One row per hero: games, win rate, 95% range and tier. Tier is from the range against 50%, never the rank:
    'above' only if the whole range is above, 'below' only if all below, 'thin' under MIN games or no data."""
    rows = []
    for h in S["heroes"]:
        if not S["by_hero"].get(h["id"]):
            continue
        n, wr, wins = hero_record(h["id"])
        if wr is None or n < MIN:
            rows.append({"hero": h, "n": n, "wr": wr, "lo": None, "hi": None, "tier": "thin"})
            continue
        lo, hi = wilson_pct(wins, n)
        lo, hi = round(lo, 1), round(hi, 1)
        tier = "above" if lo > TIER_AVG else "below" if hi < TIER_AVG else "avg"
        rows.append({"hero": h, "n": n, "wr": wr, "lo": lo, "hi": hi, "tier": tier})
    return rows


def tier_table(rows: list[dict], start: int, v: str) -> str:
    body = []
    for i, r in enumerate(rows, start):
        h = r["hero"]
        s = {"dw": r["wr"] - TIER_AVG, "lo": r["lo"] - TIER_AVG, "hi": r["hi"] - TIER_AVG}
        body.append(f"""<tr class="{v}" {name_attrs(h['name'])}><td class="col-item"><div class="item"><img src="{e(h['img'])}" alt="" width="44" height="25" loading="lazy"><span><a class="name" href="/heroes/{h['slug']}/"><span class="faint">{i}.</span> {e(h['name'])}</a></span></div></td>
<td class="col-bar">{bar(s, 10.0, v)}</td>
<td class="r col-dw"><span class="dw">{r['wr']:.1f}%</span><br><span class="range">{r['lo']:.1f}% to {r['hi']:.1f}%</span></td>
<td class="r col-n">{r['n']:,}</td></tr>""")
    return ("""<div class="table-wrap games tiers-list"><table><thead><tr><th scope="col">Hero</th><th scope="col" class="col-bar">Win rate against 50% (line = likely range)</th>
<th scope="col" class="r">Win rate (likely range)</th><th scope="col" class="r">Games</th></tr></thead><tbody>"""
            + "".join(body) + "</tbody></table></div>")


WR_NOT_DW = f"These are {gl('win-rate', 'win rates')}, not ΔW."
EDGE_NOT_DW = f"Edges come from {gl('win-rate', 'win rate')}, not ΔW."
TIER_PICKS_ALL = 2   # strongest heroes per role in the answer box on the "All" tier page
TIER_PICKS_SUB = 3   # strongest heroes on a role or attribute page


def quick_answer(title: str, items: list[str], note: str = "", empty: str = "") -> str:
    """The plain-words answer box at the top of the tier, compare and counter pages.
    items are ready-made HTML lines; empty is shown when there are none."""
    body = (f'<ol class="qa-list">{"".join(f"<li>{x}</li>" for x in items)}</ol>' if items
            else f'<p class="qa-empty">{empty}</p>' if empty else "")
    tail = f'<p class="qa-note">{note}</p>' if note else ""
    return f'<div class="qa" role="region" aria-labelledby="qa-h"><h2 class="qa-h" id="qa-h">{title}</h2>{body}{tail}</div>'


def dw_line(lead: str = "") -> str:
    """One line on ΔW plus the link to /how-dw-works/. lead: a sentence saying what the page's numbers are, when they are not ΔW."""
    what = f"{lead} " if lead else ""
    return (f"{what}{gl('delta-w', 'ΔW')} is the buyer team&#8217;s modelled win chance change in the 5 minutes after a buy "
            f"(ΔW +2.0% means 2 points more). It&#8217;s a signal, not proof. <a href=\"{METHOD_PATH}\">How ΔW works</a>")


def tier_picks(rows: list[dict], k: int) -> list[dict]:
    """The k heroes with the highest win rate among those clearly above average. Never filled from
    'about average' or thin heroes: a pick is only named when its whole range is above 50%."""
    return sorted((r for r in rows if r["tier"] == "above"), key=lambda r: (-r["wr"], r["hero"]["name"]))[:k]


def tier_role_picks(rows: list[dict], roles: list[str], k: int = TIER_PICKS_ALL) -> list[tuple[str, list[dict]]]:
    """(role, picks) for each role, in the given role order. A role with no clearly-above hero gets []."""
    return [(role, tier_picks([r for r in rows if role in hero_roles(r["hero"]["id"])], k)) for role in roles]


def tier_pick_line(r: dict, roles: str = "") -> str:
    h = r["hero"]
    tail = f'<span class="qa-roles">{roles}</span>' if roles else ""
    return (f'<a class="name" href="/heroes/{h["slug"]}/">{e(h["name"])}</a> <b class="num">{r["wr"]:.1f}%</b>'
            f' <span class="range">range {r["lo"]:.1f}% to {r["hi"]:.1f}%</span> <span class="qa-n num">{r["n"]:,} games</span>'
            f' <span class="v helps">Clearly above 50%</span>{tail}')


def tier_role_lines(rows: list[dict], roles: list[str]) -> tuple[list[str], list[str]]:
    """Answer lines for the All page: the best and 2nd-best clearly-above hero in each role, one line per hero
    listing the roles it leads (roles overlap, so one hero often tops several). Also returns roles with no clear hero."""
    ranks: dict[str, dict[int, list[str]]] = {}
    by_id, empty = {}, []
    for role, picks in tier_role_picks(rows, roles, TIER_PICKS_ALL):
        if not picks:
            empty.append(role)
        for place, r in enumerate(picks, 1):
            by_id[r["hero"]["id"]] = r
            ranks.setdefault(r["hero"]["id"], {}).setdefault(place, []).append(role)
    lines = []
    for hid in sorted(ranks, key=lambda i: (-by_id[i]["wr"], by_id[i]["hero"]["name"])):
        parts = [f"{'Best' if place == 1 else '2nd best'} for {', '.join(e(x) for x in ranks[hid][place])}" for place in sorted(ranks[hid])]
        lines.append(tier_pick_line(by_id[hid], " · ".join(parts)))
    return lines, empty


def tier_answer(rows: list[dict], kind: str, label: str, roles: list[str]) -> str:
    """Answer box for one tier page. All heroes: the top 2 per role, grouped by hero. A role or attribute page: the top 3."""
    # Nothing on a tier page is a ΔW, so the box says so and links the method page, without the full ΔW definition.
    note = f'Named only when the whole 95% range is above 50%. {WR_NOT_DW} <a href="{METHOD_PATH}">How ΔW works</a>'
    if not kind:
        lines, empty = tier_role_lines(rows, roles)
        if empty and lines:
            note = f"No hero is clearly above average yet for: {', '.join(e(x) for x in empty)}. " + note
        return quick_answer("Strongest picks right now by role", lines, note, "No hero is clearly above average yet.")
    title = f"Strongest {e(label)} picks right now" if kind == "role" else f"Strongest {e(label)} heroes right now"
    return quick_answer(title, [tier_pick_line(r) for r in tier_picks(rows, TIER_PICKS_SUB)], note,
                        "No hero here is clearly above average yet: every range still includes 50%.")


def tier_path(attr: str = "") -> str:
    return f"{TIERS_PATH}{attr}/" if attr else TIERS_PATH


def tier_card_facts(rows: list[dict]) -> dict:
    ranked = sorted((r for r in rows if r["tier"] != "thin"), key=lambda r: -r["wr"])

    def pick(r: dict) -> tuple[str, float]:
        return r["hero"]["name"], r["wr"]
    return {"counts": {t: sum(1 for r in rows if r["tier"] == t) for t in ("above", "avg", "below", "thin")},
            "top": [pick(r) for r in ranked[:3]], "bottom": [pick(r) for r in ranked[-3:]][::-1], "min": MIN}


def tiers_share_image(facts: dict) -> str:
    if not SHARE_IMAGES or not share_card.available(FONTS):
        return ""
    url = TIERS_PATH + "share-card.png"
    scope = f"Patch {S['scope']['patch']} · {S['scope']['rank']} · {site_matches():,} ranked games"
    share_card.cached("tiers", facts, scope, NAME, FONTS, OUT / url.lstrip("/"), CARD_CACHE)
    return url


def build_tiers() -> None:
    """/tiers/ (and one page per attribute): heroes by overall win rate with a 95% Wilson range and games.
    Tiers come from whether the range clears 50%, so heroes that can't be told apart share a tier.
    The attribute filter is plain links to separate pages, so it works without JS."""
    if not MATCHUPS:
        print("No matchups.json (run src/export_matchups.py); skipping the tier list")
        return
    allrows = tier_rows()
    facts = tier_card_facts(allrows)
    c = facts["counts"]
    image = tiers_share_image(facts)
    roles = site_roles([r["hero"] for r in allrows])
    variants = [("", "", "All")] + [("attr", a, lab) for a, lab in ATTR_PAGES] + [("role", r, r) for r in roles]
    for kind, key, label in variants:
        attr = key if kind == "attr" else ""
        role = key if kind == "role" else ""
        rows = [r for r in allrows if (not attr or ATTR.get(r["hero"]["attr"]) == attr) and (not role or role in hero_roles(r["hero"]["id"]))]
        filt = "".join(
            f'<a href="{tier_path(a)}"{CURRENT if a == attr and not role else ""}>{lab}</a>'
            for a, lab in [("", "All heroes")] + [(a, f"{lab} heroes") for a, lab in ATTR_PAGES])
        role_filt = role_nav(role, TIERS_PATH, roles, "All roles") if roles else ""
        attr_nav = f'<nav class="jump" aria-label="Filter by attribute">{filt}</nav>'
        pre = f"{label} " if kind else ""
        fc = {k: sum(1 for r in rows if r["tier"] == k) for k in ("above", "avg", "below", "thin")}
        who = f"{label} heroes" if kind else "Across all heroes"
        ranked = sorted((r for r in rows if r["tier"] != "thin"), key=lambda r: -r["wr"])
        sections, start = [], 1
        for key, title, v, rule in TIER_DEFS:
            part = [r for r in ranked if r["tier"] == key]
            if not part:
                sections.append(f'<section><div class="wrap"><div class="head" id="{key}"><h2>{title} <span class="faint">(0)</span></h2><p>{rule} No hero is here yet.</p></div></div></section>')
                continue
            sections.append(f'<section><div class="wrap"><div class="head" id="{key}"><h2>{title} <span class="faint">({len(part)})</span></h2><p>{rule}</p></div>{tier_table(part, start, v)}</div></section>')
            start += len(part)
        thin = sorted((r for r in rows if r["tier"] == "thin"), key=lambda r: r["hero"]["name"])
        if thin:
            links = "".join(f'<li {name_attrs(r["hero"]["name"])}><a href="/heroes/{r["hero"]["slug"]}/">{e(r["hero"]["name"])}</a>' + (f' <span class="faint">({r["n"]:,} games)</span>' if r["n"] else "") + "</li>" for r in thin)
            sections.append(f'<section><div class="wrap"><div class="head" id="thin"><h2>Not enough games <span class="faint">({len(thin)})</span></h2>'
                            f'<p>Under {MIN} games, or too few to count yet. We show no win rate or verdict for these.</p></div><ul class="plain-list">{links}</ul></div></section>')
        jumps = jump_links([(k, f"{t} ({fc[k]})") for k, t, *_ in TIER_DEFS] + ([("thin", f"Not enough games ({len(thin)})")] if thin else []))
        body = f"""<section><div class="wrap"><div class="head tiers-head"><h1 class="page-title">{pre}Dota 2 hero tier list, patch {e(S['scope']['patch'])}</h1>
{tier_answer(rows, kind, label, roles)}
<p>Heroes ranked by overall win rate in {site_matches():,} ranked games ({e(S['scope']['rank'])}). Each win rate has a 95% likely range.
A hero only moves out of "about average" when the whole range is above or below 50%. What is a {gl("tier", "tier")}? What is a {gl("wilson-range", "Wilson range")}?
{who}: {fc['above']} clearly above, {fc['below']} clearly below, {fc['avg']} about average and {fc['thin']} without {MIN}+ games yet.</p>
<p class="faint">Player skill and the draft are mixed into win rate. Order inside a tier is just by win rate, so close neighbours are not really different.</p>
{attr_nav}{role_filt}
{jumps}
<div class="tools" data-tier-search hidden><label class="tool-search"><span class="sr">Filter heroes</span><input type="search" placeholder="Filter heroes" autocomplete="off"></label>
<span class="faint num" data-count aria-live="polite"></span></div></div></div></section>
{''.join(sections)}"""
        title = f"{pre}Dota 2 hero tier list, patch {S['scope']['patch']} | {NAME}"
        page(f"{TIERS_PATH}role/{role_slug(role)}/" if role else tier_path(attr), title,
             f"Dota 2 {label.lower() + ' ' if kind else ''}heroes ranked by win rate with 95% ranges and games played. Tiers only where the ranges separate. Patch {S['scope']['patch']}, {S['scope']['rank']}.",
             body, active="tiers", image=image,
             image_alt=f"Hero tier list: {c['above']} clearly above average, {c['avg']} about average, {c['below']} clearly below, patch {S['scope']['patch']}")


COMPARE_PATH = "/compare/"
COMPARE_LINKS: dict[str, list[tuple[str, str]]] = {}  # hero id -> (other hero, pair page); filled by build_compare
COMPARE_PAIRS = 40   # pre-built pair pages: the pairs with the most head-to-head games
COMPARE_ITEMS = 3


def compare_facts(h: dict) -> dict | None:
    """Overall win rate with a 95% Wilson range, games and the most-bought core items for one hero.
    None if the matchup file has no row for the hero."""
    n, wr, wins = hero_record(h["id"])
    if wr is None:
        return None
    thin = n < MIN
    lo, hi = (None, None) if thin else tuple(round(x, 1) for x in wilson_pct(wins, n))
    rows = export_core_rows(h["id"]) or order_rows("1", h["id"]) or sort_rows(S["by_hero"].get(h["id"], []))
    items = [{"name": HB.item_name(r["key"]) if HB else S["items"][r["key"]]["name"], "n": r["n"],
              "dw": round(r["dw"], 1), "v": verdict(r)}
             for r in sorted(rows, key=lambda r: -r["n"])[:COMPARE_ITEMS]]
    return {"hero": h, "n": n, "wr": None if thin else wr, "lo": lo, "hi": hi, "items": items}


def compare_h2h(a: dict, b: dict) -> dict | None:
    """a's win rate against b, from a's matchup row. None under MIN games."""
    row = MATCHUPS.get("hero", {}).get(a["id"], {}).get("vs", {}).get(b["id"])
    if not row or row[0] < MIN:
        return None
    n, wr, lo, hi = row
    return {"n": n, "wr": wr, "lo": lo, "hi": hi}


def compare_pairs(heroes: list[dict]) -> list[tuple[dict, dict, int]]:
    """Popular pairs: most head-to-head games first. Each pair once, ordered by slug so the URL is stable."""
    by_id = {h["id"]: h for h in heroes}
    seen: dict[tuple[str, str], int] = {}
    for hid, entry in MATCHUPS.get("hero", {}).items():
        for eid, row in entry.get("vs", {}).items():
            if hid in by_id and eid in by_id and hid != eid and row[0] >= MIN:
                key = tuple(sorted((hid, eid)))
                seen[key] = max(seen.get(key, 0), row[0])
    top = sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))[:COMPARE_PAIRS]
    out = []
    for (x, y), n in top:
        a, b = sorted((by_id[x], by_id[y]), key=lambda h: h["slug"])
        out.append((a, b, n))
    return out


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
        f'<li>{e(i["name"])} <span class="faint">({i["n"]:,} buys, ΔW {hb.dwp(i["dw"])})</span></li>' for i in f["items"]) + "</ul>"


def compare_head(a: dict, b: dict) -> str:
    h = compare_h2h(a, b)
    if not h:
        return f'Fewer than {MIN} games with these two on opposite teams, so we show no matchup.'
    return (f'{e(a["name"])} wins <strong>{h["wr"]:.1f}%</strong> of games with {e(b["name"])} on the other team '
            f'(likely range {h["lo"]:.1f}% to {h["hi"]:.1f}%, {h["n"]:,} games).')


def compare_table(fa: dict, fb: dict) -> str:
    a, b = fa["hero"], fb["hero"]
    la, lb = f'data-l="{e(a["name"])}"', f'data-l="{e(b["name"])}"'
    return f"""<div class="table-wrap pair"><table><thead><tr><th scope="col">Measure</th>
<th scope="col"><a class="name" href="/heroes/{a['slug']}/">{e(a['name'])}</a></th><th scope="col"><a class="name" href="/heroes/{b['slug']}/">{e(b['name'])}</a></th></tr></thead><tbody>
<tr><th scope="row">Win rate (95% range)</th><td {la}>{compare_cell(fa)}</td><td {lb}>{compare_cell(fb)}</td></tr>
<tr><th scope="row">Games</th><td {la} class="num">{fa['n']:,}</td><td {lb} class="num">{fb['n']:,}</td></tr>
<tr><th scope="row">Most-bought core items (all roles)</th><td {la}>{compare_items(fa)}</td><td {lb}>{compare_items(fb)}</td></tr>
<tr><th scope="row">Head to head</th><td colspan="2">{compare_head(a, b)}</td></tr></tbody></table></div>"""


def compare_verdict(fa: dict, fb: dict) -> str:
    a, b = fa["hero"]["name"], fb["hero"]["name"]
    if fa["wr"] is None or fb["wr"] is None:
        return "At least one hero has too few games for a win rate, so there is no verdict."
    if fa["lo"] > fb["hi"]:
        return f"{e(a)}&#8217;s whole range is above {e(b)}&#8217;s: a real difference in overall win rate."
    if fb["lo"] > fa["hi"]:
        return f"{e(b)}&#8217;s whole range is above {e(a)}&#8217;s: a real difference in overall win rate."
    return "The two ranges overlap, so we can&#8217;t say either hero wins more overall."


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


def compare_answer(fa: dict, fb: dict) -> str:
    """Answer box for a pair page: head to head, both win rates with range and games, verdict, then counter build."""
    a, b = fa["hero"], fb["hero"]
    h = compare_h2h(a, b)
    versus = f'<span class="qa-vs">{compare_head(a, b)} {h2h_tag(a, b, h) if h else ""}</span>'
    return quick_answer(f"Who wins more: {e(a['name'])} or {e(b['name'])}?",
                        [versus, compare_side(fa), compare_side(fb)],
                        f'<strong>{compare_verdict(fa, fb)}</strong></p><p class="qa-go">'
                        f'<a class="btn primary" href="/draft/?hero={a["slug"]}&amp;vs={b["slug"]}">Counter build against {e(b["name"])}</a>')


def wide_fold(title: str, inner: str) -> str:
    """A long link list of a compare index: closed on phones, open on wide screens; the links are always in the HTML."""
    return f'<details class="cfold" data-wide-open><summary><h2>{title}</h2></summary>{inner}</details>{OPEN_WIDE}'


def compare_index_answer(pairs: list[tuple[dict, dict, int]]) -> str:
    """Answer box for /compare/: head to head for the most-played pairs (each from the first hero's side)."""
    lines = []
    for a, b, _ in pairs:
        h = compare_h2h(a, b)
        if not h:
            continue
        lines.append(f'<a class="name" href="{compare_path(a, b)}">{e(a["name"])} vs {e(b["name"])}</a>'
                     f' <span>{e(a["name"])} wins</span> <b class="num">{h["wr"]:.1f}%</b>'
                     f' <span class="range">range {h["lo"]:.1f}% to {h["hi"]:.1f}%</span>'
                     f' <span class="qa-n num">{h["n"]:,} games</span> {h2h_tag(a, b, h)}')
        if len(lines) == COMPARE_TOP:
            break
    return quick_answer("Most-played matchups right now", lines,
                        f"Clearly ahead only when the whole 95% range is clear of 50%. {dw_line(WR_NOT_DW)}",
                        f"No pair has {MIN}+ games head to head yet.")


def compare_title(a: str, b: str, patch: str) -> str:
    """A matchup page's <title>: both names whole, then as much of the rest as fits."""
    return fit_title(f"{a} vs {b} Dota 2", ": win rate and items", f", patch {patch}", f" | {NAME}")


def build_compare(heroes: list[dict]) -> list[str]:
    """/compare/ plus pre-built pages for the most-played pairs. The picker needs JS for any other pair;
    without JS the page lists the popular pairs and every hero. Returns the paths built."""
    COMPARE_LINKS.clear()
    if not MATCHUPS:
        print("No matchups.json (run src/export_matchups.py); skipping hero compare")
        return []
    facts = {h["id"]: compare_facts(h) for h in heroes}
    facts = {k: v for k, v in facts.items() if v}
    data = {"min": MIN, "heroes": {}, "h2h": {}}   # aggregates only: no match ids
    for hid, f in facts.items():
        h = f["hero"]
        data["heroes"][hid] = [h["name"], h["slug"], f["n"], f["wr"], f["lo"], f["hi"], [[i["name"], i["n"], i["dw"]] for i in f["items"]]]
        for eid, row in MATCHUPS["hero"].get(hid, {}).get("vs", {}).items():
            if row[0] >= MIN and eid in facts:
                data["h2h"][f"{hid}|{eid}"] = row   # hero's win rate against enemy: [games, win %, low, high]
    (OUT / "assets").mkdir(parents=True, exist_ok=True)
    (OUT / "assets" / "compare-data.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    pairs = [(a, b, n) for a, b, n in compare_pairs(heroes) if a["id"] in facts and b["id"] in facts]
    scope = f"{e(S['scope']['rank'])}, patch {e(S['scope']['patch'])}"
    for a, b, n in pairs:
        fa, fb = facts[a["id"]], facts[b["id"]]
        body = f"""<section><div class="wrap"><div class="head"><p class="crumbs"><a href="{COMPARE_PATH}">Compare heroes</a> / {e(a['name'])} vs {e(b['name'])}</p>
<h1 class="page-title">{e(a['name'])} vs {e(b['name'])}</h1>
{compare_answer(fa, fb)}</div>
{compare_table(fa, fb)}
<p>Win rates are from {site_matches():,} ranked games ({scope}), each with a 95% {gl("wilson-range", "likely range")}. Player skill and the draft are mixed into win rate.
The items below are the most bought, not the best: the ΔW next to each says how it did. {dw_line()}</p>
<p class="faint"><a href="{COMPARE_PATH}">Compare another pair</a> or see the <a href="{TIERS_PATH}">tier list</a>.</p></div></section>"""
        page(compare_path(a, b), compare_title(a["name"], b["name"], S["scope"]["patch"]),
             f"{a['name']} against {b['name']} in Dota 2: win rates with 95% ranges, sample sizes, top core items and head to head. Patch {S['scope']['patch']}.",
             body, active="compare")
        for hero, other in ((a, b), (b, a)):
            COMPARE_LINKS.setdefault(hero["id"], []).append((other["name"], compare_path(a, b)))
    by_name = sorted(facts.values(), key=lambda f: f["hero"]["name"])
    opts = "".join(f'<option value="{f["hero"]["id"]}">{e(f["hero"]["name"])}</option>' for f in by_name)
    plain = "".join(f'<li><a href="{compare_path(a, b)}">{e(a["name"])} vs {e(b["name"])}</a> <span class="faint">({n:,} games head to head)</span></li>' for a, b, n in pairs)
    allh = "".join(f'<li><a href="/heroes/{f["hero"]["slug"]}/">{e(f["hero"]["name"])}</a></li>' for f in by_name)
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">Compare two Dota 2 heroes</h1></div>
<form class="tools" data-compare hidden>
<label class="tool-sort">Hero 1 <select name="a">{opts}</select></label>
<button class="btn line" type="button" data-swap>Swap</button>
<label class="tool-sort">Hero 2 <select name="b">{opts}</select></label>
<button class="btn primary" type="submit">Compare</button></form>
<div data-compare-result role="status" aria-live="polite"></div>
{compare_index_answer(pairs)}
<p>{gl("win-rate", "Win rate")} with a 95% {gl("wilson-range", "likely range")}, games played ({gl("sample-size", "sample size")}), most-bought {gl("core-item", "core items")} and, when we have {MIN}+ games, how one does against the other. Ranked games, {scope}.</p>
{wide_fold("Popular pairs", f'<p class="faint">With JavaScript on, the picker above compares any two heroes. These pages work without it.</p><ul class="plain-list">{plain}</ul>')}
{wide_fold("All heroes", f'<ul class="plain-list">{allh}</ul>')}
</div></section>"""
    page(COMPARE_PATH, f"Compare Dota 2 heroes: win rate, items, matchup, patch {S['scope']['patch']} | {NAME}",
         f"Pick two Dota 2 heroes and compare win rate with 95% ranges, games, top core items and head to head. Patch {S['scope']['patch']}, {S['scope']['rank']}.",
         body, active="compare")
    return [COMPARE_PATH] + [compare_path(a, b) for a, b, _ in pairs]


def counter_scores(enemy_ids: list[str], matchups: dict | None = None, minimum: int | None = None) -> list[dict]:
    """Heroes ranked by how they do against all the picked enemies together (B50).
    Per enemy with MIN+ games: edge = win rate against that enemy minus the hero's overall win rate, with its 95% range.
    Combined = plain average of the edges (and of the range ends) over the enemies that have data.
    A hero needs data on at least half of the picked enemies, or it is skipped. Clearly good only if the whole averaged range is above 0.
    n = games counted (summed over the enemies with data). site.js has the same rule: keep them in step."""
    mu = (matchups if matchups is not None else MATCHUPS).get("hero", {})
    floor = MIN if minimum is None else minimum
    enemies = list(dict.fromkeys(enemy_ids))[:COUNTER_MAX]
    need = (len(enemies) + 1) // 2
    out = []
    for hid, entry in mu.items():
        if hid in enemies or not entry.get("all") or entry["all"][0] < floor:
            continue
        base = entry["all"][1]
        rows = [entry["vs"][eid] for eid in enemies if eid in entry.get("vs", {}) and entry["vs"][eid][0] >= floor]
        if not rows or len(rows) < need:
            continue
        k = len(rows)
        edge, lo, hi = (sum(r[i] for r in rows) / k - base for i in (1, 2, 3))
        out.append({"id": hid, "edge": round(edge, 1), "lo": round(lo, 1), "hi": round(hi, 1), "k": k, "n": sum(r[0] for r in rows),
                    "v": "helps" if lo > 0 else "hurts" if hi < 0 else "unsure"})
    return sorted(out, key=lambda r: (-r["edge"], r["id"]))


COUNTER_TOP = 3  # one-on-one counters in the answer box


def top_counters(matchups: dict | None = None, minimum: int | None = None, k: int = COUNTER_TOP) -> list[dict]:
    """The k clearest one-on-one counters: (hero, enemy) pairs whose whole edge range is above 0, by the
    counter_scores rule with one enemy. Ranked by the low end of the range, so a big edge on few games
    doesn't beat a solid one. Each hero and each enemy is named once."""
    mu = (matchups if matchups is not None else MATCHUPS).get("hero", {})
    found = [dict(r, enemy=eid) for eid in mu for r in counter_scores([eid], matchups, minimum) if r["v"] == "helps"]
    out, used = [], set()
    for r in sorted(found, key=lambda r: (-r["lo"], -r["edge"], r["id"], r["enemy"])):
        if r["id"] in used or r["enemy"] in used:
            continue
        out.append(r)
        used |= {r["id"], r["enemy"]}
        if len(out) == k:
            break
    return out


def counter_line(r: dict, by_id: dict[str, dict]) -> str:
    h, x = by_id[r["id"]], by_id[r["enemy"]]
    return (f'<a class="name" href="{hero_matchups_href(h)}">{e(h["name"])}</a> <span>against {e(x["name"])}:</span>'
            f' <b class="num">{signed(r["edge"])}</b> <span class="range">range {edge(r["lo"])} to {edge(r["hi"])}</span>'
            f' <span class="qa-n num">{r["n"]:,} games</span> <span class="v helps">Clearly good</span>')


def build_counter(heroes: list[dict]) -> list[str]:
    """/counter/: pick up to 5 enemy heroes and see who does best against them together. Reads /assets/compare-data.json
    (aggregates, already shipped for hero compare). Without JS: a plain list linking to each hero's matchup section."""
    if not MATCHUPS:
        print("No matchups.json (run src/export_matchups.py); skipping counter picks")
        return []
    have = [h for h in sorted(heroes, key=lambda h: h["name"]) if h["id"] in MATCHUPS.get("hero", {})]
    scope = f"{e(S['scope']['rank'])}, patch {e(S['scope']['patch'])}"
    opts = '<option value="">None</option>' + "".join(f'<option value="{h["id"]}">{e(h["name"])}</option>' for h in have)
    sels = "".join(f'<label class="tool-sort">Enemy hero {i}<select name="e{i}">{opts}</select></label>' for i in range(1, COUNTER_MAX + 1))
    plain = "".join(f'<li><a href="{hero_matchups_href(h)}">{e(h["name"])}</a></li>' for h in have)
    by_id = {h["id"]: h for h in heroes}
    tops = [r for r in top_counters() if r["id"] in by_id and r["enemy"] in by_id]
    answer = quick_answer("Clearest one-on-one counters right now", [counter_line(r, by_id) for r in tops],
                          f"Edge = how many points more often the hero wins against that enemy than it usually does. "
                          f"Named only with {MIN}+ games and the whole range above 0. {dw_line(EDGE_NOT_DW)}",
                          f"No hero has a clear one-on-one edge with {MIN}+ games yet.")
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">Counter picks</h1>
{answer}
<p>Pick up to {COUNTER_MAX} enemy heroes. We list the heroes that do best against them all together, best first. Ranked games, {scope}.</p></div>
<form class="tools" data-counter hidden>{sels}
<button class="btn primary" type="submit">Find counters</button></form>
<div data-counter-result role="status" aria-live="polite"></div>
<div class="prose"><h2>How we combine them</h2>
<p>For each hero we take its {gl("win-rate", "win rate")} against every enemy you picked, but only where the two have met {MIN}+ times ({gl("sample-size", "sample size")}).
We subtract the hero&#8217;s usual win rate to get its edge against that enemy, then average the edges. The {gl("wilson-range", "likely range")} is averaged the same way.
A hero needs data against at least half of your picks to be listed. It is called &#8220;Clearly good&#8221; only when the whole averaged range is above 0.
Otherwise it says {gl("not-sure-yet", "Not sure yet")}.</p>
<p class="faint">Skill and the rest of the draft are mixed in, so treat it as a hint, not a rule.</p></div>
<h2>Every hero&#8217;s matchups</h2><p class="faint">With JavaScript on, the form above combines your picks. Without it, each link jumps to that hero&#8217;s best and worst matchups.</p>
<ul class="plain-list">{plain}</ul>
</div></section>"""
    page(COUNTER_PATH, f"Dota 2 counter picks: best heroes against your enemy team, patch {S['scope']['patch']} | {NAME}",
         f"Pick up to {COUNTER_MAX} enemy heroes and see which Dota 2 heroes have the best combined matchups against them. 95% ranges, {MIN}+ games, patch {S['scope']['patch']}.", body, active="counter")
    return [COUNTER_PATH]


ICOMPARE_PATH = "/compare-items/"
ICOMPARE_TOP = 10   # pre-built pair pages: every pair among the 10 most-bought items


def icompare_facts(heroes: list[dict]) -> dict[str, dict]:
    """Per item: first core item stats (5-minute window when build data exists, else the old first-item rule),
    its verdict, and the best hero. The best hero follows the site rules: a hero under min games is never named."""
    now = {r["key"]: r for r in items_now()}
    names = {str(h["id"]): h for h in heroes}
    five = {r["key"]: r for r in order_rows("1")}
    pairs = item_pages(heroes, "1") if five else item_pages(heroes)
    out = {}
    for s in S["overall"] + [now[k] for k in EXPORT_ONLY if k in now]:
        key = s["key"]
        if key not in S["items"]:
            continue
        if now:
            if key not in now:
                continue
            row = now[key]
            clear = hb_mod("itempage").clear_heroes(HB, HB.item_file(key) or {}, key, k=None)
            solid = [(names[str(r["hero"])], {"dw": r["dw5"]}) for r in clear if str(r.get("hero")) in names]
        else:
            row = five.get(key, s) if five else s
            solid = [(h, r) for h, r in pairs.get(key, []) if verdict(r) == "helps"]
        best = max(solid, key=lambda p: p[1]["dw"]) if solid else None
        out[key] = {"key": key, "name": S["items"][key]["name"], "row": row, "v": verdict(row),
                    "best": {"name": best[0]["name"], "slug": best[0]["slug"], "dw": round(best[1]["dw"], 1)} if best else None}
    return out


def icompare_path(a: dict, b: dict) -> str:
    return f"{ICOMPARE_PATH}{a['key'].replace('_', '-')}-vs-{b['key'].replace('_', '-')}/"


def icompare_pairs(facts: dict[str, dict], top: int = ICOMPARE_TOP) -> list[tuple[dict, dict]]:
    """Every pair among the most-bought items with enough games. Ordered by key so the URL is stable."""
    keys = sorted((k for k, f in facts.items() if f["v"] != "thin"), key=lambda k: (-facts[k]["row"]["n"], k))[:top]
    return [(facts[x], facts[y]) for x, y in itertools.combinations(sorted(keys), 2)]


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


def icompare_table(fa: dict, fb: dict) -> str:
    def head(f: dict) -> str:
        return f'<a class="name" href="{item_url(f["key"])}">{e(f["name"])}</a>'
    ra, rb = fa["row"], fb["row"]
    return f"""<div class="table-wrap pair"><table><thead><tr><th scope="col">Measure</th><th scope="col">{head(fa)}</th><th scope="col">{head(fb)}</th></tr></thead><tbody>
<tr><th scope="row">Win chance added (ΔW, 95% range)</th><td data-l="{e(fa['name'])}">{icompare_cell(fa)}</td><td data-l="{e(fb['name'])}">{icompare_cell(fb)}</td></tr>
<tr><th scope="row">Verdict</th><td data-l="{e(fa['name'])}">{vtag(fa['v'])}</td><td data-l="{e(fb['name'])}">{vtag(fb['v'])}</td></tr>
<tr><th scope="row">Win rate</th><td data-l="{e(fa['name'])}">{ra['wr']:.1f}%</td><td data-l="{e(fb['name'])}">{rb['wr']:.1f}%</td></tr>
<tr><th scope="row">Buys</th><td data-l="{e(fa['name'])}" class="num">{ra['n']:,}</td><td data-l="{e(fb['name'])}" class="num">{rb['n']:,}</td></tr>
<tr><th scope="row">Best hero</th><td data-l="{e(fa['name'])}">{icompare_best(fa)}</td><td data-l="{e(fb['name'])}">{icompare_best(fb)}</td></tr></tbody></table></div>"""


def icompare_verdict(fa: dict, fb: dict) -> str:
    a, b = fa["name"], fb["name"]
    if fa["v"] == "thin" or fb["v"] == "thin":
        return "At least one item has too few buys for a ΔW range, so there is no verdict."
    ra, rb = fa["row"], fb["row"]
    if ra["lo"] > rb["hi"]:
        return f"{e(a)}&#8217;s whole ΔW range is above {e(b)}&#8217;s: a real difference."
    if rb["lo"] > ra["hi"]:
        return f"{e(b)}&#8217;s whole ΔW range is above {e(a)}&#8217;s: a real difference."
    return "The two ΔW ranges overlap, so we can&#8217;t say either item adds more win chance."


ICOMPARE_BEST = 3  # items in the answer box on /compare-items/


def icompare_top(facts: dict[str, dict], k: int = ICOMPARE_BEST) -> list[dict]:
    """The k items with the highest ΔW among those that clearly help (whole range above 0, enough buys).
    Ranked by ΔW, never by buys: most bought is not best."""
    return sorted((f for f in facts.values() if f["v"] == "helps"), key=lambda f: (-f["row"]["dw"], f["key"]))[:k]


def icompare_side(f: dict, link: bool = False) -> str:
    r = f["row"]
    name = f'<a class="name" href="{item_url(f["key"])}">{e(f["name"])}</a>' if link else f'<span class="qa-lab">{e(f["name"])}</span>'
    if f["v"] == "thin":
        return f'{name} <span class="qa-none">Too few buys for a ΔW range ({r["n"]:,}; we need {MIN}+)</span>'
    return (f'{name} <b class="num">ΔW {hb.dwp(r["dw"])}</b> <span class="range">range {dw_range(r["lo"], r["hi"])}</span>'
            f' <span class="qa-n num">{r["n"]:,} buys</span> {vtag(f["v"])}')


def icompare_answer(fa: dict, fb: dict) -> str:
    return quick_answer(f"Which adds more win chance: {e(fa['name'])} or {e(fb['name'])}?",
                        [icompare_side(fa), icompare_side(fb)], f"<strong>{icompare_verdict(fa, fb)}</strong> {dw_line()}")


def icompare_index_answer(facts: dict[str, dict]) -> str:
    return quick_answer("Items that clearly add the most win chance", [icompare_side(f, True) for f in icompare_top(facts)],
                        f"Ranked by ΔW, not by how often they are bought, across all heroes: the best item for your hero can differ. {dw_line()}",
                        "No item clearly adds win chance yet.")


def build_item_compare(heroes: list[dict]) -> list[str]:
    """/compare-items/ plus pre-built pages for the most-bought pairs; the JS picker handles any pair.
    A sortable /items/ index already exists, so this is the new view. Returns the paths built."""
    facts = icompare_facts(heroes)
    if not facts:
        return []
    data = {"min": MIN, "items": {k: [f["name"], k.replace("_", "-"), f["row"]["n"], round(f["row"]["wr"], 1), round(f["row"]["dw"], 1),
                                       None if f["v"] == "thin" else round(f["row"]["lo"], 2), None if f["v"] == "thin" else round(f["row"]["hi"], 2),
                                       f["v"], f["best"]["name"] if f["best"] else None, f["best"]["dw"] if f["best"] else None]
                                  for k, f in facts.items()}}   # aggregates only: no match ids
    (OUT / "assets").mkdir(parents=True, exist_ok=True)
    (OUT / "assets" / "compare-items-data.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    pairs = icompare_pairs({k: f for k, f in facts.items() if k not in EXPORT_ONLY})  # pair page addresses don't move
    scope = f"{e(S['scope']['rank'])}, patch {e(S['scope']['patch'])}"
    for fa, fb in pairs:
        body = f"""<section><div class="wrap"><div class="head"><p class="crumbs"><a href="{ICOMPARE_PATH}">Compare items</a> / {e(fa['name'])} vs {e(fb['name'])}</p>
<h1 class="page-title">{e(fa['name'])} vs {e(fb['name'])}</h1>
<div class="cmp-top">{icompare_answer(fa, fb)}<div class="cmp-why">
<p>Numbers are for {"every buy, at any time in the game" if items_now() else "the first " + gl("core-item", "core item")}, {scope}, with a 95% {gl("wilson-range", "likely range")}. Terms: {gl("delta-w", "ΔW")}, {gl("win-rate", "win rate")}, {gl("sample-size", "buys")}.</p>
<p class="faint"><a href="{ICOMPARE_PATH}">Compare another pair</a> or see <a href="/items/">every item ranked</a>.</p></div></div></div>
{icompare_table(fa, fb)}</div></section>"""
        page(icompare_path(fa, fb), f"{fa['name']} vs {fb['name']}: win chance added, patch {S['scope']['patch']} | {NAME}",
             f"{fa['name']} against {fb['name']} in Dota 2: ΔW with 95% ranges, win rate, buys and the best hero for each. Patch {S['scope']['patch']}.",
             body, active="items")
    by_name = sorted(facts.values(), key=lambda f: f["name"].lower())
    opts = "".join(f'<option value="{f["key"]}">{e(f["name"])}</option>' for f in by_name)
    plain = "".join(f'<li><a href="{icompare_path(a, b)}">{e(a["name"])} vs {e(b["name"])}</a></li>' for a, b in pairs)
    alli = "".join(f'<li><a href="{item_url(f["key"])}">{e(f["name"])}</a></li>' for f in by_name)
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">Compare two Dota 2 items</h1>
{icompare_index_answer(facts)}
<p>{gl("delta-w", "ΔW")} with a 95% {gl("wilson-range", "likely range")}, {gl("win-rate", "win rate")}, buys and the best hero for each item. A hero needs {MIN}+ buys to be named. Ranked games, {scope}.</p></div>
<form class="tools" data-icompare hidden>
<label class="tool-sort">Item 1 <select name="a">{opts}</select></label>
<label class="tool-sort">Item 2 <select name="b">{opts}</select></label>
<button class="btn primary" type="submit">Compare</button></form>
<div data-icompare-result role="status" aria-live="polite"></div>
{wide_fold("Popular pairs", f'<p class="faint">With JavaScript on, the picker above compares any two items. These pages work without it.</p><ul class="plain-list">{plain}</ul>')}
{wide_fold("All items", f'<ul class="plain-list">{alli}</ul>')}
</div></section>"""
    page(ICOMPARE_PATH, f"Compare Dota 2 items: win chance added, patch {S['scope']['patch']} | {NAME}",
         f"Pick two Dota 2 items and compare ΔW with 95% ranges, win rate, buys and best hero. Patch {S['scope']['patch']}, {S['scope']['rank']}.",
         body, active="items")
    return [ICOMPARE_PATH] + [icompare_path(a, b) for a, b in pairs]


EMBED_W, EMBED_H = 320, 180
EMBED_MAX_BYTES = 15 * 1024
EMBED_CSS = ("*{box-sizing:border-box}html,body{margin:0;height:100%}"
             "body{background:#0C1024;color:#E8ECF8;font:14px/1.35 system-ui,-apple-system,'Segoe UI',Arial,sans-serif;padding:10px 12px;"
             "display:flex;flex-direction:column;justify-content:space-between;overflow:hidden}"
             "h1{font-size:18px;line-height:1.2;margin:0}.wr{font-size:26px;font-weight:700;color:#E8B54A;line-height:1.2;margin:2px 0 0}"
             ".wr small{font-size:14px;font-weight:400;color:#B4BBD6;margin-left:6px}p{margin:0;color:#B4BBD6}"
             "a{display:inline-flex;align-items:center;min-height:44px;color:#E8B54A;font-weight:600;text-decoration:underline}"
             "a:focus-visible{outline:2px solid #E8B54A;outline-offset:2px}")


def embed_facts(h: dict) -> dict | None:
    """Only numbers already on the hero page: win rate, Wilson range, games, top first core item, patch. None without a matchup row."""
    f = compare_facts(h)
    if not f:
        return None
    return {"name": h["name"], "slug": h["slug"], "wr": f["wr"], "lo": f["lo"], "hi": f["hi"], "n": f["n"],
            "item": f["items"][0]["name"] if f["items"] else None, "patch": S["scope"]["patch"]}


def embed_path(slug: str) -> str:
    return f"/embed/hero/{slug}/"


def embed_html(f: dict) -> str:
    """A tiny standalone page for an iframe: no site CSS, JS or fonts, noindex, link back to the hero page."""
    if f["wr"] is None:
        rate = '<div class="wr">Too few games</div>'
    else:
        rate = f'<div class="wr">{f["wr"]:.1f}%<small>win rate, range {f["lo"]:.1f}% to {f["hi"]:.1f}%</small></div>'
    item = f'<p>Top core item: {e(f["item"])}</p>' if f["item"] else ""
    url = f"{BASE}/heroes/{f['slug']}/"
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">'
            f'<title>{e(f["name"])} win rate card | {e(NAME)}</title><style>{EMBED_CSS}</style></head><body>'
            f'<main><h1>{e(f["name"])}</h1>{rate}<p>{f["n"]:,} games, patch {e(f["patch"])}</p>{item}</main>'
            f'<a href="{url}" target="_blank" rel="noopener">via {e(NAME)} · Powered by STRATZ</a></body></html>')


def embed_code(f: dict) -> str:
    """The iframe snippet, as plain text (escape it before putting it in a page)."""
    return (f'<iframe src="{BASE}{embed_path(f["slug"])}" width="{EMBED_W}" height="{EMBED_H}" style="border:0" '
            f'loading="lazy" title="{f["name"]} win rate, via {NAME}"></iframe>')


def embed_block(h: dict) -> str:
    """"Embed this card" section for a hero page: the code in a <pre> (copy button is added by site.js)."""
    f = embed_facts(h)
    if not f:
        return ""
    return (f'<section><div class="wrap" id="embed"><div class="head"><h2>Embed this card</h2>'
            f'<p>Paste this on your own page to show the win rate of {e(h["name"])}. It links back here.</p></div>'
            f'<pre class="embed-code" tabindex="0" aria-label="Embed code"><code id="embed-code">{e(embed_code(f))}</code></pre>'
            f'<p class="more"><a href="{embed_path(h["slug"])}" target="_blank" rel="noopener">Preview the card</a></p></div></section>')


def build_embeds(heroes: list[dict]) -> int:
    """One page per hero at /embed/hero/<slug>/. Not in the sitemap. Returns how many were written."""
    count = 0
    for h in heroes:
        f = embed_facts(h)
        if not f:
            continue
        doc = embed_html(f)
        target = OUT / embed_path(h["slug"]).strip("/") / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(doc, encoding="utf-8")
        count += 1
    return count


def cancel_how() -> str:
    """What the /me/ button really does: functions/api/subscription.ts sets cancel_at_period_end."""
    return (f'To cancel, press Cancel membership on <a href="{ME_PATH}">your profile</a>: no more payments are taken, '
            "and you keep founder features until the end of the month you've paid for.")


def build_premium() -> None:
    p = cfg["premium"]
    free = int(p.get("free_draft_uses_per_day", 3))
    def row(name: str, f: str, pr: str) -> str:
        paid = "Founder" if founders_cfg()["enabled"] else "Premium"   # phones hide the header row
        return f"<tr><td>{name}</td><td class='r' data-l='Free'>{f}</td><td class='r' data-l='{paid}'>{pr}</td></tr>"

    yes, no = '<span class="v helps">Yes</span>', '<span class="dash">–</span>'
    f = founders_cfg()
    on = f["enabled"]
    tail = " Founders keep every Premium feature at the founder price." if on else " Coming soon: no payments are taken yet."
    live = go_premium.live_features(SITE / "static")
    feature_rows = "\n".join(
        row(f'{e(name)} {go_premium.state(fid in live)}<span class="pl-ex">{e(ex)}'
            + (f' <a href="{go_premium.PATH}#{anchor}">See an example</a>' if on else "") + '</span>', e(free), e(founder))
        for fid, name, ex, free, founder, anchor in go_premium.FEATURES)
    # the founder features, easy to find: a left rail on desktop, pills on phones, each linking to its section on /go-premium/
    fnav = go_premium.feature_nav(live, base=go_premium.PATH, foot=f'<a href="{go_premium.PATH}">See all three up close</a>') if on else ""
    body = f"""<section><div class="wrap"><div class="head"><h1 class="page-title">{"Free vs Founder" if on else "Premium"}</h1>
<p>{e(p['pitch'])} {e(price_line())}.{tail}</p></div>
<div class="pl-body{" pl-nav" if fnav else ""}">{fnav}<div class="pl-main">
<div class="table-wrap plans-wrap"><table class="plans"><thead><tr><th scope="col">What you get</th><th scope="col" class="r">Free</th><th scope="col" class="r">{FOUNDER_BADGE if on else "Premium"}</th></tr></thead><tbody>
{row("Hero, item, tier and compare pages", yes, yes)}
{row("Item timings: win chance by the minute you buy it", yes, yes)}
{row("Counter picks", yes, yes)}
{row("Counter build: what to buy against these enemies", f"{free} a day", "Unlimited")}
{row("Your games report: your own buys scored by ΔW", "1 game", "Up to 20 games + summary")}
{feature_rows}
{row("Ads", "None yet", "None, ever")}
{row(f"Price locked at {e(f['price'])}", no, yes)}
</tbody></table></div>
<div class="premium gap"><div><h2>What about Premium?</h2><p>Premium comes later at {e(p['price'])}. Some things that are free today, like item timings and counter picks, may move into it. Founders keep them.</p></div>
{f'<a class="btn primary" href="{FOUNDERS_PATH}">{e(founder_label())}</a>' if on else '<button class="btn" type="button" disabled>Coming soon</button>'}</div>
{f'<p class="faint">{cancel_how()}</p>' if on else ''}
</div></div></div></section>"""
    page("/premium/", f"{'Free vs Founder' if on else 'Premium'}: what you get | {NAME}",
         f"What's free on {NAME} and what founders get: unlimited counter builds and your full games report. {price_line()}.", body, active="premium",
         body_class="pg-wide")


FOUNDERS_PATH = "/founders/"


def founders_cfg() -> dict:
    f = cfg.get("founders") or {}
    return {"enabled": bool(f.get("enabled")), "price": f.get("price", "£2/mo"), "limit": int(f.get("limit", 50)),
            "url": (f.get("payment_url") or "").strip(), "manage": (f.get("manage_url") or "").strip(),
            "pk": publishable_key(f)}


def publishable_key(f: dict) -> str:
    """Stripe's publishable key (pk_...) for the on-site payment form; empty = the payment link only.
    DOTAWPA_STRIPE_PK overrides it (test mode locally). Anything else is refused: it would be printed on the page."""
    key = (os.environ.get("DOTAWPA_STRIPE_PK") or f.get("publishable_key") or "").strip()
    if key and not key.startswith("pk_"):
        raise ValueError("founders.publishable_key must be a Stripe publishable key (pk_...), never a secret key")
    return key


PAY_SCRIPT = '<script src="/assets/founders.js" defer></script>'


def pay_panel() -> str:
    """The checkout panel static/founders.js opens from a founder button. Nothing without a publishable key."""
    f = founders_cfg()
    if not (f["enabled"] and f["url"] and f["pk"]):
        return ""
    return f"""<div class="pay" data-pay data-pk="{e(f['pk'])}" hidden>
<div class="pay-shade" data-pay-shade></div>
<div class="pay-sheet" role="dialog" aria-modal="true" aria-labelledby="pay-title">
<div class="pay-head"><div><h2 id="pay-title">{e(NAME)} Founder</h2><p>{e(f['price'])}, monthly. Cancel any time on your profile.</p></div>
<button class="btn line" type="button" data-pay-close>Close</button></div>
<p class="pay-status" role="status" data-pay-status></p>
<div data-pay-form></div>
<p><a class="btn line" data-pay-fallback href="{e(f['url'])}" rel="noopener" hidden>Pay on Stripe's page instead</a></p>
<p><a class="btn primary" data-pay-done href="{ME_PATH}" hidden>See your profile</a></p>
<p class="faint">Card details go straight to Stripe. We never see them.</p>
</div>
</div>"""


def founder_label() -> str:
    f = founders_cfg()
    return f"Founder: {f['price']}, first {f['limit']}"


def founder_cta(where: str) -> str:
    """The pay button. With no payment_url yet it's a disabled 'opens soon' button, never a dead link.
    data-founder-link lets site.js / me.js add the signed-in Steam ID (client_reference_id) so payments match accounts.
    Until then href is the sign-in step, so a middle click or a page without JS never pays without an account."""
    f = founders_cfg()
    if f["url"]:
        return (f'<a class="btn primary" href="{ME_PATH}?founder=signin" data-founder-url="{e(f["url"])}" rel="noopener" data-founder-link data-where="{where}">'
                f'Become a founder: {e(f["price"])}</a>')
    return '<button class="btn primary" type="button" disabled>Payment opens in a few days</button>'


def build_founders() -> None:
    f = founders_cfg()
    panel = pay_panel()
    if panel:
        manage = f' Already a founder? <a href="{ME_PATH}">Manage or cancel on your profile</a>.'
        how = "The payment form opens right here, and your Steam ID goes with it for exactly that."
    else:
        manage = (f' Already a founder? <a href="{e(f['manage'])}" rel="noopener">Manage or cancel your plan</a>.'
                  if f["manage"] else "")
        how = "When you're signed in, the pay button passes your Steam ID to the payment page for exactly that."
    live = go_premium.live_features(SITE / "static")
    gets = "".join(
        f'<li><b>{e(name)}</b> {go_premium.state(fid in live)}<span>{e(ex)} Free: {e(free.lower())}. Founders: {e(founder[0].lower() + founder[1:])}.</span></li>'
        for fid, name, ex, free, founder, _a in go_premium.FEATURES)
    body = f"""<section><div class="wrap fd"><div class="head"><h1 class="page-title">Become a founder</h1>
<p class="lede">{e(price_line())}. It's early: {e(NAME)} is new, and founders keep it going while we build.</p></div>
<div class="premium fd-cta"><div><h2>{e(founder_label())}</h2><p>Monthly. Cancel any time.</p></div>{founder_cta("founders")}</div>
<h2>What founders get</h2>
<ul class="fd-gets">
<li><b>Your games report</b> {go_premium.state(True)}<span>Your item buys in up to 20 of your latest analysed ranked games, scored by ΔW against the heroes you faced. <a href="{ME_PATH}">On your profile</a>.</span></li>
{gets}
<li><b>Unlimited counter builds</b> {go_premium.state(True)}<span>Free accounts get 3 a day.</span></li>
<li><b>No ads</b><span>Ever, on any page.</span></li>
<li><b>The price locked</b><span>At {e(f['price'])} for as long as you stay, even when Premium costs more. Everything Premium gets arrives at your price. Item timings and counter picks are free for everyone today.</span></li>
</ul>
<h2>What's ready now?</h2>
<p>The hero, item and draft pages are live and free. Your games report is on your profile: free accounts see one game, founders see all of them
and the summary. Cancel any time.</p>
<p>Sign in with Steam first (<a href="{ME_PATH}">your profile</a>) so we can link your founder plan to your account.
{how}</p>
<p class="faint">See <a href="/premium/">what Premium includes</a> and <a href="{go_premium.PATH}">the founder features up close</a>.{manage}</p>
</div></section>{panel}"""
    page(FOUNDERS_PATH, f"Become a founder: {f['price']}, first {f['limit']} | {NAME}",
         f"Back {NAME} early: {f['price']} for the first {f['limit']} founders. Your games report, no ads, price locked.",
         body, active="founders", extra_head=PAY_SCRIPT if panel else "")


def build_go_premium() -> None:
    """/go-premium/: the 3 founder features with example previews (site/go_premium.py) and the founder button."""
    f = founders_cfg()
    panel = pay_panel()
    if panel:   # the same "already a founder" line as /founders/
        manage = f' Already a founder? <a href="{ME_PATH}">Manage or cancel on your profile</a>.'
    else:
        manage = f' Already a founder? <a href="{e(f["manage"])}" rel="noopener">Manage or cancel your plan</a>.' if f["manage"] else ""
    body = go_premium.body(live=go_premium.live_features(SITE / "static"), cta=founder_cta("go-premium"), price_line=price_line(),
                           me_path=ME_PATH, draft_path="/draft/", founders_path=FOUNDERS_PATH,
                           free_drafts=int(cfg["premium"].get("free_draft_uses_per_day", 3)), manage=f"{manage} {cancel_how()}")
    page(go_premium.PATH, f"Go premium: your games graded | {NAME}",
         f"What {NAME} founders get: a grade for every game, a hero pool coach and builds inside Dota 2. {price_line()}.",
         body + panel, active="premium", extra_head=go_premium.CSS + (PAY_SCRIPT if panel else ""), body_class="pg-wide")


def _founders_foot() -> str:
    return f' · <a href="{FOUNDERS_PATH}">Founders</a>' if founders_cfg()["enabled"] else ""


ME_PATH = "/me/"
STEAM_SVG = ('<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M12 2a10 10 0 0 0-9.96 '
             '9.04l5.35 2.21a2.8 2.8 0 0 1 1.6-.5l2.39-3.46v-.05a3.78 3.78 0 1 1 3.78 3.78h-.09l-3.4 2.43a2.83 2.83 0 0 1-5.62.48L2.3 '
             '14.4A10 10 0 1 0 12 2Zm-4.23 15.18-1.23-.5a2.12 2.12 0 1 0 1.16-2.9l1.27.52a1.56 1.56 0 1 1-1.2 2.88Zm9.5-7.4a2.52 2.52 0 '
             '1 0-2.52 2.52 2.52 2.52 0 0 0 2.52-2.52Zm-4.4 0a1.89 1.89 0 1 1 1.88 1.89 1.89 1.89 0 0 1-1.88-1.89Z"/></svg>')


def founder_box() -> str:
    if not founders_cfg()["enabled"]:
        return ""
    return (f'<div class="premium gap"><div><h2>{e(founder_label())}</h2><p>Your full games report, unlimited counter builds, no ads, and the price '
            f'locked. {e(price_line())}. <a href="{FOUNDERS_PATH}">What founders get</a></p></div>{founder_cta("me")}</div>')


def _manage_link() -> str:
    """Founders' 'Manage or cancel' link on /me/ (Stripe customer portal). me.js unhides it for premium users."""
    m = founders_cfg()["manage"]
    return f' <a class="faint" data-me-manage href="{e(m)}" rel="noopener" hidden>Manage or cancel your plan</a>' if m else ""


def membership_block() -> str:
    """Founders' next payment date, cancel and undo on /me/. me.js fills it from /api/subscription and leaves it
    hidden when there's nothing to show (no Stripe key yet: the portal link above still cancels)."""
    if not founders_cfg()["enabled"]:
        return ""
    return """<div class="me-sub" data-me-sub hidden>
<p data-me-sub-text role="status"></p>
<button class="btn line" type="button" data-me-cancel hidden>Cancel membership</button>
<button class="btn primary" type="button" data-me-resume hidden>Keep my membership</button>
<div class="me-confirm" data-me-confirm role="group" aria-labelledby="me-confirm-title" hidden>
<h3 id="me-confirm-title">Cancel your membership?</h3>
<p data-me-confirm-text></p>
<div><button class="btn primary" type="button" data-me-confirm-no>Keep it</button>
<button class="btn line" type="button" data-me-confirm-yes>Yes, cancel</button></div>
</div>
</div>"""


def price_line() -> str:
    """The one price wording used everywhere: 'Founders £2/mo now (first 50), Premium later £3–5'."""
    later = f"Premium later {cfg['premium']['price']}"
    f = founders_cfg()
    return f"Founders {f['price']} now (first {f['limit']}), {later}" if f["enabled"] else later


PATCH_WINDOW = ROOT / "config" / "patch_window.json"
ITEM_ROLES = ROOT / "config" / "item_roles.json"


def build_report_data() -> bool:
    """/data/report.json for the "your games" report (site/report_data.py). Needs draft.json and the 7.42a constants."""
    if not (DRAFT.exists() and HB):
        print("No draft.json or 7.42a constants; /me/ builds without the games report data")
        return False
    window = json.loads(PATCH_WINDOW.read_text(encoding="utf-8"))
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    positions = {h: (HB.hero(h) or {}).get("positions") or {} for h in draft["hero"]}
    data = report_data.report_data(draft, HB.const,
                                   (BUILD or {}).get("curves") or {}, window["min_start_time"],
                                   json.loads(ITEM_ROLES.read_text(encoding="utf-8"))["roles"], positions)
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "data" / "report.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return True


GUIDES: dict[str, set[str]] = {}  # hero id -> positions with a /data/builds/ file (build_guides): the hero page button


def build_guides() -> int:
    """/data/builds/<hero id>.json for GET /api/build, the in-game guide download (site/guide_data.py)."""
    if not HB:
        print("No 7.42a stats; no Dota 2 guide downloads")
        return 0
    draft = json.loads(DRAFT.read_text(encoding="utf-8")) if DRAFT.exists() else {}
    raw = json.loads((HB.folder / "constants.json").read_text(encoding="utf-8"))  # HB.const has the site's slugs
    (OUT / "data" / "builds").mkdir(parents=True, exist_ok=True)
    for hid in raw.get("heroes") or {}:
        hero = HB.hero(hid)
        data = guide_data.guide_data(hid, hero, raw, draft, HB.meta) if hero else None
        if data:
            (OUT / "data" / "builds" / f"{hid}.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
            GUIDES[hid] = set(data["positions"])
    return len(GUIDES)


def report_block() -> str:
    """The "your games" report on /me/. report.js fills it from /api/games, which decides what a free plan gets."""
    f = founders_cfg()
    cta = founder_cta("report") if f["enabled"] else '<a class="btn" href="/premium/">See Premium</a>'
    price = f'<p class="rg-price">{e(price_line())}.</p>' if f["enabled"] else ""
    patch = e(S["scope"]["patch"])
    return f"""<div class="report" data-report data-min-item="{report_data.MIN_ITEM_BUYS}" data-min-hero="{report_data.MIN_HERO_BUYS}">
<div class="head gap"><h2>Your games report</h2>
<p class="faint">Your item buys in up to 20 of your latest analysed ranked All Pick games on patch {patch}, next to what the data links those items to against the same enemy heroes.</p></div>
<p class="muted" data-report-status role="status"></p>
<p class="rg-key" data-report-key hidden><b>Reading ΔW:</b> how much win chance moved in the 5 minutes after a buy, in other players' games on your hero against the same enemies. <b class="num">+2.0%</b> means about 2 points more. A link, not proof.</p>
<div data-report-games></div>
<div data-report-summary hidden></div>
<div class="rg-locked" data-report-locked hidden>
<div class="premium"><div>{FOUNDER_BADGE}<h3 data-report-locked-title>The full report is for founders</h3>
<ul class="rg-gets">
<li><b>Every game graded:</b> up to 20 of your latest games, each with a grade, takeaways, a buy timeline and a share card.</li>
<li><b>Season card:</b> your average grade and how many buys came late, across those games.</li>
<li><b>Patterns:</b> your strongest buys, the swaps that keep coming up and your timings.</li>
<li><b>Hero pool coach:</b> which heroes and roles to keep and which builds to fix, from up to 200 games this patch.</li>
</ul>
{price}</div>{cta}</div>
</div>
<div class="hpc" data-pool hidden></div>
<details class="yb-wrap xp" data-report-builds hidden><summary>Your builds vs ΔW <span class="faint" data-report-builds-n></span></summary><div data-report-builds-body></div></details>
<div class="rg-note faint" data-report-note hidden>
<p><strong>How to read this.</strong> ΔW is how much the buyer's win chance moved in the 5 minutes after buying an item, averaged over other players' games on your hero, then adjusted for each enemy hero. It is not what happened in your game, and it is not proof an item caused anything: skill, farm and the state of the game still mix in. A swap is only suggested between items bought for a similar job, at a similar price, that players on your hero usually buy around that minute. Check it still fits your build.</p>
<p>The numbers come from ranked games at {e(S['scope']['rank'])}. An item is compared only with {report_data.MIN_ITEM_BUYS:,}+ buys overall and {report_data.MIN_HERO_BUYS}+ on your hero; under {report_data.SMALL_HERO_BUYS} on your hero is marked "smaller sample". STRATZ doesn't report the items new in 7.42, so those don't show up. See <a href="{METHOD_PATH}">How ΔW works</a>.</p>
</div>
</div>"""


def me_example() -> str:
    """Signed-out /me/: what the games report looks like, so a visitor can see what signing in gets them.
    The same made-up season strip and game card as /go-premium/, each tagged as made up. Only while the report is live."""
    if not GAMES_REPORT_LIVE:
        return ""
    return f"""<div class="me-eg" role="region" aria-labelledby="me-eg-h"><h2 id="me-eg-h">Example report: what you get when you sign in</h2>
<div class="me-eg-row">{go_premium.card_preview()}{go_premium.season_strip()}</div>
<p class="me-eg-how">Your latest ranked games, each graded A to F on item choices, with up to 3 plain lines: an item bought past its best time, a swap the data prefers against
those enemies, and your strongest buy. Free: your latest game. {"Founders" if founders_cfg()["enabled"] else "Premium"}: every game, plus a season card.</p></div>"""


def build_me() -> None:
    """The profile page. The HTML is static; site/static/me.js fills it in from /api/me and /api/friends
    (Cloudflare Pages Functions in functions/)."""
    intro = ("Sign in with Steam to get your latest ranked games graded on your item choices, and to see which of your "
             f"Steam friends use {e(NAME)}." if GAMES_REPORT_LIVE else
             f"Sign in with Steam to see your own item buys next to the ΔW numbers, and which of your Steam friends use {e(NAME)}.")
    body = f"""<section><div class="wrap me">
<div class="head"><h1 class="page-title">Your profile</h1>
<p data-me-intro>{intro}</p></div>
<p class="me-note" role="alert" data-me-error hidden></p>
<div class="me-panel" data-me-state="loading"><p class="muted">Checking if you're signed in… your report or the sign-in button appears here.</p></div>
<noscript><p class="muted">Turn on JavaScript to sign in.</p><style>[data-me-state="loading"] {{ display: none; }}</style></noscript>
<div class="me-panel" data-me-state="out" hidden>
<div class="me-signin">
<a class="btn primary me-steam" href="/auth/steam/login">{STEAM_SVG}<span>Sign in with Steam</span></a>
<button class="btn line" type="button" disabled>Discord: coming soon</button>
</div>
<p class="faint">Steam only tells us your Steam ID, name and avatar. We never see your password or email.</p>
{me_example()}
{founder_box()}
</div>
<div class="me-panel" data-me-state="in" hidden>
<div class="me-card">
<img class="me-avatar" data-me-avatar src="data:," alt="" width="84" height="84">
<div class="me-who"><h2 data-me-name>Player</h2>
<p><span class="me-plan" data-me-plan>Free plan</span> <a class="faint" data-me-steam href="https://steamcommunity.com/" rel="noopener">Steam profile</a>{_manage_link()}</p></div>
<form method="post" action="/auth/logout"><button class="btn line" type="submit">Sign out</button></form>
</div>
{membership_block()}
{report_block()}
<div class="head gap"><h2>Friends on {e(NAME)}</h2><p>Your Steam friends who have also signed in here.</p></div>
<ul class="me-friends" data-me-friends aria-live="polite"></ul>
<p class="me-empty muted" data-me-friends-empty hidden></p>
</div>
</div></section>{pay_panel()}"""
    page(ME_PATH, f"Your profile | {NAME}", f"Sign in to {NAME} with Steam to see your own item buys scored by ΔW.", body,
         active="me", extra_head='<meta name="robots" content="noindex"><script src="/assets/draft.js" defer></script>'
                                 '<script src="/assets/usual.js" defer></script><script src="/assets/report.js" defer></script>'
                                 '<script src="/assets/reportcard.js" defer></script>'
                                 '<script src="/assets/heropool.js" defer></script>'
                                 '<link rel="stylesheet" href="/assets/reportcard.css"><link rel="stylesheet" href="/assets/heropool.css">'
                                 + ('<link rel="stylesheet" href="/assets/gopremium.css">' if GAMES_REPORT_LIVE else "") +
                                 '<script src="/assets/me.js" defer></script>'
                                 + (PAY_SCRIPT if pay_panel() else ""))


def payments_privacy() -> str:
    f = founders_cfg()
    if not f["enabled"]:
        return ""
    onsite = (" The payment form on our pages is Stripe's: when you open it we load Stripe's script, and Stripe may set "
              "cookies to take the payment and prevent fraud." if f["pk"] else "")
    return f"""<h2>Founder payments</h2>
<p>Payments are handled by Stripe and Link, who are the seller and send your receipts. Your card details go straight to them; we never
see or store them. We pass Stripe your Steam ID so the payment is linked to your account, and keep the payment customer reference
so your plan can be matched, shown and cancelled.{onsite}</p>
"""


def build_privacy() -> None:
    """/privacy/: plain UK GDPR basics. Keep it in step with functions/ (what sign-in stores) and the analytics setup."""
    mail = (cfg.get("contact_email") or "").strip()
    contact = (f'Email <!--email_off--><a href="mailto:{e(mail)}">{e(mail)}</a><!--/email_off-->.' if mail
               else 'Open an issue at <a href="https://github.com/Jamesus717/BortyDota/issues">github.com/Jamesus717/BortyDota</a> (for anything private, use the repo\'s security page).')
    analytics = ("We use Cloudflare Web Analytics to count page views. It sets no cookies, doesn't track you across sites "
                 "and doesn't store your IP address. We see totals only: pages, countries, browsers and referring sites."
                 if CF_TOKEN else "We may add Cloudflare Web Analytics to count page views. It sets no cookies, doesn't track you "
                 "across sites and doesn't store your IP address. This page will say so when it's on.")
    body = f"""<section><div class="wrap prose"><div class="head"><h1 class="page-title">Privacy</h1>
<p>What {e(NAME)} stores about you, and why. Last updated {TODAY}.</p></div>
<h2>Using the site without signing in</h2>
<p>You can read every page without an account. We don't use advertising or tracking cookies.</p>
<p>Your browser keeps a few settings on your own device (localStorage): light or dark theme, which table view you picked,
how many free counter builds you've used today and the heroes in your last one, and whether "Keep screen on" is switched on. For each Steam account it also keeps when you saw your games report
and when the newest game it showed started, for this visit and the one before.</p>
<p>Only one of these values is sent to us: the start time of the newest game you were shown on your visit before, to count your new games. The rest stays in your browser.
We don't save what is sent in our database. It is part of the web address, so our host's request logs may hold it. Clear your site data to remove what your browser keeps.</p>
<h2>Analytics</h2>
<p>{analytics}</p>
<h2>Signing in with Steam</h2>
<p>Sign-in uses Steam's own login page. We never see your Steam password. Steam tells us your public Steam ID, and we fetch your
public display name and avatar from Steam. We store:</p>
<ul>
<li>your Steam ID (a public number, SteamID64)</li>
<li>your Steam display name and avatar link</li>
<li>your plan (free or Premium), and for founders the payment customer reference</li>
<li>when you first signed in and when you were last seen</li>
</ul>
<p>To show which friends also use {e(NAME)}, we ask Steam for your friends list when you open your profile. We don't store the list;
we only match it against people who have signed in. A private friends list just shows nothing.</p>
<p>A sign-in cookie (<code>wpa_session</code>) keeps you signed in for 30 days, plus a small flag cookie so pages know to show your name.
Both are needed for sign-in to work, and signing out deletes them.</p>
{payments_privacy()}<h2>Your games report</h2>
<p>When you're signed in and open your profile, we ask STRATZ (a public Dota 2 stats service) for your recent ranked games, sending it your
account number. We keep a copy with your Steam ID so the page doesn't have to ask again every visit: for each game its match number, date,
length, result, your hero, role, kills, deaths, assists and item buys, and the enemy heroes. We don't keep other players' names or IDs.
We fetch it at most every few hours. The copy is replaced as you play, and deleted if it goes 30 days without a refresh. Only you can see your report. If your match data
isn't public in Dota 2, we get nothing.</p>
<p>Premium members: we keep the games we fetch for your report (this patch, at most 200) so your hero pool grows; they're deleted after 30 days without a visit.</p>
<h2>Why we can use it (UK GDPR)</h2>
<p>We use your Steam ID and profile to run the account you asked for (contract), and the analytics totals to keep the site working
and improve it (legitimate interests). We don't sell your data or share it with advertisers.</p>
<h2>Where it's kept</h2>
<p>Accounts live in a Cloudflare D1 database and the site runs on Cloudflare Pages. Cloudflare may process data outside the UK
under its standard data protection terms. Match stats come from public Dota 2 data via STRATZ and OpenDota and contain no account data from this site.</p>
<h2>How long</h2>
<p>We keep your account until you ask us to delete it. Analytics totals are kept by Cloudflare for its standard retention period.</p>
<h2>Your rights</h2>
<p>You can ask to see, correct or delete what we hold about you, or object to how we use it. We'll reply within one month.
If you're unhappy with the answer you can complain to the Information Commissioner's Office (<a href="https://ico.org.uk/" rel="noopener">ico.org.uk</a>).</p>
<h2>Contact</h2>
<p>{contact}</p>
</div></section>"""
    page(PRIVACY_PATH, f"Privacy | {NAME}", f"What {NAME} stores when you sign in with Steam, our cookieless analytics, and your UK GDPR rights.", body)


def build_extras(paths: list[str]) -> None:
    urls = "".join(f"<url><loc>{BASE}{p}</loc><lastmod>{S.get("generated", TODAY)[:10]}</lastmod></url>" for p in paths)
    (OUT / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n", encoding="utf-8")
    (OUT / "_headers").write_text(
        "/assets/*\n  Cache-Control: public, max-age=31536000, immutable\n/embed/*\n  X-Robots-Tag: noindex\n/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n",
        encoding="utf-8")
    # Which requests run Functions. functions/_middleware.ts makes Pages default to every path; the redirect only
    # needs the pages, so cache-forever assets skip it (fewer Function invocations on the free plan).
    (OUT / "_routes.json").write_text(
        json.dumps({"version": 1, "include": ["/*"], "exclude": ["/assets/*", "/favicon.svg", "/favicon.ico", "/site.webmanifest"]}), encoding="utf-8")
    (OUT / "site.webmanifest").write_text(web_manifest(), encoding="utf-8")
    (OUT / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><rect width="40" height="40" rx="9" fill="#000"/>'
        '<path d="M20 7 L34 32 H6 Z" fill="#E8B54A"/><path d="M4 30 L15 22 L21 25 L36 10" fill="none" stroke="#000" '
        'stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        encoding="utf-8")
    share_card.render_ico(OUT / "favicon.ico")
    page("/404.html", f"Page not found | {NAME}", "This page doesn't exist.",
         '<section><div class="wrap"><div class="head"><h1 class="page-title">That page doesn\'t exist</h1>'
         '<p class="muted">Search for the hero or item you wanted, or try the <a href="/heroes/">hero list</a> or the <a href="/">home page</a>.</p></div>'
         f'{home_search("nf", "Search heroes and items")}</div></section>')


ITEM_TIER_LIST_PATH = "/tier-list/"
TIER_MAKER_PATH = "/tier-list/make/"
ITEM_TIER_S = 2.0   # S: clearly helps and adds 2+ points of win chance
ITEM_TIER_A = 1.2   # A: clearly helps and adds 1.2+
ITEM_TIERS = (
    ("S", "Clearly helps, adds 2%+ win chance"),
    ("A", f"Clearly helps, adds {ITEM_TIER_A:g}% to 2%"),
    ("B", f"Clearly helps, under {ITEM_TIER_A:g}%"),
    ("C", "Not sure yet: could help or hurt"),
    ("D", "Clearly hurts"),
)


def item_tier(r: dict) -> str:
    """S/A/B/C/D from the 7.42a 5-minute ΔW and its likely range; "?" under the sample floor."""
    v = hb.verdict(dict(r, n=r.get("buys") or r.get("n") or 0))
    if v == "thin" or r.get("dw5") is None:
        return "?"
    if v == "hurts":
        return "D"
    if v == "unsure":
        return "C"
    return "S" if r["dw5"] >= ITEM_TIER_S else "A" if r["dw5"] >= ITEM_TIER_A else "B"


def item_tier_rows() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {t: [] for t in "SABCD?"}
    for r in (HB.index.get("items") or []) if HB else []:
        if r.get("dw5") is not None:
            out[item_tier(r)].append(r)
    for t in out:
        out[t].sort(key=lambda r: -r["dw5"])
    return out


def tier_item_name(key: str) -> str:
    """Item name, with the level when several items share one name (Dagon, Dagon 2 ... Dagon 5)."""
    name = HB.item_name(key)
    m = re.search(r"_(\d+)$", key)
    shared = sum(1 for it in HB.const["items"].values() if it.get("name") == name) > 1
    if shared and not re.search(r"\d", name):
        return f"{name} {m.group(1) if m else 1}"
    return name


def tier_tile(r: dict, pages: set[str]) -> str:
    key, name = r["key"], tier_item_name(r["key"])
    img = HB.item(key).get("img", "")
    pic = f'<img src="{e(img)}" alt="" width="44" height="32" loading="lazy">' if img else ""
    late = '<span class="latebadge" title="Adds more win chance by the end of the game than in its first 5 minutes">Pays off late</span>' if r.get("pays_off_late") else ""
    inner = f'{pic}<span class="tl-n">{e(name)}</span>{late}'
    link = f'<a class="tl-a" href="{item_url(key)}">{inner}</a>' if key in pages else f'<span class="tl-a">{inner}</span>'
    if HB.is_new(key):
        link += f'<span class="faint">{hb.NEW_SMALL}, {hb.plural(r.get("buys") or 0, "buys")}</span>'
    return f'<li class="tl-item">{link}{hb.dw_chip(dict(r, n=r.get("buys") or r.get("n") or 0))}</li>'


def build_item_tier_list() -> list[str]:
    """/tier-list/: every 7.42a item in S to D tiers by win chance added. Returns the paths written."""
    if not HB:
        return []
    pages = home_pages()
    tiers = item_tier_rows()
    rows = "".join(
        f'<div class="tl-row tl-{t}"><div class="tl-label"><b>{t}</b><span>{e(desc)}</span></div>'
        f'<ul class="tl-items">{"".join(tier_tile(r, pages) for r in tiers[t]) or "<li class=tl-none>No items yet</li>"}</ul></div>'
        for t, desc in ITEM_TIERS)
    thin = ""
    if tiers["?"]:
        thin = (f'<div class="tl-row tl-thin"><div class="tl-label"><b>?</b><span>Under {hb.SOLID} buys: too few to rank</span></div>'
                f'<ul class="tl-items">{"".join(tier_tile(r, pages) for r in tiers["?"])}</ul></div>')
    m = HB.meta
    how = (f"<ul class=\"tl-how\"><li><b>S</b>: the likely range is above zero and the item adds {ITEM_TIER_S:g}+ points of win chance.</li>"
           f"<li><b>A</b>: clearly helps, {ITEM_TIER_A:g} to {ITEM_TIER_S:g} points.</li><li><b>B</b>: clearly helps, less than {ITEM_TIER_A:g}.</li>"
           "<li><b>C</b>: the likely range crosses zero, so we can't say yet.</li><li><b>D</b>: the whole likely range is below zero.</li></ul>"
           f'<p class="faint">ΔW is the win chance gained in the 5 minutes after the buy, vs where the buyer already was, all heroes together. A low tier doesn\'t mean never buy it: '
           f'some items are bought when already losing, or only work on a few heroes. Check each item\'s page for its best heroes. <a href="{METHOD_PATH}">How ΔW works</a>.</p>')
    body = f"""<section class="tl-head"><div class="wrap"><p class="crumbs"><a href="/items/">Items</a> / Tier list</p>
<h1 class="page-title">Item tier list</h1>
<p class="lede">Every item in patch {e(m["patch"])}, ranked by win chance gained after the buy (ΔW), not win rate. {m["matches"]:,} ranked games, {e(m["rank_floor"])}.</p>
<p><a class="btn primary" href="{TIER_MAKER_PATH}">Make your own tier list</a></p></div></section>
<div class="wrap"><div class="hbmain tl-main">
{hb_block("tiers", "Our tier list", "Items sorted into S to D by how much win chance they add in the 5 minutes after the buy.", f'<div class="tl">{rows}{thin}</div>')}
{hb_block("how", "How the tiers are set", "Each tier is a rule on the numbers, so nothing is picked by hand.", how)}
</div></div>"""
    desc = (f"Dota 2 item tier list for patch {m['patch']}: S to D tiers by win chance added (ΔW), not win rate, "
            f"from {m['matches']:,} ranked games. Make and share your own tier list.")
    page(ITEM_TIER_LIST_PATH, f"Dota 2 item tier list {m['patch']}: S to D by win chance added | {NAME}", desc, body,
         active="tierlist", extra_head=hb_head(), scope=hb_scope())
    return [ITEM_TIER_LIST_PATH]


def build_tier_maker() -> list[str]:
    """/tier-list/make/: drag (mouse) or tap (touch) items into S to D rows. The list is kept in the link (#...), so
    sharing needs no backend. Posting to a gallery is designed but switched off (coming soon)."""
    if not HB:
        return []
    tiers = item_tier_rows()
    items, ours = [], {t: [] for t in "SABCD"}
    for t in "SABCD?":
        for r in tiers[t]:
            it = HB.item(r["key"])
            if it.get("id") is None:
                continue
            items.append([it["id"], tier_item_name(r["key"]), it.get("img", "")])
            if t in ours:
                ours[t].append(it["id"])
    items.sort(key=lambda x: x[1])
    data = json.dumps({"items": items, "ours": ours, "tiers": [t for t, _ in ITEM_TIERS]}, separators=(",", ":"))
    data = data.replace("</", "<\\/")
    body = f"""<section class="tl-head"><div class="wrap"><p class="crumbs"><a href="{ITEM_TIER_LIST_PATH}">Tier list</a> / Make your own</p>
<h1 class="page-title">Make your own item tier list</h1>
<p class="lede">Put items into S to D, then share the link. Your list is stored in the link itself: nothing is uploaded.</p></div></section>
<div class="wrap"><div class="hbmain tl-main">
<section class="hbblock" id="maker" aria-labelledby="maker-h"><h2 id="maker-h">Your tier list</h2>
<p class="hbwhat">With a mouse, drag items into a row. On a phone, tap an item, then tap the row you want it in. Tap a placed item to pick it up again.</p>
<noscript><p>The tier list maker needs JavaScript. <a href="{ITEM_TIER_LIST_PATH}">See our tier list</a> instead.</p></noscript>
<div class="tm" data-tiermaker hidden>
<label class="tm-title"><span>Title</span><input type="text" maxlength="60" placeholder="My item tier list" data-tm-title></label>
<div class="tm-rows" data-tm-rows></div>
<div class="tm-tools">
<button type="button" class="btn primary" data-tm-share>Copy share link</button>
<button type="button" class="btn line" data-tm-png>Download image</button>
<button type="button" class="btn line" data-tm-fill>Start from our tiers</button>
<button type="button" class="btn line" data-tm-clear>Clear</button>
<button type="button" class="btn line" disabled aria-describedby="tm-soon">Post (coming soon)</button>
</div>
<p class="faint small" id="tm-soon">Posting to a public gallery is coming soon. For now, share your link.</p>
<p class="tm-status" role="status" aria-live="polite" data-tm-status></p>
<label class="tm-link" hidden data-tm-linkwrap><span>Share link</span><input type="text" readonly data-tm-link></label>
<div class="tm-poolhead"><h3>Items</h3><input type="search" placeholder="Search items" aria-label="Search items" data-tm-search></div>
<div class="tm-pool" data-tier="" data-tm-pool aria-label="Unplaced items"></div>
</div></section>
</div></div>
<script type="application/json" id="tm-data">{data}</script>
<script src="/assets/tiermaker.js" defer></script>"""
    m = HB.meta
    page(TIER_MAKER_PATH, f"Dota 2 item tier list maker {m['patch']}: make and share your own | {NAME}",
         f"Make your own Dota 2 item tier list for patch {m['patch']}: drag items into S to D and share it by link. "
         "Start from our win-chance tiers or from scratch.", body, active="tierlist", extra_head=hb_head(),
         scope=hb_scope())
    return [TIER_MAKER_PATH]


# site/static files copied into /assets/. A script a page asks for must be listed, or it 404s.
STATIC_ASSETS = ["site.css", "site.js", "draft.js", "usual.js", "report.js", "reportcard.js", "reportcard.css", "heropool.js", "heropool.css",
                 "me.js", "founders.js", "tiermaker.js", "itemtip.js", "intro.js", "intro.css",
                 "item-tips.json", "secretleague.png", "bortydota-wordmark.svg", "bortydota-wordmark-light.svg", "fix.css", "jarvis.css", "sort.js", "sort.css", "guide.js", "guide.css", "gopremium.css",
                 "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"]


# Steam serves a few item icons at 2 MB each. Small copies in site/static/dota_react/items/ replace them everywhere.
ITEM_CDN = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/items/"
LOCAL_ICONS = "dota_react/items"


def use_local_icons() -> None:
    """Point every built page and data file at our copy of each icon in site/static/dota_react/items/."""
    icons = sorted((SITE / "static" / LOCAL_ICONS).glob("*.png"))
    shutil.copytree(SITE / "static" / LOCAL_ICONS, OUT / "assets" / LOCAL_ICONS)
    for f in OUT.rglob("*"):
        if f.suffix in (".html", ".json"):
            old = text = f.read_text(encoding="utf-8")
            for icon in icons:
                text = text.replace(ITEM_CDN + icon.name, f"/assets/{LOCAL_ICONS}/{icon.name}")
            if text != old:
                f.write_text(text, encoding="utf-8")


# A comment or a quoted string. Strings are matched so a "/*" inside one is left alone.
CSS_COMMENT = re.compile(r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|/\*.*?\*/""", re.S)


def minify_css(css: str) -> str:
    """Comments, indents and blank lines out; nothing inside a line is touched."""
    css = CSS_COMMENT.sub(lambda m: m.group(1) or " ", css)
    return "".join(f"{line.strip()}\n" for line in css.splitlines() if line.strip())


def main() -> None:
    if DRAFT_VS and not shutil.which("node"):  # the /draft/ example runs draft.js; say so before touching the output folder
        raise SystemExit("Site build needs Node.js (the `node` command was not found). Install Node 18 or newer, or add it to PATH, then build again.")
    out_dir.clear(OUT, ROOT)
    (OUT / "assets" / "fonts").mkdir(parents=True)
    for asset in STATIC_ASSETS + HB_ASSETS:
        if (SITE / "static" / asset).exists():
            shutil.copy(SITE / "static" / asset, OUT / "assets" / asset)
    for f in (OUT / "assets").glob("*.css"):
        f.write_text(minify_css(f.read_text(encoding="utf-8")), encoding="utf-8")
    for f in FONT_FILES:
        shutil.copy(FONTS / f, OUT / "assets" / "fonts" / Path(f).name)
    # Only the fallback hero blurb reads these, so a laptop without data/ still builds.
    meta = {}
    if HERO_CONSTANTS.exists():
        meta = {str(h["id"]): h for h in json.loads(HERO_CONSTANTS.read_text(encoding="utf-8")).values()}
    heroes = [h for h in S["heroes"] if S["by_hero"].get(h["id"])]
    # Hero pages: every hero with old first-core rows OR a 7.42a build file (early 7.42a data leaves some heroes
    # without first-core rows in site.json, but they still have a build).
    page_heroes = [h for h in S["heroes"] if S["by_hero"].get(h["id"]) or (HB and HB.hero(h["id"]))]
    if HB:  # heroes only the 7.42a export knows (site.json skips heroes with no first-core rows yet)
        have = {h["id"] for h in page_heroes}
        games = {x["id"]: x.get("games", 0) for x in HB.index.get("heroes", [])}
        for hid, c in HB.const["heroes"].items():
            if hid not in have and HB.hero(hid):
                page_heroes.append({"id": hid, "slug": c["slug"], "name": c["name"], "attr": c.get("attr", ""),
                                    "img": c.get("img", ""), "buys": games.get(hid, 0), "focus": False})
    by_data = sorted(page_heroes, key=lambda h: -hero_games(h))

    build_home(heroes)
    new_hero_path = build_new_hero()
    build_heroes_index(heroes)
    pos_paths = build_heroes_pos(hb_mod("indexpage")) if hb_mod("indexpage") else []
    build_items()
    build_how()
    build_method()
    build_proof()
    build_glossary()
    build_draft()
    build_premium()
    if founders_cfg()["enabled"]:
        build_founders()
        build_go_premium()
    build_report_data()
    build_guides()
    build_me()
    build_privacy()
    compare_paths = build_compare(heroes) + build_item_compare(heroes) + build_counter(heroes)
    build_tiers()
    tier_list_paths = build_item_tier_list() + build_tier_maker()
    build_search(heroes)
    embeds = build_embeds(heroes)
    if BUILD:
        by_item, later = item_pages(heroes, "1"), {o: item_pages(heroes, o) for o in ("2", "3")}
    else:
        by_item, later = item_pages(heroes), None
    old_pages = item_pages(heroes) if BUILD else by_item
    core_keys = {r["key"] for r in order_rows("1")}
    for s in S["overall"]:
        if BUILD and s["key"] not in core_keys:
            # Never a 1st core item under the rule (e.g. Mask of Madness is too cheap): keep the old first-item numbers.
            build_item(s["key"], old_pages.get(s["key"], []), s, None, not_core=under_core_cost(s["key"]))
        else:
            build_item(s["key"], by_item.get(s["key"], []), s, later)
    for r in items_now():
        if r["key"] in EXPORT_ONLY:
            build_item(r["key"], [], r, not_core=under_core_cost(r["key"]))
    built = {s["key"] for s in S["overall"]}
    new_paths = [build_new_item(r) for r in new_items() if r["key"] not in built]
    mods = hb_modules() if HB else {}
    hero_paths = []
    for i, h in enumerate(by_data):
        neighbours = [x for x in by_data[max(0, i - 4): i + 5] if x["id"] != h["id"]][:8]
        if HB and "card" in mods and HB.hero(h["id"]):
            hero_paths += build_hero_v2(h, neighbours, mods)
        else:
            build_hero(h, meta.get(h["id"], {}), neighbours)
            hero_paths.append(f"/heroes/{h['slug']}/")
    paths = ["/", "/heroes/"] + [f"/heroes/role/{role_slug(r)}/" for r in site_roles(heroes)] + ["/items/", "/draft/", "/premium/", "/how-it-works/", METHOD_PATH, GLOSSARY_PATH, PRIVACY_PATH] + ([FOUNDERS_PATH, go_premium.PATH] if founders_cfg()["enabled"] else []) + ([proof_page.PATH] if proof_body(PROOF_JSON) else []) + hero_paths + pos_paths + new_paths
    paths += [item_url(k) for k in [s["key"] for s in S["overall"]] + EXPORT_ONLY]
    if MATCHUPS:
        paths += [tier_path(a) for a in [""] + [a for a, _ in ATTR_PAGES]]
        paths += [f"{TIERS_PATH}role/{role_slug(r)}/" for r in site_roles(heroes)]
    paths += compare_paths + tier_list_paths + [new_hero_path]
    build_extras(paths)
    use_local_icons()
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"Built {len(paths)} pages and {embeds} embed cards into {OUT} ({size // 1024} KB). Base URL: {BASE}")


if __name__ == "__main__":
    main()
