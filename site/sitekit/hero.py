"""Hero and item page pieces: charts, grades, matchup tables, position layout and role helpers."""
from __future__ import annotations

import math

from herobuild import data as hb
from web_images import small
from .config import CURRENT, HERO_ROLES, MATCHUP_LABEL, MIN, NAME, ROOT, e
from .markup import bar, signed, verdict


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


BUILD_SLOT_ROWS = 3  # most-bought items shown per core slot in "Common core builds"


GRADES = {"A": "Clearly helps, a lot", "B": "Clearly helps", "C": "Not sure yet", "D": "Clearly hurts", "F": "Clearly hurts, a lot", "?": "Too few games"}
CORE_CONFIG = ROOT / "config" / "core_items.json"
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


def split_top_bottom(rows: list[dict], k: int = HERO_LIST) -> tuple[list[dict], list[dict]]:
    """Best k and worst k (worst first), never the same hero twice."""
    top = rows[:k]
    return top, list(reversed(rows[len(top):]))[:k]


def unsure_tag(r: dict) -> str:
    return '<br><span class="faint">Not sure yet</span>' if r["lo"] <= 0 <= r["hi"] else ""


def fold(label: str, inner: str) -> str:
    """A closed section of the item page. A link to an id inside opens it (the browser, or site.js)."""
    return f'<details class="ifold"><summary class="wrap">{label}</summary>{inner}</details>'


def jump_links(links: list[tuple[str, str]]) -> str:
    return '<nav class="jump" aria-label="On this page">' + "".join(f'<a href="{a if a.startswith("/") else "#" + a}">{t}</a>' for a, t in links) + "</nav>"


PEEK_ROWS = 3  # Build tab: best and worst this many


def matchup_peek(rows: list[dict], n: int = PEEK_ROWS) -> tuple[list[dict], list[dict]]:
    """Best and worst n enemies for the short lists, from matchup_rows (thin ones are already gone). Only rows
    whose verdict is clearly good or bad, so there can be fewer than n, or none."""
    good = sorted((r for r in rows if r["v"] == "helps"), key=lambda r: -r["edge"])[:n]
    bad = sorted((r for r in rows if r["v"] == "hurts"), key=lambda r: r["edge"])[:n]
    return good, bad


def matchup_table(rows: list[dict], scale: float) -> str:
    body = []
    for r in rows:
        s = {"dw": r["edge"], "lo": r["lo"] - r["base"], "hi": r["hi"] - r["base"]}
        h = r["enemy"]
        body.append(f"""<tr class="{r['v']}"><td class="col-item"><div class="item"><img src="{e(small(h['img']))}" alt="" width="44" height="25" loading="lazy"><span><a class="name" href="/heroes/{h['slug']}/">{e(h['name'])}</a><span class="v {r['v']}">{MATCHUP_LABEL[r['v']]}</span></span></div></td>
<td class="col-bar">{bar(s, scale, r['v'])}</td>
<td class="r col-dw"><span class="dw">{hb.dwp(r['edge'])}</span><br><span class="range">{hb.dw_range(s['lo'], s['hi'])}</span></td>
<td class="r col-wr">{r['wr']:.1f}%</td><td class="r col-n">{r['n']:,}</td></tr>""")
    # "games" so the phone cards say "326 games", not "buys"; "mu" gives best and worst the same column widths
    return ("""<div class="table-wrap games"><table class="mu"><thead><tr><th scope="col">Enemy hero</th><th scope="col" class="col-bar">Against their usual win rate (line = likely range)</th>
<th scope="col" class="r">Edge (likely range)</th><th scope="col" class="r col-wr">Win rate</th><th scope="col" class="r">Games</th></tr></thead><tbody>"""
            + "".join(body) + "</tbody></table></div>")


def matchup_card_rows(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Worst and best 3 for the share card: the page's clear rows.
    Both empty unless each side has one, so the page keeps the site card."""
    good, bad = matchup_peek(rows)
    return (bad, good) if good and bad else ([], [])


VERSUS_LINKS = 3


# "What to buy against" (matchups page): which of draft.json's item-vs-enemy numbers are clear enough to show.
BUY_AGAINST_MIN_BUYS = 300   # smaller pairs are mostly noise
BUY_AGAINST_MIN_TENTHS = 5   # half a point: smaller is not worth reading
BUY_AGAINST_Z = 3.5          # about 4 of the ~8,800 pairs with enough buys would pass by luck alone
BUY_AGAINST_SD = 190         # spread of one buy's 5-minute dW in tenths of a point (published ranges imply 15 to 19 points)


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


def playing_link(h: dict, pos: str = "") -> str:
    """The button from a hero's build to /draft/'s "Playing now" panel. Opening it spends no free use."""
    role = f"&amp;pos={pos}" if pos else ""
    return (f'<a class="btn primary hbdraft" href="/draft/?hero={h["slug"]}{role}">'
            "Facing 5 enemies? Build against them</a>")


def with_draft(answer: str, h: dict, pos: str = "") -> str:
    """The answer card with the draft button under its "Build next" item; on its own when there is no card."""
    link = playing_link(h, pos)
    ends = ['</div><ol class="rail']  # the end of the card's first column
    if 'class="thinbox"' in answer:  # the thin-data note pushes it down: go above the long "why" text
        ends.insert(0, '<p class="ans-why">')
    for end in ends:
        if end in answer:
            return answer.replace(end, link + end, 1)
    return f'{answer}<div class="wrap">{link}</div>'


def article(word: str) -> str:
    """"a" or "an" before a hero, item or role name."""
    return "an" if word[:1].lower() in "aeiou" else "a"


def role_slug(role: str) -> str:
    return role.lower().replace(" ", "-")


def role_nav(current: str, base: str, roles: list[str], all_label: str) -> str:
    """Plain links to the static role pages (no JS). base is '/tiers/' or '/heroes/'."""
    links = [(base, all_label, current == "")] + [(f"{base}role/{role_slug(r)}/", r, current == r) for r in roles]
    return ('<nav class="jump" aria-label="Filter by role">'
            + "".join(f'<a href="{u}"{CURRENT if on else ""}>{e(lab)}</a>' for u, lab, on in links) + "</nav>")


ROLE_ITEM_ROWS = 5  # best and worst this many items per role


# /items/ "All games / Behind / Even / Ahead". The limits are export_v2.context_rows' net worth lead at the buy.
ITEM_STATES = ("behind", "even", "ahead")


STATE_NOTE = """<p class="faint view-note state-note">Behind, Even and Ahead: the buyer's team was over 3,000 net worth behind, within 3,000, or over 3,000 ahead
when the item was bought. A pattern in past games, not proof. Items with overlapping likely ranges are too close to call, so don't read much into one place up or down.</p>"""


def state_switch() -> str:
    """Hidden until site.js wakes it, like the filter bar, so the page without JS is unchanged."""
    buttons = "".join(f'<button type="button" data-state="{k}" aria-pressed="{"false" if k else "true"}">{label}</button>'
                      for k, label in (("", "All games"), ("behind", "Behind"), ("even", "Even"), ("ahead", "Ahead")))
    return f"""<div data-states="/items/states.json" data-for="items-table" hidden>
<div class="view-toggle" role="group" aria-label="Game state when the item was bought">{buttons}</div>
<p class="faint" role="status"></p></div>"""


# --- new 7.42 items: STRATZ doesn't report their buys, so they come only from the OpenDota-parsed sample ---
NEW_BADGE = '<span class="newbadge">New in 7.42</span>'


SITE_CARD_PATH = "/share-card.png"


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
.proof-short{margin-top:0}.proof-short p{margin:0;font-size:1.125rem;line-height:1.5;color:var(--bone)}
.picons{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px}.picons img{width:44px;height:32px;border-radius:4px;object-fit:cover}.picons img+img{height:25px;align-self:center}
.proof-table strong{display:block}.agree{display:inline-block;margin-top:8px;padding:2px 10px;border:1px solid var(--arcane);border-radius:999px;color:var(--bone);font-size:.875rem;white-space:nowrap}
.pfold{margin:18px 0}.pfold-body{padding:0 16px}.pfold .method-table{margin:0 -16px;border:0;background:none}
@media(max-width:640px){.pfold-body{padding:0 10px}.pfold .method-table{margin:0 -10px}.pfold .method-table th,.pfold .method-table td{padding:8px 3px;font-size:.8125rem}.pfold .method-table th.r{white-space:normal}}
.duels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:18px 0 8px}
.duel{border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--slate)}.duel p{margin:10px 0 2px}.duel b{font-size:1.375rem}
.duel h3{margin:0;display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:1.0625rem}.duel h3 img{width:44px;height:32px;border-radius:4px}
.duel .bar{min-width:0}.duel dl{margin:12px 0 0;font-size:.875rem}.duel dt{color:var(--dusk)}.duel dd{margin:0 0 6px;color:var(--bone)}
@media(max-width:700px){.proof-table.method-table{border:0;background:none;padding:0}.proof-table table,.proof-table tbody,.proof-table tr,.proof-table td{display:block}
.proof-table thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.proof-table tr{border:1px solid var(--line);border-radius:12px;background:var(--slate);padding:12px;margin-bottom:10px}
.proof-table.method-table td{border:0;padding:0;min-width:0}.proof-table.method-table td+td{margin-top:10px}
.proof-table td[data-l]::before{content:attr(data-l);display:block;font-size:.875rem;font-weight:600;color:var(--bone)}}
</style>"""


DRAFT_ROLES = (("1", "Carry"), ("2", "Mid"), ("3", "Offlane"), ("4", "Support"), ("5", "Hard support"))
DRAFT_CONF = {"solid": "Plenty of games", "fair": "Fair sample", "early": "Early sign"}   # draft.js confidence()
# The empty Counter build page shows the real answer for one lineup, the same one "Load ..." opens.
DRAFT_EXAMPLE = ("Juggernaut", "1", ("Axe", "Lion"))   # hero, role, enemies
DRAFT_CARD_EXAMPLE = ("Juggernaut", "1", ("Axe", "Lion", "Pudge", "Sniper", "Storm Spirit"))   # the share image
# Runs draft.js's own scoring and formatting, so the box can't differ from what the link gives.
DRAFT_TOP_JS = """
const d = require(process.argv[1]), q = JSON.parse(require("fs").readFileSync(0, "utf8"));
const {core, best} = d.groupRows(d.scoreDraft(q.D, q.hero, q.enemies, q.pos));
console.log(JSON.stringify((core.length ? core : best).slice(0, 3).map(r => { const p = d.enemyParts(r); return {
  share: r.tier === "core" ? Math.round(Math.min(r.share, 1) * 100) : 0,
  key: r.key, n: r.n, fallback: r.fallback, minute: r.minute > 0 ? Math.round(r.minute) : 0,
  buys: r.n.toLocaleString("en-GB"), up: Math.sign(r.score), score: d.signedTenths(r.score), usual: d.signedTenths(r.base),
  adj: p.tags.map(a => ({id: a.id, n: a.n, up: a.v > 0, v: d.signedTenths(a.v)})),
  rest: p.rest && {up: p.rest > 0, v: d.signedTenths(p.rest)}}; })));
"""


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


def wilson_pct(wins: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson range for a win rate, in percent."""
    if n <= 0:
        return 0.0, 100.0
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - half) * 100, min(1.0, c + half) * 100
