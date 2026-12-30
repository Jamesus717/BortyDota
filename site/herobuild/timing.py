"""The "When to buy" panel of the 7.42a hero page: one card per item with ΔW and win rate by the minute bought.

render(stats, hero_id, pos) -> '<section class="hbpanel hbblock" id="timing">…</section>'. Server-side SVG, no JS.
ΔW is the headline (big gold panel on top); win rate is the small grey panel below. Each card is id="timing-<key>".
"""
from __future__ import annotations

from html import escape as e

from herobuild import data
from herobuild.data import Stats, dw_chip, item_icon, minute, pct, signed, verdict

SHOWN_CARDS = 8
THIN = 100  # buckets under this many buys get hollow dots
STATES = (("behind", "Behind"), ("even", "Even"), ("ahead", "Ahead"))

# chart geometry (viewBox units; the svg scales to its box, so keep fonts big enough for 375 px phones)
W, L, R = 420, 46, 12
TOP_Y, TOP_H = 22, 150            # ΔW panel
BOT_Y, BOT_H = 22 + 150 + 40, 76  # win rate panel
H = BOT_Y + BOT_H + 40


def _counted(item: dict) -> list[dict]:
    return [b for b in (item.get("timing") or []) if b.get("tier") != "too_few"]


def _m(v: float) -> str:
    return f"{round(v):d}"


def _windows(bs: list[dict]) -> str:
    """"around 16 min", "between 16 and 24 min and between 30 and 36 min": windows that touch read as one span."""
    runs: list[list[dict]] = []
    for b in bs:
        if runs and abs(runs[-1][-1]["to"] - b["from"]) < 0.01:
            runs[-1].append(b)
        else:
            runs.append([b])
    said = []
    for r in runs:
        a, z = r[0], r[-1]
        if "edge" in a:
            said.append(f'at {data.minute_range(a["edge"][0], z["edge"][1])}')
        elif "at" not in a:  # export buckets have real edges
            said.append(f'between {_m(a["from"])} and {_m(z["to"])} min')
        elif len(r) == 1:  # curve points: name the buys' own average minute
            said.append(f'around {_m(a["at"])} min')
        else:
            said.append(f'between {_m(a["at"])} and {_m(z["at"])} min')
    return said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]


def verdict_text(item: dict) -> str:
    """One plain-words line about ΔW by minute, from the buckets that have enough games."""
    bs = _counted(item)
    if len(bs) < 2:
        return "There are too few games to read timing."
    win = data.good_window(item)
    parts: list[str] = []
    after = None
    if win and win.get("from") is not None and win.get("to") is not None:
        if win["from"] <= bs[0]["from"] + 0.01:
            parts.append(f"It clearly helps if bought by {_m(win['to'])} min.")
        else:
            parts.append(f"It clearly helps when bought between {_m(win['from'])} and {_m(win['to'])} min.")
        after = win["to"]
    verdicts = [verdict(b) for b in bs]
    if after is not None:
        later = [b for b in bs if b["from"] >= after - 0.01 and verdict(b) == "hurts"]
    else:
        later = [b for b in bs if verdict(b) == "hurts"]
    if later:
        start = later[0]["from"]
        if all(verdict(b) == "hurts" for b in bs if b["from"] >= start and verdict(b) != "thin"):
            parts.append(f"When it is bought after {_m(start)} min, your win chance tends to drop.")
        else:  # only some windows hurt: name those
            parts.append(f"Your win chance tends to drop when it is bought {_windows(later)}.")
    if parts:
        return " ".join(parts)
    if all(v in ("unsure", "thin") for v in verdicts):
        return "Timing doesn't change much."
    return "There is no clear best time to buy it."


def _nice_step(span: float, max_ticks: int) -> float:
    for s in (0.5, 1, 2, 5, 10, 20, 50):
        if span / s <= max_ticks:
            return s
    return 100


def _fmt_tick(v: float, step: float) -> str:
    return signed(v, 0 if step >= 1 else 1) + "%"


def svg_chart(item: dict, label: str) -> str:
    bs = _counted(item)
    if not bs:
        return ""
    x0, x1 = bs[0]["from"], bs[-1]["to"]
    if x1 - x0 < 1:
        x1 = x0 + 1
    pw = W - L - R

    def sx(v: float) -> float:
        return L + (v - x0) / (x1 - x0) * pw

    mid = [b.get("at", (b["from"] + b["to"]) / 2) for b in bs]  # hero curves carry the buys' own average minute
    # ΔW panel
    # the scale fits every dot, but only the ranges of bins with enough buys: a thin bin's very wide range
    # would squash the real signal flat. Its band is clamped to the panel edge instead (bsy), so it runs off the chart.
    sure = [b for b in bs if (b.get("n") or 0) >= THIN] or bs
    lo = min([0.0] + [b["lo"] for b in sure if b.get("lo") is not None] + [b["dw5"] for b in bs if b.get("dw5") is not None])
    hi = max([0.0] + [b["hi"] for b in sure if b.get("hi") is not None] + [b["dw5"] for b in bs if b.get("dw5") is not None])
    step = _nice_step(hi - lo or 1, 4)
    y0, y1 = step * (lo // step), step * -(-hi // step)
    if y1 == y0:
        y1 = y0 + step

    def sy(v: float) -> float:
        return TOP_Y + (y1 - v) / (y1 - y0) * TOP_H

    def bsy(v: float) -> float:
        return sy(min(max(v, y0), y1))

    out = [f'<text class="ptitle" x="{L}" y="{TOP_Y - 7}">ΔW: win chance added (points)</text>']
    win = data.good_window(item)
    if win and win.get("from") is not None and win.get("to") is not None:
        a, b = max(sx(win["from"]), L), min(sx(win["to"]), W - R)
        if b > a:
            out.append(f'<rect class="win" x="{a:.1f}" y="{TOP_Y}" width="{b - a:.1f}" height="{TOP_H}"/>')
            out.append(f'<text class="wtext" x="{(a + b) / 2:.1f}" y="{TOP_Y + 14}" text-anchor="middle">good window</text>')
    t = y0
    while t <= y1 + 1e-9:
        out.append(f'<line class="{"zero" if abs(t) < 1e-9 else "grid"}" x1="{L}" x2="{W - R}" y1="{sy(t):.1f}" y2="{sy(t):.1f}"/>'
                   f'<text class="tick" x="{L - 6}" y="{sy(t) + 5:.1f}" text-anchor="end">{_fmt_tick(t, step)}</text>')
        t += step
    pts = [(x, b) for x, b in zip(mid, bs) if b.get("dw5") is not None]
    ranged = [(x, b) for x, b in pts if b.get("lo") is not None and b.get("hi") is not None]
    if len(ranged) > 1:
        poly = " ".join([f"{sx(x):.1f},{bsy(b['hi']):.1f}" for x, b in ranged]
                        + [f"{sx(x):.1f},{bsy(b['lo']):.1f}" for x, b in reversed(ranged)])
        out.append(f'<polygon class="dwband" points="{poly}"/>')
    elif ranged:
        x, b = ranged[0]
        out.append(f'<rect class="dwband" x="{sx(x) - 8:.1f}" y="{bsy(b["hi"]):.1f}" width="16" '
                   f'height="{max(bsy(b["lo"]) - bsy(b["hi"]), 1):.1f}"/>')
    if len(pts) > 1:
        line = " ".join(f"{sx(x):.1f},{sy(b['dw5']):.1f}" for x, b in pts)
        out.append(f'<polyline class="dwline" points="{line}"/>')
    for x, b in pts:
        cls = "dot thin" if (b.get("n") or 0) < THIN else "dot"
        out.append(f'<circle class="{cls}" cx="{sx(x):.1f}" cy="{sy(b["dw5"]):.1f}" r="4.5"/>')

    # win rate panel
    wvals = [v for b in bs for v in (b.get("wr_lo"), b.get("wr_hi"), b.get("wr"), b.get("w0")) if v is not None]
    if wvals:
        wl, wh = min(wvals), max(wvals)
        wstep = _nice_step(wh - wl or 1, 3)
        a0, a1 = wstep * (wl // wstep), wstep * -(-wh // wstep)
        if a1 == a0:
            a1 = a0 + wstep

        def wy(v: float) -> float:
            return BOT_Y + (a1 - v) / (a1 - a0) * BOT_H

        out.append(f'<text class="ptitle" x="{L}" y="{BOT_Y - 7}">Win rate (%)</text>')
        t = a0
        while t <= a1 + 1e-9:
            out.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{wy(t):.1f}" y2="{wy(t):.1f}"/>'
                       f'<text class="tick" x="{L - 6}" y="{wy(t) + 5:.1f}" text-anchor="end">{t:g}</text>')
            t += wstep
        rb = [(x, b) for x, b in zip(mid, bs) if b.get("wr_lo") is not None and b.get("wr_hi") is not None]
        if len(rb) > 1:
            poly = " ".join([f"{sx(x):.1f},{wy(b['wr_hi']):.1f}" for x, b in rb]
                            + [f"{sx(x):.1f},{wy(b['wr_lo']):.1f}" for x, b in reversed(rb)])
            out.append(f'<polygon class="wrband" points="{poly}"/>')
        for cls, key in (("w0line", "w0"), ("wrline", "wr")):
            ps = [(x, b[key]) for x, b in zip(mid, bs) if b.get(key) is not None]
            if len(ps) > 1:
                out.append(f'<polyline class="{cls}" points="{" ".join(f"{sx(x):.1f},{wy(v):.1f}" for x, v in ps)}"/>')
            elif ps:
                out.append(f'<circle class="{cls}-dot" cx="{sx(ps[0][0]):.1f}" cy="{wy(ps[0][1]):.1f}" r="3"/>')

    # shared x axis (right under the ΔW panel when there is no win rate, as on the hero curves)
    bottom = BOT_Y + BOT_H if wvals else TOP_Y + TOP_H
    xstep = 5 if x1 - x0 <= 30 else 10
    m = int(-(-x0 // xstep) * xstep)
    while m <= x1:
        out.append(f'<line class="xt" x1="{sx(m):.1f}" x2="{sx(m):.1f}" y1="{bottom}" y2="{bottom + 4}"/>'
                   f'<text class="tick" x="{sx(m):.1f}" y="{bottom + 20}" text-anchor="middle">{m}</text>')
        m += xstep
    out.append(f'<text class="tick" x="{W - R}" y="{bottom + 37}" text-anchor="end">minute bought</text>')
    if wvals:
        label = label.removesuffix(".") + ", with win rate below."
    return (f'<svg class="tchart" viewBox="0 0 {W} {bottom + 40}" role="img" aria-label="{e(label)}">'
            f'{"".join(out)}</svg>')


def _when(b: dict) -> str:
    """A bucket's minutes, as the numbers table says them."""
    if "edge" in b:
        return data.minute_range(*b["edge"])
    return f'around {_m(b["at"])} min' if "at" in b else f'{_m(b["from"])} to {_m(b["to"])} min'


def strongest(stats: Stats, hero_id: str, pos: str, curves: dict | None = None,
              edges: dict | None = None) -> dict | None:
    """The surest clear gain (highest low end of the range, so a small noisy bin can't win) among the numbers the panel shows for this hero, for the share card and description.
    Only full cards (those with a table) and never an all-heroes chart. None when no minute clearly helps."""
    build = ((stats.hero(hero_id) or {}).get("positions") or {}).get(pos) or {}
    hname = stats.hero_meta(hero_id).get("name", "this hero")
    role = None if pos == "all" else f"Position {pos}"
    srcs = _sources(stats, hero_id, build, hname, role, curves, edges)[:SHOWN_CARDS]
    clear = [(b, k, s, item.get("unit")) for k, item, s in srcs if "all heroes" not in s for b in _counted(item) if verdict(b) == "helps"]
    if not clear:
        return None
    b, key, source, unit = max(clear, key=lambda c: c[0]["lo"])
    return {"item": stats.item_name(key), "when": _when(b), "dw": b["dw5"], "n": b["n"], "all_roles": bool(source),
            **({"word": "games"} if (unit or data.count_word()) == "games" else {})}


def numbers_table(item: dict) -> str:
    rows = []
    has_wr = any(b.get("wr") is not None for b in _counted(item))
    for b in _counted(item):
        rng = ""
        if (b.get("n") or 0) < THIN:
            rng = ' <span class="sub">too few to say</span>'
        elif b.get("lo") is not None and b.get("hi") is not None:
            rng = f' <span class="sub">({data.dw_range(b["lo"], b["hi"])})</span>'
        when = _when(b)
        wr = f'<td class="num">{pct(b.get("wr"), 1)}</td>' if has_wr else ""
        rows.append(f'<tr><th scope="row">{when}</th>'
                    f'<td class="num">{data.dwp(b.get("dw5"))}{rng}</td>{wr}'
                    f'<td class="num">{(b.get("n") or 0):,}</td></tr>')
    wr_h = '<th scope="col">Win rate</th>' if has_wr else ""
    return ('<details class="tnums"><summary>See the numbers</summary><div class="tscroll"><table>'
            f'<thead><tr><th scope="col">Bought at</th><th scope="col">ΔW (likely range)</th>{wr_h}'
            f'<th scope="col">{(item.get("unit") or data.count_word()).title()}</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></details>')


def context_row(item: dict) -> str:
    ctx = {c.get("state"): c for c in (item.get("context") or [])}
    cells = [f'<span class="tstate"><span class="sub">{label}</span> {dw_chip(ctx[k])}</span>'
             for k, label in STATES if k in ctx]
    if not cells:
        return ""
    return f'<p class="tctx"><span class="sub">ΔW when you are</span> {"".join(cells)}</p>'


def card(stats: Stats, key: str, item: dict, light: bool = False, source: str = "") -> str:
    """One item card. `item` is a build item row or an all-heroes item file (timing, good_window, context).
    Order: verdict, behind/even/ahead, chart, numbers. `source` says whose games the chart is from, when not this role's."""
    name = stats.item_name(key)
    ov = dict(item)
    ov.setdefault("n", ov.get("buys", 0))
    text = verdict_text(item)
    label = f"{name}: {text} ΔW by the minute bought."
    med = item.get("median_min")
    meta = f'<span class="sub">median buy {minute(med)}</span>' if med is not None else ""
    chart = "" if light else svg_chart(item, label)  # light cards (beyond the first 8) keep the verdict, drop the chart
    body = (chart + numbers_table(item)) if chart else ""
    src = f'<p class="tsrc">{source}</p>' if source else ""
    # a borrowed chart's verdict says whose games it read, so it can't seem to contradict the role's chip beside it
    scope = "All heroes" if "all heroes" in source else "All roles" if source else ""
    shown = f"{scope}: {text[0].lower()}{text[1:]}" if scope else text
    return (f'<article class="tcard" id="timing-{e(key)}"><header class="thead">{item_icon(stats, key, 40)}'
            f'<h3>{e(name)}</h3>{dw_chip(ov)}{meta}</header>'
            f'<p class="tverdict">{e(shown)}</p>{context_row(item)}{src}{body}</article>')


INTRO_DW = ('<p class="tintro">The <b class="g">yellow line is ΔW by the minute you buy</b>: the win chance the item added in '
            'the next 5 minutes. The shaded band is the "good window", where ΔW\'s likely range sits above zero.</p>'
            '<p class="tlegend sub" aria-hidden="true"><span class="k kd">ΔW</span><span class="k kb">likely range</span></p>')

INTRO = ('<p class="tintro">The <b class="g">yellow line is ΔW by the minute you buy</b>: the win chance the item added in the '
         'next 5 minutes. The <b class="gr">grey line is win rate by minute</b>. Win rate drops for late buys mostly because '
         'late buyers are already behind, not because the item got worse. ΔW removes that. The shaded band is the '
         '"good window", where ΔW\'s likely range sits above zero.</p>'
         '<p class="tlegend sub" aria-hidden="true"><span class="k kd">ΔW</span><span class="k kb">likely range</span>'
         '<span class="k kg">win rate</span><span class="k kz">win chance when bought</span></p>')


def from_curve(points: list, bins: list | None = None) -> list[dict]:
    """A site.json hero curve, [[minute, ΔW, low, high, buys], …], as timing buckets. Each bucket keeps its average
    minute ("at"); its edges sit halfway to the next point, unless `bins` (site.json build.curves.edges) has the real
    ones. Tiers as in the export: 100+ solid, 30+ thin."""
    ms = [p[0] for p in points]
    mids = [(a + b) / 2 for a, b in zip(ms, ms[1:])]
    first = ms[0] - (mids[0] - ms[0]) if mids else ms[0] - 2.5
    last = ms[-1] + (ms[-1] - mids[-1]) if mids else ms[-1] + 2.5
    edges = [max(first, 0.0), *mids, last]
    out = [{"from": round(edges[i], 1), "to": round(edges[i + 1], 1), "at": p[0], "n": p[4], "dw5": p[1], "lo": p[2],
            "hi": p[3], "tier": "solid" if p[4] >= data.SOLID else "thin" if p[4] >= data.SHOWN else "too_few"}
           for i, p in enumerate(points)]
    if bins and len(bins) == len(points):
        for b, (lo, hi) in zip(out, bins):
            b.update({"from": lo, "to": b["to"] if hi is None else hi, "edge": [lo, hi]})
    return out


def _sources(stats: Stats, hero_id: str, build: dict, hname: str, role: str | None, curves: dict | None,
             edges: dict | None = None) -> list[tuple]:
    """(key, item, source label) per card. Each item's chart comes from, in order: this role's own timing, the hero's
    curve over all roles, or (path items only) all heroes. The headline chip and behind/even/ahead always stay this
    role's numbers, as in the All items table. `role` is None on the all-roles page (the hero curve is then its own)."""
    rows = [r for r in build.get("items", []) if r.get("key")]
    path = (data.best_path(build) or {}).get("path", [])
    out: list[tuple] = []
    for r in rows:
        if r.get("timing"):
            out.append((r["key"], r, ""))
            continue
        pts = (curves or {}).get(f"{hero_id}:{r['key']}")
        if pts:
            item = {**r, "timing": from_curve(pts, (edges or {}).get(f"{hero_id}:{r['key']}")), "good_window": None, "unit": "buys"}  # site.json curves count raw buys
            label = f"Chart: {e(hname)}, all roles, {sum(p[4] for p in pts):,} buys as a core item." if role else ""
            out.append((r["key"], item, label))
            continue
        f = stats.item_file(r["key"]) if r["key"] in path else None
        if f and f.get("timing"):
            item = {**f, **{k: r[k] for k in ("dw5", "lo", "hi", "n", "median_min", "context") if r.get(k) is not None}}
            out.append((r["key"], item, f"Chart: <b>all heroes</b>. Too few {e(hname)} games with this item."))
    by_key = {x[0]: x for x in out}
    first = [by_key[k] for k in dict.fromkeys(path) if k in by_key]  # a path can repeat an item (Alchemist gifts Scepters)
    rest = sorted((x for x in out if x[0] not in path), key=lambda x: -(x[1].get("n") or 0))
    return first + rest


def render(stats: Stats, hero_id: str, pos: str, curves: dict | None = None, edges: dict | None = None) -> str:
    """`curves` = site.json build.curves.hero_item ("<heroId>:<itemKey>" -> points). Without it, no hero curves."""
    hero = stats.hero(hero_id) or {}
    build = (hero.get("positions") or {}).get(pos) or {}
    hname = stats.hero_meta(hero_id).get("name", "this hero")
    role = None if pos == "all" else f"Position {pos}"  # only named in the source line
    head = ('<h2 id="when-h">When to buy</h2><p class="hbwhat">Does buying an item earlier or later change how much it helps? '
            'Each chart shows the win chance it added by the minute it was bought.</p>')
    note = ""
    srcs = _sources(stats, hero_id, build, hname, role, curves, edges)
    if not srcs:
        return (f'<section class="hbpanel hbblock" id="timing">{head}'
                '<p class="tempty">Not enough games to read timing yet.</p></section>')
    if all("all heroes" in s for _k, _i, s in srcs):
        note = (f'<p class="tnote">Not enough {e(hname)} games to read timing yet. These charts are for '
                f'<b>all heroes</b> who bought each item, so their ΔW can differ from the {e(hname)} build above.</p>')
        srcs = [(k, i, "") for k, i, _s in srcs]
    elif any(s for _k, _i, s in srcs):
        why = (f"{role} has no per-minute numbers of its own for some items" if role
               else f"Some items have too few {hname} games to chart")
        note = (f'<p class="tnote">{e(why)}, so those charts use more games: the line above each chart says whose. '
                f'The ΔW next to each item name and behind / even / ahead are always '
                f'{e(role.lower() if role else hname)}\'s, as in All items.</p>')
    cards = [card(stats, k, i, light=n >= SHOWN_CARDS, source=s) for n, (k, i, s) in enumerate(srcs)]
    has_wr = any(b.get("wr") is not None for _k, i, _s in srcs for b in (i.get("timing") or []))
    shown, more = cards[:SHOWN_CARDS], cards[SHOWN_CARDS:]
    extra = (f'<details class="tmore"><summary>More items ({len(more)})</summary>'
             f'<div class="tgrid">{"".join(more)}</div></details>') if more else ""
    return (f'<section class="hbpanel hbblock" id="timing">{head}{INTRO if has_wr else INTRO_DW}{note}'
            f'<div class="tgrid">{"".join(shown)}</div>{extra}</section>')
