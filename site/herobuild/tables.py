"""In-depth Build tables for the 7.42a hero page (UX plan, layer 2).

render(stats, hero_id, pos) -> '<section class="hbpanel" id="build">...</section>'

Sub-sections, each with its own h2 and id: paths, situational, starting, early, skills, neutrals (only when
there is data), slots, items. ΔW is always the headline: its column comes before win rate, and win rate is
`.sub`. Missing or empty blocks are omitted, never an error.
"""
from __future__ import annotations

from html import escape as e

try:  # imported as `herobuild.tables` (preview, build)
    from herobuild import card as c
    from herobuild import data as d
except ImportError:  # pragma: no cover
    from . import card as c  # type: ignore
    from . import data as d  # type: ignore

MIN_N = d.SHOWN          # rows under this are not shown
THIN_N = d.SOLID         # situational rows under this are greyed
LEVELS = 25
TALENT_LEVELS = (10, 15, 20, 25)


# --- small helpers -----------------------------------------------------------------
WHAT = {  # one plain-English line per section: what it shows, before any detail
    "paths": "Whole core builds (2 or 3 big items in order), most played first.",
    "situational": "Big items outside the best build, and whether they help more when you're behind, even or ahead.",
    "starting": "The items players start the game with, and how their lane went.",
    "early": "Small items and boots bought before the first big item.",
    "skills": "Which skill to level first, and which talents players pick at levels 10, 15, 20 and 25.",
    "neutrals": "Which neutral items players keep at each tier.",
    "slots": "The most bought items as the 1st, 2nd and 3rd big item.",
    "items": "Every item this hero buys, ranked by win chance added.",
}


PHONE_FOLDS = ("situational", "early", "neutrals")  # the long lists under the core builds


def _sec(sid: str, title: str, body: str, intro: str = "") -> str:
    what = f'<p class="hbwhat">{e(WHAT[sid])}</p>' if sid in WHAT else ""
    lead = f'<p class="hbt-intro faint">{e(intro)}</p>' if intro else ""
    if sid in PHONE_FOLDS:  # closed on phones, open on wide screens
        return (f'<details class="hbt-sec hbblock hbfold" id="{sid}" data-wide-open><summary><h2 id="{sid}-h">{e(title)}</h2>'
                f'<span class="hbwhat">{e(WHAT[sid])}</span></summary>{lead}{body}</details>{d.OPEN_WIDE}')
    return (f'<section class="hbt-sec hbblock" id="{sid}" aria-labelledby="{sid}-h"><h2 id="{sid}-h">{e(title)}</h2>'
            f'{what}{lead}{body}</section>')


def _table(cls: str, caption: str, heads: list[tuple[str, str]], rows: list[str]) -> str:
    """heads: (label, css class). Rows are <tr> strings whose cells carry data-label for the phone card layout."""
    th = "".join(f'<th scope="col" class="{c}">{e(h)}</th>' for h, c in heads)
    return (f'<div class="hbt-wrap"><table class="hbt {cls}"><caption class="sr">{e(caption)}</caption>'
            f'<thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def _td(label: str, inner: str, cls: str = "", scope_row: bool = False) -> str:
    tag = "th" if scope_row else "td"
    sc = ' scope="row"' if scope_row else ""
    return f'<{tag}{sc} class="{cls}" data-label="{e(label)}">{inner}</{tag}>'


def _wr(row: dict, key: str = "wr") -> str:
    v = row.get(key)
    return f'<span class="sub num">{d.pct(v, 1)}</span>' if v is not None else '<span class="sub">–</span>'


def _share(v: float | None) -> str:
    return f'<span class="num">{d.pct(v, 1)}</span>' if v is not None else "–"


def _rate(stats: d.Stats, key: str, v: float | None) -> str:
    return f'<span class="sub">{d.NEW_SMALL}</span>' if stats.is_new(key) else _share(v)


def _item_cell(stats: d.Stats, key: str, extra: str = "", href: str | None = None) -> str:
    name = e(stats.item_name(key))
    label = f'<a class="name" href="{e(href)}">{name}</a>' if href else f'<span class="name">{name}</span>'
    icon = d.item_icon(stats, key, label="" if href else f"Details: {stats.item_name(key)}")
    return f'<div class="hbt-item">{icon}<div>{label}{extra}</div></div>'


def _ab_name(stats: d.Stats, key: str) -> str:
    return e(stats.ability(key)["name"])


# --- 1. core build paths ------------------------------------------------------------
def _at(lst: list | None, i: int):
    return lst[i] if lst and i < len(lst) else None


def _path_cell(stats: d.Stats, p: dict, badges: list[str]) -> str:
    n = p.get("n", 0)
    steps = []
    for i, k in enumerate(p["path"]):
        chip = d.dw_chip({"n": n, "dw5": _at(p.get("dw5"), i), "lo": _at(p.get("dw5_lo"), i), "hi": _at(p.get("dw5_hi"), i)})
        m_ = _at(p.get("avg_min"), i)
        m = f'<span class="sub num">{d.minute(m_)} avg</span>' if m_ is not None else ""
        arrow = '<li class="parr" aria-hidden="true">›</li>' if i else ""
        steps.append(f'{arrow}<li class="pstep">{d.item_icon(stats, k, 40, f"Details: {stats.item_name(k)}")}<span class="sname">{e(stats.item_name(k))}</span>{m}{chip}</li>')
    b = "".join(f'<span class="badge">{e(x)}</span>' for x in badges)
    return (f'<div class="badges">{b}</div>' if b else "") + f'<ol class="psteps">{"".join(steps)}</ol>'


def _paths(stats: d.Stats, build: dict) -> str:
    allp = [p for p in build.get("core_builds", []) if p.get("n", 0) >= MIN_N and p.get("path")]
    # most played first: the steps' ΔWs are never added into one score
    threes = sorted((p for p in allp if len(p["path"]) == 3), key=lambda p: -p["n"])
    twos = sorted((p for p in allp if len(p["path"]) == 2), key=lambda p: -p["n"])
    if not threes and not twos:
        return ""
    best, most = d.best_path(build), d.most_played_path(build)
    bkey = tuple(best["path"]) if best else None
    mkey = tuple(most["path"]) if most else None

    def rows(ps: list[dict]) -> list[str]:
        out = []
        for p in ps:
            t = tuple(p["path"])
            badges = (["Best-supported"] if t == bkey else []) + (["Most played"] if t == mkey else [])
            out.append(f'<tr class="path{" best" if t == bkey else ""}">' + _td("Path", _path_cell(stats, p, badges), "col-path", True)
                       + _td("Games", f'<span class="num">{p["n"]:,}</span>', "col-n")
                       + _td("Win %", _wr(p), "col-wr") + "</tr>")
        return out

    heads = [("Path", "col-path"), ("Games", "col-n r"), ("Win %", "col-wr r")]
    body = ""
    if threes:
        body += _table("paths", "Core build paths, most played first", heads, rows(threes))
    if twos:
        body += '<h3 class="hbt-h3">First two items</h3>' + _table("paths", "First two items, most played first", heads, rows(twos))
    intro = ("Each chip is the win chance gained in the 5 minutes after that buy. Each row counts only games that went "
             "on to buy all of it, so one item differs between rows.")
    repeat = d.repeat_note(allp)
    if repeat:
        intro += " " + repeat
    intro += " " + d.PATH_NOTE
    return _sec("paths", "Core build paths", body, intro)


# --- 2. situational ----------------------------------------------------------------
def _ctx_bar(row: dict | None, state: str) -> str:
    if not row:
        return f'<span class="ctx v-thin"><span class="cl">{state}</span><span class="cbar"></span><b class="num">–</b></span>'
    v = d.verdict(row)
    dw = row.get("dw5") or 0.0
    w = min(abs(dw) / 5.0, 1.0) * 50
    if dw and w < 3:
        w = 3
    side = "pos" if dw >= 0 else "neg"
    title = f'{state}: {d.VERDICT_LABEL[v]}, {d.dwp(row.get("dw5"))} (n={row.get("n", 0):,})'
    return (f'<span class="ctx v-{v}" title="{e(title)}"><span class="cl">{state}</span>'
            f'<span class="cbar"><i class="{side}" style="width:{w:.1f}%"></i></span>'
            f'<b class="num"><span class="vm vm-{v}" aria-hidden="true">{d.VERDICT_MARK[v]}</span>{d.dwp(row.get("dw5"))}</b>'
            f'<span class="sr">{e(d.VERDICT_LABEL[v])}</span></span>')


def _vs_cell(stats: d.Stats, row: dict) -> str:
    out = []
    for b in d.vs_entries(row, "best")[:3]:
        m = stats.hero_meta(str(b.get("hero")))
        name = m.get("name") or f'Hero {b.get("hero")}'
        thin = b.get("tier") == "thin"
        n = b.get("n")
        tip = e(f"{name}: few games ({n:,} buys), rough" if thin and isinstance(n, int) else
                f"{name}: few games, rough" if thin else name)
        alt = tip if thin else e(name)
        cls = "hicon thin" if thin else "hicon"
        if m.get("img"):
            out.append(f'<img class="{cls}" src="{e(m["img"])}" alt="{alt}" title="{tip}" width="44" height="25" loading="lazy">')
        else:
            out.append(f'<span class="{cls} none" title="{tip}">{e(name[:2])}</span>')
    return f'<span class="vs">{"".join(out)}</span>' if out else '<span class="sub">–</span>'


def _situational(stats: d.Stats, build: dict) -> str:
    best = d.best_path(build)
    rows_in = d.situational(build, stats, exclude=set(best["path"]) if best else set())
    if not rows_in:
        return ""
    rows = []
    for r in rows_in:
        thin = r["n"] < THIN_N
        ctx = {c.get("state"): c for c in r.get("context") or []}
        bars = "".join(_ctx_bar(ctx.get(s), s) for s in ("behind", "even", "ahead"))
        extra = '<span class="sub toofew">Too few games</span>' if thin else ""
        rows.append(f'<tr class="{"thin" if thin else ""}">'
                    + _td("Item", _item_cell(stats, r["key"], extra), "col-item", True)
                    + _td("ΔW", d.dw_chip(r), "col-dw")
                    + _td("Behind / even / ahead", f'<div class="ctxs">{bars}</div>', "col-ctx")
                    + _td("Best vs", _vs_cell(stats, r), "col-vs")
                    + _td("Median minute", f'<span class="num">{d.minute(r.get("median_min"))}</span>', "col-min")
                    + _td("Buys", f'<span class="num">{r["n"]:,}</span>', "col-n")
                    + _td("Win %", _wr(r), "col-wr") + "</tr>")
    heads = [("Item", "col-item"), ("ΔW", "col-dw"), ("Behind / even / ahead", "col-ctx"), ("Best vs", "col-vs"),
             ("Median minute", "col-min r"), ("Buys", "col-n r"), ("Win %", "col-wr r")]
    intro = ("Items outside the best path: clearly helps first, then not sure yet, clearly hurts and too few games, "
             "each by ΔW. Behind, even and ahead are the buyer's net-worth lead at the buy (under −3k, within 3k, over +3k): the same item can help in one state and not another.")
    return _sec("situational", "Situational items", _table("sit", "Situational items by ΔW", heads, rows), intro)


# --- 3. starting items -------------------------------------------------------------
def _collapsed_icons(stats: d.Stats, keys: list[str]) -> str:
    order: list[str] = []
    count: dict[str, int] = {}
    for k in keys:
        if k not in count:
            order.append(k)
        count[k] = count.get(k, 0) + 1
    out = []
    for k in order:
        times = f'<span class="times">×{count[k]}</span>' if count[k] > 1 else ""
        out.append(f'<span class="si">{d.item_icon(stats, k, 40)}{times}</span>')
    return f'<span class="sicons">{"".join(out)}</span>'


def _starting(stats: d.Stats, build: dict) -> str:
    sets = [s for s in (build.get("starting_items") or {}).get("sets", []) if s.get("n", 0) >= MIN_N and s.get("items")]
    if not sets:
        return ""
    rows = []
    for s in sets:
        names = ", ".join(stats.item_name(k) for k in s["items"])
        rows.append("<tr>" + _td("Items", f'{_collapsed_icons(stats, s["items"])}<span class="sr">{e(names)}</span>', "col-item", True)
                    + _td("Lane ΔW", f'<b class="plain num">{d.dwp(s.get("lane_dw"))}</b>', "col-dw")
                    + _td("Games", f'<span class="num">{s["n"]:,}</span>', "col-n")
                    + _td("Share", _share(s.get("share")), "col-share")
                    + _td("Win %", _wr(s), "col-wr") + "</tr>")
    heads = [("Items", "col-item"), ("Lane ΔW", "col-dw r"), ("Games", "col-n r"), ("Share", "col-share r"), ("Win %", "col-wr r")]
    intro = "Lane ΔW is the change in win chance from the horn to 10:00 for players who opened this way."
    return _sec("starting", "Starting items", _table("start", "Starting item sets", heads, rows), intro)


# --- 4. early items and boots ------------------------------------------------------
def _simple_items(stats: d.Stats, build: dict, rows_in: list[dict], cls: str, caption: str) -> str:
    rows = []
    for r in rows_in:
        if r.get("n", 0) < MIN_N:
            continue
        rows.append("<tr>" + _td("Item", _item_cell(stats, r["key"]), "col-item", True)
                    + _td("Share", _rate(stats, r["key"], r.get("share")), "col-share")
                    + _td("Minute", f'<span class="num">{d.buy_minute_text(build, r)}</span>', "col-min")
                    + _td("ΔW", d.dw_chip(r), "col-dw")
                    + _td("Buys", f'<span class="num">{r["n"]:,}</span>', "col-n")
                    + _td("Win %", _wr(r), "col-wr") + "</tr>")
    if not rows:
        return ""
    heads = [("Item", "col-item"), ("Share", "col-share r"), ("Minute", "col-min r"), ("ΔW", "col-dw"), ("Buys", "col-n r"), ("Win %", "col-wr r")]
    return _table(cls, caption, heads, rows)


def _early(stats: d.Stats, build: dict) -> str:
    early = _simple_items(stats, build, build.get("early") or [], "early", "Early items before the first core item")
    boots = _simple_items(stats, build, build.get("boots") or [], "boots", "Boots")
    if not early and not boots:
        return ""
    body = ""
    if early:
        body += '<div><h3 class="hbt-h3">Early items</h3>' + early + "</div>"
    if boots:
        body += '<div><h3 class="hbt-h3">Boots</h3>' + boots + "</div>"
    intro = ("ΔW here counts only buys made before the first core item, so it can differ "
             "from the item's overall ΔW in the build card and When to buy. ") if early else ""
    intro += d.AVG_NOTE
    return _sec("early", "Early items and boots", f'<div class="hbt-two">{body}</div>', intro)


# --- 5. skills and talents ---------------------------------------------------------
def _orders(stats: d.Stats, sb: dict) -> str:
    rows = []
    top = 0
    for o in sb.get("orders") or []:
        lv = (o.get("levels") or [])[:c.MAX_LEVELS]
        if not lv:
            continue
        top = max(top, len(lv))
        figs = "".join(
            f'<li class="lv{" lvtier" if i in TALENT_LEVELS else ""}">{c.skill_icon(stats, k, 30)}'
            f'<span class="lvn num">{i}</span>'
            + (f'<span class="lvtag{" alt" if c.skill_kind(stats, k) == "ability" else ""}">{e(c.skill_tag(stats, k))}</span>' if i in TALENT_LEVELS else "")
            + "</li>" for i, k in enumerate(lv, 1))
        rows.append(("<tr>" + _td("Skill order", f'<ol class="lvs">{figs}</ol>', "col-item", True)
                    + _td("Games", f'<span class="num">{o.get("n", 0):,}</span>', "col-n")
                    + _td("Share", _share(o.get("share")), "col-share")
                    + _td("Win %", _wr(o), "col-wr") + "</tr>"))
    if not rows:
        return ""
    label = f"Levels 1–{top}"
    heads = [(label, "col-item"), ("Games", "col-n r"), ("Share", "col-share r"), ("Win %", "col-wr r")]
    return '<h3 class="hbt-h3">Top skill orders</h3>' + _table("orders", f"Top skill orders for levels 1 to {top}", heads, rows) + c.SKILL_KEY


def _step(share: float) -> int:
    """0-5 fill step from pick share (solid colours, no gradient)."""
    for i, cut in enumerate((1, 10, 25, 45, 65)):
        if share < cut:
            return i
    return 5


def _grid(stats: d.Stats, sb: dict) -> str:
    bl = [r for r in sb.get("by_level") or [] if 1 <= r.get("level", 0) <= LEVELS]
    if not bl:
        return ""
    cell: dict[tuple[str, int], float] = {}
    tot: dict[str, float] = {}
    for r in bl:
        for p in r.get("picks") or []:
            k = p["ability"]
            if k.startswith("nevermore_shadowraze"):  # three keys, one ability when levelling
                k = "nevermore_shadowraze1"
            kind = c.skill_kind(stats, k)
            if kind == "talent":
                k = "@talent"
            elif kind == "attributes":
                k = "@stats"
            cell[(k, r["level"])] = cell.get((k, r["level"]), 0) + (p.get("share") or 0)
            tot[k] = tot.get(k, 0) + (p.get("share") or 0)
    abil = sorted((k for k in tot if not k.startswith("@")), key=lambda k: -tot[k])
    keys = abil + [k for k in ("@talent", "@stats") if k in tot]
    # real hero levels only: Dota gives no skill point at 17, 19 or 21-24, so those columns never have data
    cols = sorted({r["level"] for r in bl}) or list(range(1, LEVELS + 1))
    head = "".join(f'<th scope="col" class="num{" tl" if lv in TALENT_LEVELS else ""}">{lv}</th>' for lv in cols)
    rows = []
    for k in keys:
        if k == "@talent":
            nm, icon = "Any talent", '<span class="aicon hbchip talent" aria-hidden="true">T</span>'
        elif k == "@stats":
            nm, icon = "Stats (+2 all)", '<span class="aicon hbchip stats" aria-hidden="true">+</span>'
        else:
            nm, icon = _ab_name(stats, k), d.ability_icon(stats, k, 28)
        cells = []
        for lv in cols:
            s_ = cell.get((k, lv))
            if s_ is None:
                cells.append('<td class="g s0"><span class="faint">·</span></td>')
            else:
                cells.append(f'<td class="g s{_step(s_)}" title="{nm}, level {lv}: {s_:.0f}%"><span class="num">{s_:.0f}</span></td>')
        rows.append(f'<tr><th scope="row" class="gl">{icon}<span class="gname">{nm}</span></th>{"".join(cells)}</tr>')
    tbl = ('<div class="hbt-grid" role="region" tabindex="0" aria-label="Skill pick share by level, scrolls sideways"><table class="hbt-lvgrid">'
           '<caption class="sr">Share of players picking each ability, talent or stats at each level, in percent</caption>'
           f'<thead><tr><th scope="col" class="gl">Level</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')
    return '<h3 class="hbt-h3">Pick share by level (%)</h3>' + tbl


def _talent_levels(sb: dict) -> str:
    rows = []
    for r in sorted((x for x in sb.get("talent_levels") or [] if isinstance(x, dict)), key=lambda x: x.get("level", 0)):
        vals = [r.get("ability"), r.get("talent"), r.get("attributes")]
        nums = [v if isinstance(v, (int, float)) else 0 for v in vals]
        top = nums.index(max(nums))

        def cellv(i, label, v):
            t = c.pct_text(v)
            return _td(label, f'<b class="num">{t}</b>' if i == top else f'<span class="num">{t}</span>', "col-share r")
        rows.append("<tr>" + _td("Level", f'<span class="num">Level {e(str(r.get("level")))}</span>', "col-item", True)
                    + cellv(0, "Ability", vals[0]) + cellv(1, "Talent", vals[1]) + cellv(2, "Stats", vals[2])
                    + _td("Players", f'<span class="num">{(r.get("n") or 0):,}</span>', "col-n r") + "</tr>")
    if not rows:
        return ""
    heads = [("Level", "col-item"), ("Ability", "col-share r"), ("Talent", "col-share r"),
             ("Stats", "col-share r"), ("Players", "col-n r")]
    return ('<h3 class="hbt-h3">What players take at talent levels</h3>'
            + _table("tlevels", "Share of players taking an ability, a talent or stats at each talent level", heads, rows))


def _talent_opt(stats: d.Stats, o: dict, side: str) -> str:
    share = o.get("share") or 0
    chip = d.dw_chip(o) if o.get("dw5") is not None else ""
    return (f'<div class="topt {side}"><div class="tname">{_ab_name(stats, o["ability"])}</div>'
            f'<div class="tshare"><span class="tbar"><i style="width:{min(share, 100):.1f}%"></i></span><span class="num">{share:.0f}% pick it</span></div>'
            f'<div class="tmeta">{chip}{_talent_wr(o)}</div></div>')


def _talent_wr(o: dict) -> str:
    # labelled: two bare percentages side by side read as the same kind of number
    v = o.get("wr")
    if (o.get("n") or 0) < d.SHOWN:
        return d.FEW
    return f'<span class="sub"><span class="num">{d.pct(v, 1)}</span> win rate</span>' if v is not None else ""



def _talents(stats: d.Stats, sb: dict) -> str:
    tiers = [t for t in sb.get("talents") or [] if t.get("options")]
    if not tiers:
        return ""
    out = []
    for t in sorted(tiers, key=lambda t: t.get("level", 0)):
        opts = t["options"]
        left = _talent_opt(stats, opts[0], "l")
        right = _talent_opt(stats, opts[1], "r") if len(opts) > 1 else '<div class="topt r empty"></div>'
        out.append(f'<li class="tier">{left}<div class="tlevel"><span class="sr">Level </span><span class="num">{e(str(t.get("level")))}</span></div>{right}</li>')
    return '<h3 class="hbt-h3">Talents</h3><ol class="talents">' + "".join(out) + "</ol>"


def _max_order(stats: d.Stats, sb: dict) -> str:
    items = []
    for m in sb.get("max_order") or []:
        if m.get("order"):
            items.append(f'<li>{" &gt; ".join(_ab_name(stats, k) for k in m["order"])}: <b class="num">{d.pct(m.get("share"), 0)}</b></li>')
    return '<h3 class="hbt-h3">Max order</h3><ul class="maxo">' + "".join(items) + "</ul>" if items else ""


def _skills(stats: d.Stats, build: dict) -> str:
    sb = build.get("skill_builds") or {}
    body = _orders(stats, sb) + _talent_levels(sb) + _grid(stats, sb) + _talents(stats, sb) + _max_order(stats, sb)
    return _sec("skills", "Skills and talents", body) if body else ""


# --- 6. neutrals -------------------------------------------------------------------
def _neutrals(stats: d.Stats, build: dict) -> str:
    tiers = [t for t in build.get("neutrals") or [] if t.get("picks")]
    if not tiers:
        return ""
    out = []
    for t in sorted(tiers, key=lambda t: t.get("tier", 0)):
        enough = [p for p in t["picks"] if (p.get("n") or 0) >= d.SHOWN]
        rows = ["<tr>" + _td("Item", _item_cell(stats, p["key"]), "col-item", True)
                + _td("Share", _share(p.get("share")), "col-share") + _td("Win %", _wr(p) if enough else d.FEW, "col-wr") + "</tr>"
                for p in (enough or t["picks"])[:5]]
        heads = [("Item", "col-item"), ("Share", "col-share r"), ("Win %", "col-wr r")]
        out.append(f'<h3 class="hbt-h3">Tier {e(str(t.get("tier")))}</h3>' + _table("neut", f'Neutral tier {t.get("tier")}', heads, rows))
    note = ('<p class="sub">Neutral items drop rather than being bought, so there is no buy minute to measure ΔW from. '
            'Share and win rate only. <a href="/items/neutral/">All neutral items by tier</a></p>')
    return _sec("neutrals", "Neutral items", note + "".join(out))


# --- 7. by slot --------------------------------------------------------------------
def _slots(stats: d.Stats, build: dict) -> str:
    items = build.get("items") or []
    blocks = []
    for order, label in ((1, "1st core item"), (2, "2nd core item"), (3, "3rd core item")):
        pairs = []
        for r in items:
            bo = next((b for b in r.get("by_order") or [] if b.get("order") == order), None)
            if bo and bo.get("n", 0) > 0:
                pairs.append((r, bo))
        pairs.sort(key=lambda rb: -rb[1]["n"])
        rows = ["<tr>" + _td("Item", _item_cell(stats, r["key"]), "col-item", True) + _td("ΔW", d.dw_chip(bo), "col-dw")
                + _td("Buys", f'<span class="num">{bo["n"]:,}</span>', "col-n")
                + _td("Minute", f'<span class="num">{d.buy_minute_text(build, {**bo, "key": r["key"]})}</span>', "col-min") + "</tr>"
                for r, bo in pairs[:5]]
        if rows:
            heads = [("Item", "col-item"), ("ΔW", "col-dw"), ("Buys", "col-n r"), ("Minute", "col-min r")]
            blocks.append(f'<h3 class="hbt-h3">{label}</h3>' + _table("slot", f"Top items as the {label}", heads, rows))
    if not blocks:
        return ""
    return _sec("slots", "By slot", f'<details class="hbt-more"><summary>Items by core slot (1st, 2nd, 3rd)</summary><p class="hblabel">{e(d.AVG_NOTE)}</p>{"".join(blocks)}</details>')


# --- 8. all items ------------------------------------------------------------------
def _all_items(stats: d.Stats, build: dict, pages: dict[str, str] | None = None) -> str:
    rows = []
    # items with a verdict first, by ΔW; "Too few games" rows after them, so a thin +4.5 never outranks a proven +4.5
    shown = (r for r in build.get("items") or [] if r.get("n", 0) >= MIN_N)
    for r in sorted(shown, key=lambda r: (d.verdict(r) == "thin", -(r.get("dw5") or 0))):
        href = f'#timing-{r["key"]}' if r.get("timing") else None
        url = (pages or {}).get(r["key"])
        more = (f'<a class="ipage" href="{e(url)}" aria-label="{e(stats.item_name(r["key"]))} item page">Item page</a>'
                if url else "")
        rows.append(f'<tr id="row-{e(r["key"])}">' + _td("Item", _item_cell(stats, r["key"], more, href), "col-item", True)
                    + _td("ΔW", d.dw_chip(r), "col-dw")
                    + _td("ΔW to end", f'<span class="plain num">{d.dwp(r.get("dw_end"))}</span>', "col-dwend")
                    + _td("Buy rate", _rate(stats, r["key"], r.get("buy_rate")), "col-share")
                    + _td("Median minute", f'<span class="num">{d.minute(r.get("median_min"))}</span>', "col-min")
                    + _td("Buys", f'<span class="num">{r["n"]:,}</span>', "col-n")
                    + _td("Win %", _wr(r), "col-wr") + "</tr>")
    if not rows:
        return ""
    heads = [("Item", "col-item"), ("ΔW", "col-dw"), ("ΔW to end", "col-dwend r"), ("Buy rate", "col-share r"),
             ("Median minute", "col-min r"), ("Buys", "col-n r"), ("Win %", "col-wr r")]
    return _sec("items", "All items",
                f'<details class="hbt-more"><summary>All items ({len(rows)})</summary>{_table("all", "All items by ΔW, too few games last", heads, rows)}</details>')


def render(stats: d.Stats, hero_id: str, pos: str) -> str:
    hero = stats.hero(hero_id) or {}
    build = (hero.get("positions") or {}).get(pos)
    if not build:
        return ""
    parts = [_paths(stats, build), _situational(stats, build), _starting(stats, build), _early(stats, build),
             _skills(stats, build), _neutrals(stats, build), _slots(stats, build), _all_items(stats, build)]
    return f'<section class="hbpanel" id="build"><div class="wrap">{"".join(p for p in parts if p)}</div></section>'


ITEM_PARTS = ("paths", "situational", "starting", "early", "neutrals", "slots", "items")
SKILL_PARTS = ("skills",)


def parts(stats: d.Stats, hero_id: str, pos: str, pages: dict[str, str] | None = None) -> dict[str, tuple[str, str]]:
    """sid -> (title, section html) for every non-empty section, for the split hero pages."""
    hero = stats.hero(hero_id) or {}
    build = (hero.get("positions") or {}).get(pos)
    if not build:
        return {}
    fns = {"paths": (_paths, "Core build paths"), "situational": (_situational, "Situational items"),
           "starting": (_starting, "Starting items"), "early": (_early, "Early items and boots"),
           "skills": (_skills, "Skills and talents"), "neutrals": (_neutrals, "Neutral items"),
           "slots": (_slots, "By slot"), "items": (lambda s, b: _all_items(s, b, pages), "All items")}
    out = {}
    for sid, (fn, title) in fns.items():
        html = fn(stats, build)
        if html:
            out[sid] = (title, html)
    return out
