"""Build card (the "at a glance" layer of the 7.42a hero page): header, position tabs, one card.

render(stats, hero_id, pos) -> HTML. Every number comes from the data; a block with no rows is omitted.
ΔW is the headline: the chip comes first and is bigger, win rate and games are `.sub` after it.
"""
from __future__ import annotations

import re

from html import escape as e
from itertools import groupby

from herobuild import data
from herobuild.data import POS_NAME, Stats

TIERS = (10, 15, 20, 25)
THIN = 100
BEHIND_MARGIN = 1.5


def pos_href(slug: str, pos: str, default: str) -> str:
    """Default position -> /heroes/<slug>/, 'all' (when not default) -> .../all/, others -> .../pos-<n>/."""
    if pos == default:
        return f"/heroes/{slug}/"
    if pos == "all":
        return f"/heroes/{slug}/all/"
    return f"/heroes/{slug}/pos-{pos}/"


# --- small pieces --------------------------------------------------------------
def _link(build: dict, key: str) -> str:
    """#timing-<key> only when that item row has timing data, else #items (contract with the other parts)."""
    row = data.item_row(build, key)
    return f"#timing-{key}" if row and row.get("timing") else "#items"


def _icon(stats: Stats, build: dict, key: str, size: int = 44) -> str:
    return f'<a class="hbi" href="{e(_link(build, key))}">{data.item_icon(stats, key, size)}</a>'


def _at(seq: list | None, i: int):
    return seq[i] if seq and i < len(seq) else None


def _step(stats: Stats, build: dict, key: str, when: str, chip: str, extra: str = "") -> str:
    # chip first (headline), then the quiet minute
    return (f'<li class="hbstep">{_icon(stats, build, key)}'
            f'<span class="hbname">{e(stats.item_name(key))}</span>'
            f'{chip}<span class="sub num">{e(when)}</span>{extra}</li>')


def _block(cls: str, title: str, inner: str) -> str:
    return f'<div class="hbphase {cls}"><h3>{e(title)}</h3>{inner}</div>' if inner else ""


def _collapse(keys: list[str]) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    for k in keys:
        if out and out[-1][0] == k:
            out[-1] = (k, out[-1][1] + 1)
        else:
            out.append((k, 1))
    return out


def _start(stats: Stats, build: dict) -> str:
    sets = (build.get("starting_items") or {}).get("sets") or []
    if not sets:
        return ""
    s = sets[0]
    icons = "".join(
        f'<span class="hbx">{data.item_icon(stats, k, 36)}'
        + (f'<span class="hbmul num">×{c}</span>' if c > 1 else "") + "</span>"
        for k, c in _collapse(s.get("items", [])))
    lane = ""
    if s.get("lane_dw") is not None:
        if (s.get("n") or 0) < data.SHOWN:
            lane = '<span class="hblane">Win chance from lane: <span class="dwchip v-thin">too few games</span></span>'
        else:
            lane = (f'<span class="hblane">Win chance from lane <span class="dwchip v-unsure" title="No likely range for this number yet">'
                    f'<b class="num">{e(data.dwp(s["lane_dw"]))}</b> no range yet</span></span>')
    sub = f'<span class="sub num">{s.get("n", 0):,} games · {e(data.pct(s.get("wr"), 1))} win</span>'
    return _block("start", "Start", f'<div class="hbicons">{icons}</div>{lane}{sub}')


def _simple_list(stats: Stats, build: dict, rows: list[dict], cls: str, title: str, top: int, note: bool) -> str:
    """The `top` most bought early items or boots, each tagged, plus the best-ΔW choice when it is another one
    (tagged "Best ΔW" only when it clearly helps and nothing shown is higher)."""
    if not rows:
        return ""
    # chip uses the item's own row so each item has one ΔW on the page (the early table keeps its early-buy sample)
    own = {r["key"]: data.item_row(build, r["key"]) or r for r in rows}
    most = max(rows, key=lambda r: r.get("n", 0))
    # same guards as a verdict plus a share floor, so a rarely bought choice never gets the "best" tag
    floor = max(data.SOLID, sum(r.get("n", 0) for r in rows) * data.ITEM_MIN_RATE / 100)
    ok = [r for r in rows if r.get("n", 0) >= floor and own[r["key"]].get("dw5") is not None]
    best = max(ok, key=lambda r: own[r["key"]]["dw5"]) if len(ok) > 1 else None
    shown = rows[:top] + ([best] if best and best not in rows[:top] else [])
    # "Best" is a claim: only on a clear help that no shown number (too-few rows have none) beats
    tagged = best is not None and data.verdict(own[best["key"]]) == "helps" and not any(
        data.verdict(own[r["key"]]) != "thin" and own[r["key"]]["dw5"] > own[best["key"]]["dw5"] for r in shown)
    items = ""
    for r in shown:
        tags = [t for t, hit in (("Most bought", r is most), ("Best ΔW", tagged and r is best)) if hit]
        tag = f'<span class="hbslot">{" · ".join(tags)}</span>' if tags else ""
        items += _step(stats, build, r["key"], data.buy_minute_text(build, r), data.dw_chip(own[r["key"]]), tag)
    foot = ""
    if note and any(data.verdict(own[r["key"]]) == "hurts" for r in shown):
        foot = ('<p class="hblabel">A red <span class="vm vm-hurts" aria-hidden="true">✗</span> cross means win chance tended to drop in the 5 minutes after the buy. '
                "It doesn't mean buy nothing: compare the choices.</p>")
    if any(data.buy_minute(build, r)[1] for r in shown):
        foot += f'<p class="hblabel">{e(data.AVG_NOTE)}</p>'
    return _block(cls, title, f'<ul class="hbsteps">{items}</ul>{foot}')


def _path_html(stats: Stats, build: dict, p: dict, label: str, hidden: bool, pid: str) -> str:
    steps = []
    in_order = p.get("n", 0) >= data.SOLID
    for i, key in enumerate(p["path"]):
        own = {"n": p.get("n", 0), "dw5": _at(p.get("dw5"), i), "lo": _at(p.get("dw5_lo"), i), "hi": _at(p.get("dw5_hi"), i)}
        row = own if in_order else (data.item_row(build, key) or own)
        if steps:
            steps.append('<li class="hbarrow" aria-hidden="true">→</li>')
        steps.append(_step(stats, build, key, data.minute(_at(p.get("avg_min"), i)) + " avg", data.dw_chip(row)))
    thin = '<span class="hbthin">Thin data</span>' if p.get("n", 0) < THIN else ""
    exact = "" if in_order else '<span class="sub">each item\'s own ΔW (too few games for this exact order)</span> '
    foot = (f'<p class="hbfoot">{exact}'
            f'<span class="hbpick num">picked in <b>{e(data.pct(data.path_share(build, p)))}</b> of games '
            f'({p.get("n", 0):,})</span> <span class="sub num">{e(data.pct(p.get("wr"), 1))} win</span> {thin}</p>')
    h = " hidden" if hidden else ""
    return (f'<div class="hbpath" id="{pid}"{h}><p class="hblabel">{e(label)}</p>'
            f'<ol class="hbsteps hbcore">{"".join(steps)}</ol>{foot}</div>')


def _too_few_core(stats: Stats, build: dict, thin_role: bool = False) -> str:
    """Early data: no path has SHOWN+ games, so list the most bought core items instead of a made-up build.
    A thin role always lands here: its paths are built from Too-few-games steps."""
    rows = sorted((r for r in build.get("items", []) if stats.item(r["key"]).get("is_core")), key=lambda r: -r["n"])[:4]
    what = "a build" if thin_role else "a core build"
    if not rows:
        return _block("core", "Core", f'<p class="hblabel">Not enough games for {what} yet.</p>')
    lead = ("Not enough games for a build yet. Most bought core items so far:" if thin_role
            else "Not enough games for a full core build yet. Most bought core items so far:")
    lis = "".join(f'<li class="hbstep">{_icon(stats, build, r["key"])}<span class="hbname">{e(stats.item_name(r["key"]))}</span>'
                  f'{data.dw_chip(r)}<span class="sub num">{r["n"]:,} buys · {e(data.minute(r.get("median_min")))}</span></li>'
                  for r in rows)
    return _block("core", "Core", f'<p class="hblabel">{lead}</p><ul class="hbsteps">{lis}</ul>')


def _core(stats: Stats, build: dict, uid: str) -> str:
    best, most = data.best_path(build), data.most_played_path(build)
    if not best:
        return ""
    if (most or best)["n"] < data.SHOWN:
        return _too_few_core(stats, build)
    how = []
    if any(p.get("n", 0) >= data.SOLID for p in (best, most or best)):
        how.append("The chips on a path count only games with this exact order, so an item can say \"not sure yet\" "
                   "here and \"clearly helps\" elsewhere on the page, where all its buys count.")
    how.append(data.parts_note(stats.meta))
    how.append(data.PATH_NOTE)
    how = "".join(f'<p class="hblabel">{e(h)}</p>' for h in how if h)
    parts = f'<details class="hbhow"><summary>How we count</summary>{how}</details>' if how else ""
    repeat = data.repeat_note([best, most])
    if repeat:
        parts = f'<p class="hblabel">{e(repeat)}</p>' + parts
    if not most or most["path"] == best["path"]:
        return _block("core", "Core", _path_html(stats, build, best, "Most played and best-supported", False, f"{uid}-best")
                      + parts)
    toggle = (f'<div class="hbtoggle" role="group" aria-label="Core path"><button type="button" aria-pressed="true" '
              f'data-show="{uid}-best">Best-supported path</button><button type="button" aria-pressed="false" '
              f'data-show="{uid}-most">Most played</button></div>')
    body = (toggle + _path_html(stats, build, best, "Best-supported path", False, f"{uid}-best")
            + _path_html(stats, build, most, "Most played", True, f"{uid}-most"))
    return _block("core", "Core", f'<div data-hbtog>{body}</div>{parts}')


def _reason(stats: Stats, row: dict) -> str:
    """When to pick this item, in plain words."""
    ctx = {c.get("state"): c for c in row.get("context") or []}
    b, a = ctx.get("behind"), ctx.get("ahead")
    if b and a and b.get("dw5") is not None and a.get("dw5") is not None and b["dw5"] >= a["dw5"] + BEHIND_MARGIN:
        return "best when you are behind"
    best = data.vs_entries(row, "best", solid_only=True)   # a reason in words needs a solid sample
    names = [stats.hero_meta(str(v.get("hero"))).get("name") for v in best]
    names = [n for n in names if n]
    if names:
        return "best against " + ", ".join(names)
    if (row.get("avg_min") or 0) > 30:
        return "a late-game buy (30+ min)"
    return "fits many games"


def then_rows(stats: Stats, build: dict, path: dict | None) -> list[dict]:
    """Extra items outside the core path: solid sample, bought in enough games, best ΔW first (max 3)."""
    return [r for r in data.situational(build, stats, exclude=set(path["path"]) if path else set())
            if r.get("n", 0) >= data.SOLID and (r.get("buy_rate") or 0) >= data.ITEM_MIN_RATE][:3]


def _then_li(stats: Stats, build: dict, r: dict) -> str:
    # every number carries its label, so the row reads without the column headers of a table
    return (f'<li class="hbnext">{_icon(stats, build, r["key"])}<div class="hbnext-t">'
            f'<span class="hbname">{e(stats.item_name(r["key"]))}</span>'
            f'<span class="hbnext-n"><span class="hbnext-l">Win chance added</span>{data.dw_chip(r)}</span>'
            f'<span class="hbnext-n"><span class="hbnext-l">Bought in</span><span>'
            + (f'{data.NEW_SMALL}, {data.plural(r["n"], "buys")}' if stats.is_new(r["key"]) else
               f'<b class="num">{e(data.pct(r.get("buy_rate")))}</b> of games') + '</span></span>'
            f'<span class="hbnext-n"><span class="hbnext-l">When</span>{e(_reason(stats, r))}</span></div></li>')


def _then(stats: Stats, build: dict, path: dict | None) -> str:
    rows = then_rows(stats, build, path)
    if not rows:
        return ""
    return _block("then", "After the core", f'<ul class="hbnexts">{"".join(_then_li(stats, build, r) for r in rows)}</ul>')


def _answer(stats: Stats, build: dict, path: dict | None, guide: str = "") -> str:
    """"What do I build" in one line, from the same order and late items as the quick guide. "" on thin data."""
    if not path or not path.get("path") or path.get("n", 0) < data.SHOWN:
        return ""
    # say a name once: the same item bought again gets a count, an upgrade (Dagon 1, 2, 3) does not
    mins = path.get("avg_min") or []
    runs, i = [], 0
    for name, g in groupby(path["path"], key=stats.item_name):
        ks = list(g)
        m = _at(mins, i)
        runs.append(name + (f" ×{len(ks)}" if len(ks) > 1 and len(set(ks)) == 1 else "")
                    + (f" (~{round(m)} min avg)" if m is not None else ""))
        i += len(ks)
    text = " → ".join(runs)
    late = [stats.item_name(r["key"]) for r in then_rows(stats, build, path)]
    if late:
        # name every item the quick guide's "Late: pick one" step shows
        text += ", then " + (", ".join(late[:-1]) + " or " if len(late) > 1 else "") + late[-1]
    # a popular order is not the same as a proven one: say so when no step's range is clearly above zero
    proven = any(data.verdict(row) == "helps" for _k, row, _i, _o in _core_rows(build, path))
    hedge = " · no item in it clearly helps yet" if not proven else ""
    gift = " · extra Scepters go to teammates" if data.repeat_note([path]) else ""
    link = f' <a href="{e(guide)}">See the quick guide</a>' if guide else ""
    return (f'<p class="hbanswer hud">Quick build: <b>{e(text)}</b> <span class="sub num">'
            f'({path["n"]:,} games with this core order{hedge}{gift}). {e(PATH_LINE)}</span>{link}</p>')


PATH_LINE = "Minutes marked avg are the average in those games, not the middle buy of all buys."


# --- answer bar (top of the Build overview): what to build next, when, why, how sure ------------------------------
STATES = (("behind", "Behind", "over 3k net worth behind"), ("even", "Even", "within 3k net worth"),
          ("ahead", "Ahead", "over 3k net worth ahead"))


def _states(item: dict | None) -> str:
    """Behind / even / ahead for one item (its own buys, all orders). "Most" (mark and sentence) only when the top
    range sits above every other judged state's; above just one, the sentence names that pair; else they look alike."""
    ctx = {c.get("state"): c for c in (item or {}).get("context") or [] if c.get("dw5") is not None}
    if not ctx:
        return ""
    lis, said = [], ""
    ok = [(s, c) for s, c in ctx.items() if data.verdict(c) != "thin"]
    top = max(ok, key=lambda sc: sc[1]["dw5"]) if ok else None
    others = [(s, c) for s, c in ok if c is not top[1]] if top and data.verdict(top[1]) == "helps" else []
    below = [s for s, c in others if top[1]["lo"] > c["hi"]]
    clear = bool(below) and len(below) == len(others)
    for state, label, rule in STATES:
        c = ctx.get(state)
        if not c:
            lis.append(f'<li class="v-thin"><span class="gs-l"><b>{label}</b></span><span class="gs-n">no data</span></li>')
            continue
        v = data.verdict(c)
        mark = " top" if clear and top[0] == state else ""
        lis.append(f'<li class="v-{v}{mark}" title="{e(rule)}"><span class="gs-l"><b>{label}</b></span>{data.dw_chip(c)}'
                   f'<span class="gs-n">{data.plural(c.get("n", 0) or 0, "buys")}</span></li>')
    if clear:
        said = {"behind": "Adds the most when bought while behind.", "even": "Adds the most when the game is even.",
                "ahead": "Adds the most when bought while ahead."}.get(top[0], "")
    elif below:  # beats some states, not all: name only those
        name = {"behind": "behind", "even": "when even", "ahead": "ahead"}
        said = f"Adds more {name[top[0]]} than {' and '.join(name[s] for s in below)}."
    elif len(ok) >= 2:
        said = "The ranges overlap, so no game state clearly stands out."
    else:
        said = "Too few games to split by game state yet."
    return (f'<div><p class="ans-h">When you buy it (net worth gap 3k)</p><ul class="gs">{"".join(lis)}</ul>'
            f'<p class="gs-say">{e(said)}</p></div>')


def _why(row: dict, item: dict | None, in_order: bool, n: int) -> str:
    """One plain sentence on why this item, from the numbers on its chip. Linked to, never "causes"."""
    v = data.verdict(row)
    where = f"in games with this exact order ({n:,})" if in_order else f"across all its buys ({row.get('n', 0) or 0:,})"
    if v == "thin":
        return f"Too few games to say if it helps yet ({row.get('n', 0) or 0:,})."
    rng = f'likely {data.dw_range(row["lo"], row["hi"])}'
    lead = {"helps": "Clearly helps:", "unsure": "Not sure yet:", "hurts": "Clearly hurts:"}[v]
    text = f'<b>{lead}</b> linked to <b class="num">{e(data.dwp(row.get("dw5")))}</b> win chance in the next 5 minutes.'
    if v == "unsure":
        text += " The range crosses zero, so treat it as a common choice, not a proven one."
    if v == "hurts":
        text += " Win chance tended to drop after it: compare the other options below."
    win = _window_text(item)
    if win:
        text += f" {e(win)}"
    return f'{text}<span class="ans-basis num">{e(rng[0].upper() + rng[1:])}, {e(where)}.</span>'


def _window_text(item: dict | None) -> str:
    """"Best bought before 18 min." from the item's timing bins (SOLID buys only), else ""."""
    if not item or data.verdict(item) == "thin":
        return ""
    win = data.good_window(item)
    lo, to = win.get("from"), win.get("to")
    if to is None:
        return ""
    last = max((b.get("to") or 0 for b in item.get("timing") or []), default=0)
    if last and to >= last:
        return f"Clearly helps when bought from {lo} min on." if lo else "Clearly helps whenever it is bought."
    return f"Clearly helps when bought between {lo} and {to} min." if lo else f"Clearly helps when bought before {to} min."


def _rail_item(stats: Stats, build: dict, key: str, back: str, pages: set | None) -> str:
    href = item_href(key, back) if pages is None or key in pages else _link(build, key)
    return (f'<a class="r-i" href="{e(href)}">{data.item_icon(stats, key, 40, "")}'
            f'<span class="r-n">{e(stats.item_name(key))}</span></a>')


def _rail(stats: Stats, build: dict, path: dict, back: str, pages: set | None) -> str:
    """Start, then each core step with its minute and chip, then the late picks. --i staggers the reveal."""
    lis = []
    sets = (build.get("starting_items") or {}).get("sets") or []
    if sets and sets[0].get("items"):
        icons = "".join(data.item_icon(stats, k, 34) for k, _c in _collapse(sets[0]["items"]))
        lis.append(f'<li><span class="r-k"><b>Start</b></span><span class="r-icons">{icons}</span></li>')
    for i, (key, row, _item, _own) in enumerate(_core_rows(build, path)):
        m = _at(path.get("avg_min"), i)
        when = f" · ~{round(m)} min avg" if m is not None else ""
        now = " now" if i == 0 else ""
        lis.append(f'<li class="r-core{now}"><span class="r-k num"><b>Core {i + 1}</b>{e(when)}</span>'
                   f'{_rail_item(stats, build, key, back, pages)}{data.dw_chip(row)}</li>')
    late = then_rows(stats, build, path)
    if late:
        nm = [stats.item_name(r["key"]) for r in late]
        names = nm[0] if len(nm) == 1 else ", ".join(nm[:-1]) + " or " + nm[-1]
        icons = "".join(data.item_icon(stats, r["key"], 34) for r in late)
        lis.append(f'<li class="r-late"><span class="r-k"><b>Late</b> · pick one</span><span class="r-icons">{icons}</span>'
                   f'<span class="r-n sub">{e(names)}</span></li>')
    lis = [li.replace("<li", f'<li style="--i:{i}"', 1) for i, li in enumerate(lis)]
    return f'<ol class="rail" aria-label="Build order">{"".join(lis)}</ol>'


def _evidence(cells: list[tuple[str, str, str]]) -> str:
    return '<dl class="ev">' + "".join(f'<div><dt>{e(k)}</dt><dd class="{c}">{e(v)}</dd></div>' for k, v, c in cells) + "</dl>"


def _confidence(rows: list[tuple[str, dict, dict | None, bool]], path: dict) -> tuple[str, str]:
    """(how sure, class) for a core order: how many steps clearly help, or thin data under 100 games."""
    if path.get("n", 0) < THIN:
        return "Thin data: under 100 games in this order", "thin"
    helps = sum(data.verdict(r) == "helps" for _k, r, _i, _o in rows)
    if helps:
        return f"{helps} of {len(rows)} core items clearly help", "ok"
    return "No core item clearly helps yet", "thin"


def helping_path(build: dict, pos: str) -> dict | None:
    """The page's core order, only when at least one of its steps clearly helps and it isn't thin data."""
    path = data.page_path(build, pos)
    return path if path and _confidence(_core_rows(build, path), path)[1] == "ok" else None


def preview(stats: Stats, build: dict, pos: str, back: str, pages: set | None = None) -> str:
    """The home page's build preview for one hero: the same rail and evidence as the hero page's answer bar (start,
    core 1-3 with minute and ΔW, late picks; games, role, patch, confidence). "" when the answer bar would say
    there's no order to show yet (thin role, no path, or under SHOWN games)."""
    path = data.page_path(build, pos)
    if not path:
        return ""
    conf, cls = _confidence(_core_rows(build, path), path)
    ev = _evidence([("Games, this order", f"{path.get('n', 0):,} of {build.get('games') or 0:,}", ""),
                    ("Role", POS_NAME.get(pos, "All roles"), ""), ("Patch", str(stats.meta.get("patch", "")), ""),
                    ("Confidence", conf, cls)])
    return _rail(stats, build, path, back, pages) + ev


def answer_bar(stats: Stats, build: dict, pos: str, back: str, pages: set | None = None, thin_role: bool = False,
               role_games: int | None = None, all_roles: bool = False) -> str:
    """The first answer on a hero's Build page: the next item after the start, when, why, behind/even/ahead, the
    build as a rail, and the evidence (games, role, patch, confidence). Says plainly when data is too thin.
    thin_role: this role has too few games. With all_roles (the role has no data block of its own), the build shown is
    the all-roles one, labelled as such; without it the role's own thin block never names an order (like the quick
    build). role_games = this role's games."""
    path = data.best_path(build)
    most = data.most_played_path(build)
    role = POS_NAME.get(pos, "All roles")
    patch, rank = str(stats.meta.get("patch", "")), str(stats.meta.get("rank_floor", ""))
    games = build.get("games") or 0
    thin_note = ""
    if thin_role and all_roles:
        thin_note = (f'<p class="thinbox"><b>All roles combined.</b> Only {data.plural(int(role_games or 0), "games")} as '
                     f'{e(role.lower())}, too few for a build of its own. Treat this as a starting point.</p>')
        role = f"All roles ({role.lower()} has too few games)"
    if not path or not path.get("path") or (most or path)["n"] < data.SHOWN or (thin_role and not all_roles):
        rows = sorted((r for r in build.get("items", []) if stats.item(r["key"]).get("is_core")), key=lambda r: -r["n"])[:3]
        if not rows:
            return ""
        lis = "".join(f'<li style="--i:{i}"><span class="r-k num"><b>Most bought</b> · {r["n"]:,} buys</span>'
                      f'{_rail_item(stats, build, r["key"], back, pages)}{data.dw_chip(r)}</li>' for i, r in enumerate(rows))
        ev = _evidence([("Games", f"{games:,}", ""), ("Role", role, ""), ("Patch", patch, ""), ("Rank", rank, ""),
                        ("Confidence", "Too few games for a build", "thin")])
        return (f'<section class="ans-wrap" aria-labelledby="ans-h"><div class="wrap"><div class="ans hud">'
                f'<div><p class="ans-k" id="ans-h"><b>Not enough games for a build yet</b></p>'
                f'<p class="thinbox">Only {data.plural(games, "games")}{" as " + e(role.lower()) if thin_role else ""} so far, too few to name an order with any confidence. '
                f'These are the core items players buy most. Numbers will firm up as games come in.</p></div>'
                f'<ol class="rail" aria-label="Most bought core items">{lis}</ol>{ev}</div></div></section>')
    rows = _core_rows(build, path)
    key, row, item, in_order = rows[0]
    m = _at(path.get("avg_min"), 0)
    href = item_href(key, back) if pages is None or key in pages else _link(build, key)
    when = (f'<span class="ans-when num">by ~{round(m)} min avg <span>(average in games with this core order)</span></span>'
            if m is not None else "")
    conf, cls = _confidence(rows, path)
    order = "best-supported order" if most and most["path"] != path["path"] else "most played order"
    ev = _evidence([(f"Games, {order}", f"{path.get('n', 0):,} of {games:,}", ""), ("Role", role, ""),
                    ("Patch", patch, ""), ("Rank", rank, ""), ("Confidence", conf, cls)]
                   # the order's record, only with enough games, and never without why it runs high
                   + ([("Won with this order", f"{data.pct(path.get('wr'), 1)} (runs high: winning games finish builds more)",
                        "long")] if path.get("n", 0) >= THIN and path.get("wr") is not None else []))
    side = _states(item)
    return (f'<section class="ans-wrap" aria-labelledby="ans-h"><div class="wrap"><div class="ans hud">'
            f'<div><p class="ans-k" id="ans-h"><b>Build next</b>, after your starting items</p>{thin_note}'
            f'<div class="ans-next"><a href="{e(href)}" tabindex="-1" aria-hidden="true">{data.item_icon(stats, key, 72).replace('loading="lazy"', 'fetchpriority="high"', 1)}</a>'
            f'<p class="ans-item"><a href="{e(href)}">{e(stats.item_name(key))}</a>{when}</p></div>'
            f'<p class="ans-why">{data.dw_chip(row, big=True)} {_why(row, item, in_order, path.get("n", 0))}</p>'
            f'</div>'
            f'{_rail(stats, build, path, back, pages)}'
            f'<div class="ans-side">{side}</div>{ev}'
            f'<p class="ans-more">ΔW = win chance gained in the 5 minutes after a buy, compared with where you already were. '
            f'It shows what tends to go with winning, not a guarantee. <a href="/how-dw-works/">How ΔW works</a></p>'
            f'</div></div></section>')


def _one_row_per_item(rows: list[tuple[str, int | None]]) -> list[tuple[str, int | None]]:
    """Levels of one item ("Dagon 1", "Dagon 2") become one row, "Dagon", and a repeat buy gets a count as in the
    page's quick build line. Each keeps its first minute."""
    groups: dict = {}
    for name, minute in rows:
        groups.setdefault(re.sub(r" \d$", "", name), []).append((name, minute))
    out = []
    for base, got in groups.items():
        name, minute = got[0]
        if len(got) > 1:
            name = f"{name} ×{len(got)}" if len({n for n, _m in got}) == 1 else base
        out.append((name, minute))
    return out


def share_facts(stats: Stats, build: dict, pos: str) -> dict | None:
    """What the page's share card says: the quick build's core order with each item's average minute, and the games
    behind it. None where the page names no order (the same rule as preview)."""
    path = data.best_path(build)
    most = data.most_played_path(build)
    if (not path or not path.get("path") or (most or path)["n"] < data.SHOWN
            or data.is_thin_role(pos, build.get("games"))):
        return None
    mins = [_at(path.get("avg_min"), i) for i in range(len(path["path"]))]
    return {"role": POS_NAME.get(pos, "All roles"), "games": path.get("n", 0),
            "items": _one_row_per_item([(stats.item_name(k), None if m is None else round(m))
                                        for k, m in zip(path["path"], mins)])}


ATTR_KEY = "special_bonus_attributes"
MAX_LEVELS = 16


def skill_kind(stats: Stats, key: str) -> str:
    """'attributes' | 'talent' | 'ability' for one level-up key (real keys, v1.2)."""
    if key == ATTR_KEY:
        return "attributes"
    if stats.ability(key).get("is_talent") or str(key).startswith("special_bonus"):
        return "talent"
    return "ability"


def skill_icon(stats: Stats, key: str, size: int = 30) -> str:
    """Icon for one level-up: ability icon, a 'T' chip (name in title/label) or a '+Stats' chip."""
    kind = skill_kind(stats, key)
    if kind == "attributes":
        return '<span class="aicon hbchip stats" role="img" aria-label="Stats" title="Stats">+Stats</span>'
    if kind == "talent":
        nm = e(stats.ability(key).get("name") or str(key))
        return f'<span class="aicon hbchip talent" role="img" aria-label="Talent: {nm}" title="{nm}">T</span>'
    return data.ability_icon(stats, key, size)


def skill_tag(stats: Stats, key: str) -> str:
    """The choice in words: 'ability', the talent name, or '+Stats' (used at talent levels)."""
    kind = skill_kind(stats, key)
    if kind == "attributes":
        return "+Stats"
    if kind == "talent":
        return stats.ability(key).get("name") or str(key)
    return "skill instead"


def pct_text(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "–"
    return "<1%" if 0 < v < 0.5 else f"{v:.0f}%"


def _talent_lines(sb: dict) -> str:
    rows = {r.get("level"): r for r in sb.get("talent_levels") or [] if isinstance(r, dict)}
    lis = []
    for lvl in TIERS:
        r = rows.get(lvl)
        if not r:
            continue
        if lvl >= 20 and (r.get("n") or 0) < 100:
            continue
        parts = [("ability", r.get("ability")), ("talent", r.get("talent")), ("stats", r.get("attributes"))]
        vals = [v if isinstance(v, (int, float)) else 0 for _, v in parts]
        top = vals.index(max(vals))
        txt = " · ".join(
            (f"<b>{name} {pct_text(v)}</b>" if i == top else f"{name} {pct_text(v)}")
            for i, ((name, _), v) in enumerate(zip(parts, vals)))
        lis.append(f'<li class="hbtlv num">Level {lvl}: {txt}</li>')
    return f'<ul class="hbtlvs">{"".join(lis)}</ul>' if lis else ""


def _maxfirst(stats: Stats, build: dict) -> str:
    mx = ((build.get("skill_builds") or {}).get("max_order") or [{}])[0].get("order") or []
    if not mx:
        return ""
    steps = '<span aria-hidden="true">›</span>'.join(
        f'<span class="hbmax-i">{skill_icon(stats, k, 36)}{e(stats.ability(k)["name"])}</span>' for k in mx)
    return f'<p class="hbmax"><b>Max first:</b>{steps}</p>'


# the skill grid's key: what the gold boxes, "T" and a skill icon at a talent level mean
SKILL_KEY = ('<p class="hblabel hbskey">Gold boxes are talent levels. <span class="aicon hbchip talent" aria-hidden="true">T</span> '
             '= took the talent (named under it). A skill icon there = put the point into a skill instead.</p>')


def _skills(stats: Stats, build: dict) -> str:
    sb = build.get("skill_builds") or {}
    orders = sb.get("orders") or []
    levels = (orders[0].get("levels") or []) if orders else data.modal_levels(build, MAX_LEVELS)
    if not levels:
        return ""
    note = "" if orders else '<p class="hblabel">Most common pick at each level (not enough games for one exact order yet).</p>'
    cells = []
    for i, k in enumerate(levels[:MAX_LEVELS], 1):
        tier = i in TIERS
        tag = f'<span class="hbctag">{e(skill_tag(stats, k))}</span>' if tier else ""
        cells.append(f'<li class="hblvl{" lvtier" if tier else ""}">{skill_icon(stats, k, 30)}'
                     f'<span class="sub num">{i}</span>{tag}</li>')
    mxs = _maxfirst(stats, build)
    strip = f'<ol class="hblvls">{"".join(cells)}</ol>' if cells else ""
    return _block("skills", "Skill build", mxs + note + strip + (SKILL_KEY if strip else "") + _talent_lines(sb))


def _talents(stats: Stats, build: dict) -> str:
    tiers = {t.get("level"): t for t in (build.get("skill_builds") or {}).get("talents") or []}
    lis = []
    for lvl in TIERS:
        opts = (tiers.get(lvl) or {}).get("options") or []
        if not opts:
            continue
        o = max(opts, key=lambda x: x.get("share", 0))
        chip = data.dw_chip(o) if o.get("dw5") is not None else ""
        lis.append(f'<li><span class="hblv num">{lvl}</span><span class="hbtal">{e(stats.ability(o["ability"])["name"])}</span>'
                   f'{chip}<span class="sub num">{e(data.pct(o.get("share")))}</span>{data.FEW if (o.get("n") or 0) < data.SHOWN else ""}</li>')
    return _block("talents", "Talents", f'<ul class="hbtals">{"".join(lis)}</ul>') if lis else ""


def _facet_name(stats: Stats, fid) -> str:
    entry = (stats.const.get("facets") or {}).get(str(fid))
    if isinstance(entry, dict):
        entry = entry.get("name")
    return str(entry) if entry else f"Facet {fid}"


def _facets(stats: Stats, build: dict) -> str:
    fs = build.get("facets") or []
    if not fs:
        return ""
    chips = "".join(f'<li class="hbfacet">{e(_facet_name(stats, f.get("id")))} '
                    f'<span class="sub num">{e(data.pct(f.get("share")))}</span></li>' for f in fs)
    return f'<ul class="hbfacets" aria-label="Facets">{chips}</ul>'


STATE_WORD = {"behind": "behind", "even": "the game is even", "ahead": "ahead"}


def _summary(stats: Stats, build: dict, path: dict | None) -> str:
    if not path or not path.get("path"):
        return ""
    key = path["path"][0]
    first = f"{stats.item_name(key)} first"
    mins = _at(path.get("avg_min"), 0)
    if mins is not None:
        first += f", done by {round(mins)} min avg in games with this core order"
    row = data.item_row(build, key) or {}
    # same number as the first chip in the core card: this order's ΔW when the path has SOLID+ games
    shown = ({"n": path.get("n", 0), "dw5": _at(path.get("dw5"), 0), "lo": _at(path.get("dw5_lo"), 0),
              "hi": _at(path.get("dw5_hi"), 0)} if path.get("n", 0) >= data.SOLID else row)
    where = ""
    if shown.get("dw5") is not None:
        sure = "" if data.verdict(shown) != "thin" else ", too few games to be sure"
        where = " in this build" if shown is not row else ""
        first += f" ({data.dwp(shown['dw5'])} ΔW{where}{sure})"
    parts = [first + "."]
    ctx = [c for c in row.get("context") or [] if c.get("dw5") is not None and data.verdict(c) == "helps"]
    if ctx:
        top = max(ctx, key=lambda c: c["dw5"])
        parts.append(f"It clearly helps when bought while {STATE_WORD.get(top['state'], top['state'])} "
                     f"({data.dwp(top['dw5'])}).")
    win = data.good_window(row)
    lo_m, to = win.get("from"), win.get("to")
    last = max((b.get("to") or 0 for b in row.get("timing") or []), default=None)
    if to is not None and last and to >= last:
        parts.append(f"Clearly helps when bought from {lo_m} min on." if lo_m else "Clearly helps whenever it is bought.")
    elif to is not None:
        parts.append(f"Clearly helps when bought between {lo_m} and {to} min." if lo_m else f"Best bought before {to} min.")
    if len(parts) > 1 and where:  # later sentences use the item across all builds, not this exact order
        rest = " ".join(parts[1:])
        parts = [parts[0], "Across all builds: " + rest[0].lower() + rest[1:]]
    return f'<p class="hbsum">{e(" ".join(parts))}</p>'


# --- page parts ----------------------------------------------------------------
def _header(stats: Stats, hid: str, block: dict, pos: str = "all", answer: str = "") -> str:
    hm = stats.hero_meta(hid)
    name = hm.get("name", f"Hero {hid}")
    img = f'<img class="hbport" src="{e(hm["img"])}" alt="" width="96" height="54">' if hm.get("img") else ""
    bits = [f"Patch {stats.meta.get('patch', '')}", str(stats.meta.get("rank_floor", "")),
            data.plural(block.get("games", 0), "games").replace(" ", "\xa0") + ("" if pos == "all" else f" as {POS_NAME.get(pos, 'this role').lower()}")]
    line = " · ".join(b for b in bits if b.strip())
    return (f'<section class="hbhead">{img}<div><h1>{e(name)} build</h1>{answer}<p class="hbmeta">{e(line)}</p>'
            f'<p class="hbtag">We rank by win chance added (ΔW), not win rate.</p></div></section>')


def _thin_banner(pos: str, games: int) -> str:
    role = POS_NAME.get(pos, "this role").lower()
    return (f'<p class="hbearly hbthin-note"><strong>Few games in this role: numbers are rough.</strong> '
            f'{data.plural(int(games), "games")} as {e(role)} so far.</p>')


def _early(block: dict, pos: str = "all") -> str:
    """One rule for thin data: a thin role gets the "numbers are rough" banner, a thin hero the "Early data" note."""
    g = block.get("games")
    if not isinstance(g, (int, float)):
        return ""
    if data.is_thin_role(pos, g):
        return _thin_banner(pos, g)
    if g < data.THIN_ROLE:
        return (f'<p class="hbearly">Early data: {data.plural(int(g), "games")} so far. '
                f'Numbers will firm up as more 7.42a games come in.</p>')
    return ""


def _thin_tab(href: str, p: str, games: int, cur: bool) -> str:
    c = ' aria-current="page"' if cur else ""
    return f'<a class="hbpos-thin" href="{e(href)}"{c}>{e(POS_NAME.get(p, f"pos {p}"))} · {data.plural(int(games), "games")}</a>'


def _tabs(stats: Stats, hid: str, hero: dict, pos: str, sub: str = "") -> str:
    """Role tabs. Thin roles (exported with few games, or with games but no export block) get a muted
    "<role> · X games" tab (e.g. "Hard support · 65 games"); a role page that does not exist yet links to its overview, never a sub-page."""
    slug = stats.hero_meta(hid).get("slug", hid)
    default = data.default_position(hero)
    links = []
    for p, blk in data.positions(hero):
        href = pos_href(slug, p, default) + sub
        if data.is_thin_role(p, blk.get("games")):
            links.append(_thin_tab(href, p, blk.get("games") or 0, p == pos))
            continue
        label = POS_NAME.get(p, f"Pos {p}") + ("" if p == "all" else f" {round(blk.get('share', 0))}%")
        cur = ' aria-current="page"' if p == pos else ""
        links.append(f'<a href="{e(href)}"{cur}>{e(label)}</a>')
    for p, g in data.missing_roles(stats, hid, hero):
        links.append(_thin_tab(pos_href(slug, p, default), p, g, p == pos))
    return f'<nav class="hbpos" aria-label="Position">{"".join(links)}</nav>' if links else ""


def render(stats: Stats, hero_id: str, pos: str) -> str:
    hero = stats.hero(hero_id)
    if not hero:
        return ""
    positions = hero.get("positions") or {}
    block = positions.get(pos) or positions.get("all") or {}
    uid = f"hbp-{hero_id}-{pos}"
    path = data.best_path(block)
    phases = "".join([
        _start(stats, block),
        _simple_list(stats, block, block.get("early") or [], "early", "Early", 3, True),
        _simple_list(stats, block, block.get("boots") or [], "boots", "Boots", 1, not block.get("early")),
        _core(stats, block, uid),
        _skills(stats, block),
        _then(stats, block, path),
        _talents(stats, block),
    ])
    shown = pos if pos in positions else "all"
    return (_header(stats, hero_id, block, shown) + _early(block, shown) + _tabs(stats, hero_id, hero, pos)
            + f'<section class="hbcard" aria-label="Build at a glance"><div class="hbgrid">{phases}</div>'
            + _facets(stats, block) + "</section>" + _summary(stats, block, path))


FIRST_GAP = 0.3  # points of ΔW the best first item must beat the most bought one by, or there is nothing to say


def _first_rows(stats: Stats, build: dict) -> list[dict]:
    """Core items bought FIRST among core items: {key, n, dw5, lo, hi}, from each item's order-1 row. Missing fields skip a row."""
    rows = []
    for r in build.get("items") or []:
        key = r.get("key")
        if not key or not stats.item(key).get("is_core"):
            continue
        o = next((x for x in r.get("by_order") or [] if x.get("order") == 1), None)
        if o and (o.get("n") or 0) > 0:
            rows.append({"key": key, "n": o["n"], "dw5": o.get("dw5"), "lo": o.get("lo"), "hi": o.get("hi")})
    return rows


def first_core_compare(stats: Stats, build: dict) -> dict | None:
    """Most bought first core item vs the first core item with the best ΔW. None (card hidden) when the most bought
    one is thin, they are the same item, or the best one is not clearly ahead on the number. Same guards as the
    Early/Boots lists: SOLID buys, a share floor so a rarely bought item never wins, a real range for the verdict."""
    rows = _first_rows(stats, build)
    if len(rows) < 2:
        return None
    most = max(rows, key=lambda r: r["n"])
    if most["n"] < data.SOLID or most["dw5"] is None:
        return None
    floor = max(data.SOLID, sum(r["n"] for r in rows) * data.ITEM_MIN_RATE / 100)
    ok = [r for r in rows if r["n"] >= floor and r["dw5"] is not None and data.verdict(r) != "thin"]
    if not ok:
        return None
    best = max(ok, key=lambda r: r["dw5"])
    if best["key"] == most["key"] or best["dw5"] - most["dw5"] < FIRST_GAP:
        return None
    # "clear" only when the best one's whole range sits above the most bought one's range; otherwise soften
    clear = data.verdict(best) == "helps" and (most["hi"] is None or best["lo"] > most["hi"])
    return {"most": most, "best": best, "clear": clear}


def _firstcore(stats: Stats, build: dict) -> str:
    c = first_core_compare(stats, build)
    if not c:
        return ""
    most, best = c["most"], c["best"]
    mn, bn = e(stats.item_name(most["key"])), e(stats.item_name(best["key"]))
    gain = f'<b class="num">{e(data.dwp(best["dw5"]))}</b>'
    if c["clear"]:
        line = f"Most players buy <b>{mn}</b> first. <b>{bn}</b> adds more win chance ({gain})."
    else:
        line = (f"Most players buy <b>{mn}</b> first. <b>{bn}</b> looks a bit better ({gain}), "
                "but the ranges overlap, so it may just be noise.")
    rng = f'likely {e(data.dw_range(best["lo"], best["hi"]))}' if best.get("lo") is not None and best.get("hi") is not None else ""
    sub = (f'<p class="sub num hbfirst-n">{bn}: {rng}, {best["n"]:,} buys. '
           f'{mn}: {e(data.dwp(most["dw5"]))}, {most["n"]:,} buys.</p>')
    icons = "".join(f'<a class="hbi" href="{e(_link(build, r["key"]))}">{data.item_icon(stats, r["key"], 44)}</a>' for r in (most, best))
    return (f'<section class="hbfirst" id="first" aria-labelledby="first-h"><h2 id="first-h">Most bought vs best ΔW</h2>'
            f'<div class="hbfirst-r"><span class="hbfirst-i">{icons}</span><div><p class="hbfirst-t">{line}</p>{sub}</div></div></section>')


# --- the quick guide (top of the overview page) -----------------------------------
def item_href(key: str, back: str) -> str:
    """The item page, carrying where to come back to (site.js turns ?from= into a back link)."""
    return f"/items/{key.replace('_', '-')}/?from={back}"


def _qicon(stats: Stats, build: dict, key: str, size: int, back: str, pages: set | None) -> str:
    """Item icon + name, linking to the item page when there is one (else to the item on this hero's pages)."""
    href = item_href(key, back) if pages is None or key in pages else _link(build, key)
    return (f'<a class="hbq-item" href="{e(href)}">{data.item_icon(stats, key, size, "")}'
            f'<span class="hbq-name">{e(stats.item_name(key))}</span></a>')


def _verdict_line(row: dict) -> str:
    """Chip + the verdict in words (the chip's own title and screen-reader text already carry it)."""
    v = data.verdict(row)
    return (f'<p class="hbq-verdict">{data.dw_chip(row)}'
            f'<span class="hbq-word v-{v}" aria-hidden="true">{data.VERDICT_LABEL[v]}</span></p>')


def _range(row: dict, unit: str) -> str:
    """"likely +2.2% to +3.0% · 7,750 games", visible on phones (a title tooltip is not). Wide screens drop "likely"."""
    bits = []
    if data.verdict(row) != "thin":
        bits.append(f'<span class="hbq-likely">likely </span>{e(data.dw_range(row["lo"], row["hi"]))}')
    bits.append(e(f"{row.get('n', 0) or 0:,} {unit}"))
    return f'<p class="hbq-n num">{" · ".join(bits)}</p>'


def _window(row: dict | None) -> str:
    """Buy minutes where the item clearly helps, across all its buys. "" when there is no such window."""
    if not row or data.verdict(row) == "thin":
        return ""
    win = data.good_window(row)
    lo, to = win.get("from"), win.get("to")
    if to is None:
        return ""
    last = max((b.get("to") or 0 for b in row.get("timing") or []), default=0)
    if last and to >= last:
        if not lo:
            return '<p class="hbq-w">All buys: clearly helps at any time</p>'
        return f'<p class="hbq-w">All buys: clearly helps from {lo} min</p>'
    return f'<p class="hbq-w">All buys: clearly helps {lo or 0}–{to} min</p>'


def _kicker(label: str, mins: float | None, avg: bool = False) -> str:
    when = f' <span class="num">~{round(mins)} min{" avg" if avg else ""}</span>' if mins is not None else ""
    return f'<p class="hbq-k">{e(label)}{when}</p>'


def _start_icons(stats: Stats, s: dict, size: int, back: str, pages: set | None) -> str:
    icons = []
    for k, c in _collapse(s.get("items", [])):
        img = data.item_icon(stats, k, size)
        if pages is None or k in pages:
            img = f'<a class="hbi" href="{e(item_href(k, back))}">{img}</a>'
        mul = f'<span class="hbmul num">×{c}</span>' if c > 1 else ""
        icons.append(f'<span class="hbx">{img}{mul}</span>')
    return f'<div class="hbicons">{"".join(icons)}</div>'


def _start_meta(s: dict) -> str:
    return f'{s.get("n", 0):,} games · {data.pct(s.get("wr"), 1)} win'


def _alts(title: str, lis: list[str]) -> str:
    """The slot's runners-up: below a divider, muted, never styled like the pick above them."""
    if not lis:
        return ""
    return f'<div class="hbq-alt"><p class="hbq-altk">{e(title)}</p><ul>{"".join(lis)}</ul></div>'


def _qstart(stats: Stats, build: dict, back: str, pages: set | None, slim: bool = False) -> str:
    """slim: the rail above already shows the start's icons, so name the items (still linked) instead."""
    sets = (build.get("starting_items") or {}).get("sets") or []
    if not sets:
        return ""
    s = sets[0]
    names = ", ".join(stats.item_name(k) + (f" ×{c}" if c > 1 else "") for k, c in _collapse(s.get("items", [])))
    others = [f'<li>{_start_icons(stats, o, 32, back, pages)}<p class="hbq-n num">{e(_start_meta(o))}</p></li>'
              for o in sets[1:1 + ALT_MAX] if o.get("items")]
    if slim:
        links = ", ".join((f'<a href="{e(item_href(k, back))}">{e(stats.item_name(k))}</a>' if pages is None or k in pages
                           else e(stats.item_name(k))) + (f" ×{c}" if c > 1 else "") for k, c in _collapse(s.get("items", [])))
        shown = f'<p class="hbq-names">{links}</p>'
    else:
        shown = f'{_start_icons(stats, s, 40, back, pages)}<p class="hbq-n">{e(names)}</p>'
    return (f'<li class="hbq-step hbq-start"><p class="hbq-k">Start</p>{shown}'
            f'<p class="hbq-n num">Most common start · {e(_start_meta(s))}</p>{_alts("Other starts", others)}</li>')


ALT_MAX = 2  # runners-up per slot on wide screens (phones show the first only)


def slot_alts(build: dict, slot: int, exclude: set, k: int = ALT_MAX) -> list[dict]:
    """The next most-bought items for core slot `slot` (1-based), whatever their verdict. Ranked by buys × the share
    of the item's core buys made at this slot: an estimate used only for the order; each shows its own row."""
    s = str(slot)

    def score(r: dict) -> float:
        return (r.get("n") or 0) * ((r.get("order_share") or {}).get(s) or 0)
    rows = [r for r in build.get("items") or [] if r.get("key") not in exclude and score(r) > 0]
    return sorted(rows, key=lambda r: -score(r))[:k]


def _alt_li(stats: Stats, build: dict, r: dict, back: str, pages: set | None) -> str:
    m, avg = data.buy_minute(build, r)
    when = f'~{round(m)} min{" avg" if avg else ""} · ' if m is not None else ""
    return (f'<li>{_qicon(stats, build, r["key"], 32, back, pages)}{_verdict_line(r)}'
            f'<p class="hbq-n num">{e(when)}{data.plural(r.get("n", 0) or 0, "buys")}</p></li>')


BEST_NOTE = '<p class="hblabel">Best-supported path: each step’s own evidence; not a combined score.</p>'
MOST_NOTE = '<p class="hblabel">Most bought: the core order used in the most games, not picked for its results.</p>'


def _core_rows(build: dict, p: dict) -> list[tuple[str, dict, dict | None, bool]]:
    """(key, numbers shown, item row, from this exact order) per core step. Same numbers as the build card: this exact
    order when it has SOLID+ games, else each item's own row."""
    out = []
    for i, key in enumerate(p["path"]):
        own = {"n": p.get("n", 0), "dw5": _at(p.get("dw5"), i), "lo": _at(p.get("dw5_lo"), i), "hi": _at(p.get("dw5_hi"), i)}
        item = data.item_row(build, key)
        in_order = p.get("n", 0) >= data.SOLID or not item
        out.append((key, own if in_order else item, item, in_order))
    return out


def _qname(stats: Stats, build: dict, key: str, back: str, pages: set | None) -> str:
    """The item's linked name alone, for a step whose icon the rail already shows."""
    href = item_href(key, back) if pages is None or key in pages else _link(build, key)
    return f'<a class="hbq-item" href="{e(href)}"><span class="hbq-name">{e(stats.item_name(key))}</span></a>'


def _qpath(stats: Stats, build: dict, p: dict, back: str, pages: set | None,
           shown: set | None = None, slim: bool = False) -> tuple[str, str]:
    """(core steps, note line) for one core order. `shown`: items already on the strip (the late picks), so the
    runners-up under each step never repeat an item.
    slim: this order is the rail above (icon, minute, chip and record are there), so none of them are said again."""
    in_order = p.get("n", 0) >= data.SOLID
    seen = set(p["path"]) | (shown or set())
    steps = []
    for i, (key, row, item, own) in enumerate(_core_rows(build, p)):
        alts = slot_alts(build, i + 1, seen)
        seen |= {r["key"] for r in alts}
        alt = _alts("Also bought here", [_alt_li(stats, build, r, back, pages) for r in alts])
        top = (_kicker(f"Core {i + 1}", None) + _qname(stats, build, key, back, pages) if slim else
               _kicker(f"Core {i + 1}", _at(p.get("avg_min"), i), avg=True) + _qicon(stats, build, key, 52, back, pages) + _verdict_line(row))
        steps.append(f'<li class="hbq-step">{top}'                     # under the rail, the first step's window is already in the "why" sentence
                     f'{_range(row, "games in this order" if own else "buys, any order")}{"" if slim and i == 0 and _window_text(item) else _window(item)}{alt}</li>')
    # one plain sentence, with the reason the win rate runs high (games that go well get to finish the build)
    n = p.get("n", 0)
    note = (f'<b>{n:,}</b> games ({e(data.pct(data.path_share(build, p)))} of games) used this exact order and won '
            f'<b>{e(data.pct(p.get("wr"), 1))}</b>. Games that go well are more likely to finish the build, so that win rate runs high.')
    if slim and n >= THIN and p.get("wr") is not None:  # the count and record are in the evidence under the rail
        note = f'<b>{e(data.pct(data.path_share(build, p)))}</b> of games used this exact order.'
    note += " These core % count only games in this exact order. All buys of an item, in any order, can differ." if in_order else " That's too few to read the order on its own, so each item shows its own numbers."
    thin = ' <span class="hbthin">Thin data</span>' if n < THIN else ""
    return "".join(steps), f'<p class="hbq-note num">{note}{thin}</p>'


def _qlate(stats: Stats, build: dict, rows: list[dict], back: str, pages: set | None, after: float | None = None) -> str:
    """Late picks. Their minute is over every buy, so it is only shown when it comes after the core."""
    if not rows:
        return ""

    def when(r: dict) -> float | None:
        m = data.buy_minute(build, r)[0]
        return m if m is not None and (after is None or m >= after) else None
    lis = "".join(f'<li>{_kicker("", when(r))}{_qicon(stats, build, r["key"], 40, back, pages)}'
                  f'{data.dw_chip(r)}{_range(r, "buys")}</li>' for r in rows)
    return f'<li class="hbq-step hbq-late"><p class="hbq-k">Late: pick one</p><ul>{lis}</ul></li>'


def _example(stats: Stats, build: dict, path: dict | None, defined: bool = False) -> str:
    """ΔW once, with a number that is on screen above it. defined: the rail above already says what ΔW is."""
    ex = ""
    rows = [(k, r) for k, r, _i, _o in _core_rows(build, path)] if path else []
    rows += [(r["key"], r) for r in then_rows(stats, build, path)] if path else []
    for key, row in rows:
        if data.verdict(row) == "helps":
            shown = data.dw_shown(row["dw5"])  # the chip's own rounded value, so the two never differ by 0.1
            ex = (f' Example: {e(stats.item_name(key))} shows <b class="num">{e(data.dwp(shown))}</b>, '
                  f'so a game you had a 50% chance to win becomes about <b class="num">{50 + shown:.1f}%</b>.')
            break
    if defined:
        return f'<p class="hbq-dw">{ex.strip()}</p>' if ex else ""
    return (f'<p class="hbq-dw"><b>ΔW</b> = win chance gained in the 5 minutes after you buy an item.{ex} '
            f'<a href="/how-dw-works/">How ΔW works</a></p>')


def quick(stats: Stats, build: dict, uid: str, back: str, pages: set | None = None, scope: str = "",
          thin_role: bool = False) -> str:
    """Start → core → late, one screen on a phone. Never adds the items' ΔWs together.
    scope: a line under the heading saying whose data this is (a thin role's page shows all roles combined).
    thin_role: never name an order, only list what is bought."""
    best, most = data.best_path(build), data.most_played_path(build)
    start = _qstart(stats, build, back, pages)
    ordered = not (thin_role or not best or (most or best)["n"] < data.SHOWN)  # then the rail above shows the order
    h2 = f'<h2 id="{uid}-q">{"Build details" if ordered else "Quick build"}</h2>' + (f'<p class="hbq-scope">{e(scope)}</p>' if scope else "")
    if not ordered:  # no order worth naming: say so, list what is bought
        core = _too_few_core(stats, build, thin_role) if best or thin_role else ""
        if not start and not core:
            return ""
        lis = f'<ol class="hbq-steps">{start}</ol>' if start else ""
        return (f'<section class="hbq" aria-labelledby="{uid}-q">{h2}{lis}{core}'
                f'{_example(stats, build, None)}</section>')
    start = _qstart(stats, build, back, pages, slim=True)

    def panel(p: dict, pid: str, hidden: bool, caption: str = "") -> str:
        late = then_rows(stats, build, p)
        steps, note = _qpath(stats, build, p, back, pages, {r["key"] for r in late}, slim=p is best)
        mins = [m for m in (p.get("avg_min") or []) if m is not None]
        extra = _qlate(stats, build, late, back, pages, max(mins) if mins else None)
        h = " hidden" if hidden else ""
        # slim puts the kicker beside the name; a step with its own icon and verdict has no room for that
        cls = "hbq-steps hbq-slim" if p is best else "hbq-steps"
        # the ΔW example sits in the panel: it quotes a chip from this panel, so it switches with the toggle
        return (f'<div id="{pid}"{h}>{caption}{note}<ol class="{cls}">{start}{steps}{extra}</ol>'
                f'{_example(stats, build, p, defined=True)}</div>')

    two = bool(most) and most["path"] != best["path"]
    if two:
        body = (f'<div data-hbtog><div class="hbtoggle" role="group" aria-label="Core order">'
                f'<button type="button" aria-pressed="true" data-show="{uid}-best">Best-supported path</button>'
                f'<button type="button" aria-pressed="false" data-show="{uid}-most">Most bought</button></div>'
                f'{panel(best, uid + "-best", False, BEST_NOTE)}{panel(most, uid + "-most", True, MOST_NOTE)}</div>')
    else:
        # one line, not two: the lead carries what "best-supported" means
        lead = ("The most bought order is also the best-supported one: each step judged on its own evidence, "
                "not a combined score.") if most else "Core order"
        body = f'<p class="hbq-lead">{lead}</p>' + panel(best, f"{uid}-best", False)

    notes = []
    proven = any(data.verdict(row) == "helps" for _key, row, _item, _own in _core_rows(build, best))
    if not proven and best.get("n", 0) >= data.SOLID:
        notes.append("No item in the best order clearly helps yet.")
    repeat = data.repeat_note([best, most])
    if repeat:
        notes.append(repeat)
    how = [data.parts_note(stats.meta), data.PATH_NOTE]
    how = "".join(f"<p>{e(h)}</p>" for h in how if h)
    more = f'<details class="hbhow"><summary>How we count</summary>{how}</details>' if how else ""
    notes = "".join(f'<p class="hbq-warn">{e(n)}</p>' for n in notes)
    return f'<section class="hbq" aria-labelledby="{uid}-q">{h2}{body}{notes}{more}</section>'


def split_rows(stats: Stats, build: dict, state: str, other: str, exclude: set) -> list[tuple[dict, dict, dict]]:
    """Items that clearly add more in `state` than in `other`: clearly helps there AND the two likely ranges do not
    overlap. Solid, commonly bought full items that are not already in the build. Biggest gap first, max 3."""
    out = []
    for r in build.get("items") or []:
        if (r["key"] in exclude or not stats.item(r["key"]).get("is_core") or r.get("n", 0) < data.SOLID
                or (r.get("buy_rate") or 0) < data.ITEM_MIN_RATE):
            continue
        ctx = {c.get("state"): c for c in r.get("context") or []}
        a, b = ctx.get(state), ctx.get(other)
        if not a or not b or data.verdict(a) != "helps" or b.get("hi") is None or (b.get("n") or 0) < data.SOLID:
            continue
        if a["lo"] > b["hi"]:
            out.append((r, a, b))
    out.sort(key=lambda t: -(t[1]["dw5"] - t[2]["dw5"]))
    return out[:3]


def situational(stats: Stats, build: dict, back: str, pages: set | None = None) -> str:
    """When behind / ahead, only where the split is clear. "" when no item has one."""
    exclude = set()
    for path in (data.best_path(build), data.most_played_path(build)):
        if path:
            exclude |= set(path["path"]) | {r["key"] for r in then_rows(stats, build, path)}
    groups = []
    for state, other, title in (("behind", "ahead", "When you're behind"), ("ahead", "behind", "When you're ahead")):
        rows = split_rows(stats, build, state, other, exclude)
        if not rows:
            continue
        lis = "".join(
            f'<li class="hbsit-i">{_qicon(stats, build, r["key"], 40, back, pages)}{_verdict_line(a)}'
            f'{_range(a, "buys while " + state)}'
            f'<p class="hbq-n num">While {other}: {e(data.dwp(b["dw5"]))} ({b["n"]:,} buys)</p></li>'
            for r, a, b in rows)
        groups.append(f'<div class="hbsit-g"><h3>{title}</h3><ul>{lis}</ul></div>')
    if not groups:
        return ""
    return (f'<section class="hbsit" aria-label="Situational items">'
            f'<details class="cfold" open data-wide-open data-shut-narrow><summary><h2>Situational</h2></summary>'
            f'<p class="hbq-lead">Not in the build above, but these add clearly more in one game state. Many items '
            f'add more from behind, so use it to choose between options.</p>'
            f'<div class="hbsit-gs">{"".join(groups)}</div></details></section>')


def render_parts(stats: Stats, hero_id: str, pos: str, sub: str = "", updated: str = "",
                 pages: set | None = None, title: str | None = None) -> dict:
    """Pieces for the split hero pages: head (header, early note, position tabs linking to the same sub-page),
    and, for the overview (sub == ""), the quick guide, situational block and the lower sections' content."""
    hero = stats.hero(hero_id)
    if not hero:
        return {}
    positions = hero.get("positions") or {}
    block = positions.get(pos) or positions.get("all") or {}
    uid = f"hbp-{hero_id}-{pos}"
    path = data.best_path(block)
    shown_pos = pos if pos in positions else "all"
    slug = stats.hero_meta(hero_id).get("slug", hero_id)
    back = pos_href(slug, shown_pos, data.default_position(hero))[len("/heroes/"):].rstrip("/")
    tabs = _tabs(stats, hero_id, hero, pos, sub) if sub is not None else ""
    title = title or h1_words(shown_pos, data.default_position(hero), sub or "")
    if sub != "":
        guide = pos_href(slug, shown_pos, data.default_position(hero))
        answer = _answer(stats, block, path, guide)
        head = _top(stats, hero_id, block, shown_pos, updated, title, answer) + _early(block, shown_pos) + tabs
        return {"head": head, "path": path}
    skills = _skills(stats, block) + _talents(stats, block) + _facets(stats, block)
    early = (_simple_list(stats, block, block.get("early") or [], "early", "Early", 3, True)
             + _simple_list(stats, block, block.get("boots") or [], "boots", "Boots", 1, not block.get("early")))
    thin = data.is_thin_role(shown_pos, block.get("games"))
    return {"head": _top(stats, hero_id, block, shown_pos, updated, title) + _early(block, shown_pos) + tabs,
            "quick": quick(stats, block, uid, back, pages, thin_role=thin),
            "answer": answer_bar(stats, block, shown_pos, back, pages, thin_role=thin, role_games=block.get("games")),
            "situational": situational(stats, block, back, pages),
            "firstcore": _firstcore(stats, block),
            "skills": f'<div class="hbcard"><div class="hbgrid">{skills}</div></div>' if skills else "",
            "early": f'<div class="hbcard"><div class="hbgrid">{early}</div></div>' if early else "",
            "path": path}


def render_thin(stats: Stats, hero_id: str, pos: str, games: int, updated: str = "", pages: set | None = None) -> dict:
    """Page for a role with games but no export block. The header and banner give this role's own game count; the
    quick build is the all-roles one, labelled as not specific to this role. Item links go back to the all-roles page."""
    hero = stats.hero(hero_id)
    if not hero:
        return {}
    block = (hero.get("positions") or {}).get("all") or {}
    slug = stats.hero_meta(hero_id).get("slug", hero_id)
    all_href = pos_href(slug, "all", data.default_position(hero))
    back = all_href[len("/heroes/"):].rstrip("/")
    head = (_top(stats, hero_id, {"games": games}, pos, updated, h1_words(pos, data.default_position(hero)))
            + _thin_banner(pos, games)
            + _tabs(stats, hero_id, hero, pos))
    scope = f"All roles combined: not specific to pos {pos} ({POS_NAME.get(pos, 'this role').lower()})"
    return {"head": head, "quick": quick(stats, block, f"hbp-{hero_id}-{pos}", back, pages, scope),
            "answer": answer_bar(stats, block, pos, back, pages, thin_role=True, role_games=games, all_roles=True),
            "all_href": all_href}


SUB_TITLE = {"skills/": "skill build", "matchups/": "matchups", "items/": "items", "timing/": "item timings"}


def h1_words(pos: str, default: str, sub: str = "") -> str:
    """The <h1> after the hero name. Says which page this is, so no two pages of one hero share a heading."""
    what = SUB_TITLE.get(sub, "build")
    role = "" if pos == "all" else POS_NAME[pos].lower()
    if pos == default:  # the hero's main pages: the overview names its role, the sub-pages stay short
        return f"{role} {what}".strip() if not sub else what
    return f"{what}, all roles" if pos == "all" else f"{role} {what}"


def _top(stats: Stats, hid: str, block: dict, pos: str, updated: str, title: str = "build", answer: str = "") -> str:
    """The hero pages' header: "<hero> <title>", then role · patch · rank · sample size · updated."""
    hm = stats.hero_meta(hid)
    name = hm.get("name", f"Hero {hid}")
    img = f'<img class="hbport" src="{e(hm["img"])}" alt="" width="96" height="54">' if hm.get("img") else ""
    bits = [POS_NAME.get(pos, "All roles"), f"Patch {stats.meta.get('patch', '')}", str(stats.meta.get("rank_floor", "")),
            data.plural(block.get("games", 0), "games"), f"Updated {updated}" if updated else ""]
    line = " · ".join(b for b in bits if b.strip())
    return (f'<section class="hbhead hbhead-q">{img}<div><h1>{e(name)} {e(title)}</h1>'
            f'<p class="hbmeta">{e(line)}</p>{answer}</div></section>')
