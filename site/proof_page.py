"""The /proof/ page: why the site's numbers can be trusted, and where they can't.

Every number comes from web/public/stats/site.json (the live export) or web/public/stats/proof.json
(src/proof_pack.py: cross-fit model checks and the STRATZ cross-check); build_site.py swaps site.json's
item, first-item-by-hero and timing rows for the export's numbers. Nothing is typed in by hand,
so a data refresh updates the page. A line whose data is missing is left out rather than guessed.
"""

from __future__ import annotations

import html
from collections.abc import Callable

import web_images
from sitekit.markup import bar, item_url, row_word

e = html.escape
PATH = "/proof/"


def signed(v: float, d: int = 1) -> str:
    v = round(v, d)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.{d}f}%"


# ---------- charts (inline SVG, theme colours from site.css) ----------

R = 26  # right padding: room for half of the last x tick label ("100%")

def _axes(W: int, H: int, L: int, B: int, sx: Callable, sy: Callable, xs: list[float], ys: list[float],
          xfmt: Callable, yfmt: Callable) -> str:
    out = []
    for v in ys:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="var(--line)"/>'
                   f'<text x="{L - 6}" y="{sy(v) + 4:.1f}" fill="var(--dusk)" font-size="15" text-anchor="end">{yfmt(v)}</text>')
    for v in xs:
        out.append(f'<text x="{sx(v):.1f}" y="{H - B + 16}" fill="var(--dusk)" font-size="15" text-anchor="middle">{xfmt(v)}</text>')
    return "".join(out)


def calibration_svg(cal: list[dict]) -> str:
    W, H, L, B = 440, 300, 62, 42   # L: room for "100%" beside the turned axis label
    def sx(v: float) -> float:
        return L + v / 100 * (W - L - R)

    def sy(v: float) -> float:
        return H - B - v / 100 * (H - B - 12)

    ticks = [0, 25, 50, 75, 100]
    pts = " ".join(f"{sx(c['p']):.1f},{sy(c['won']):.1f}" for c in cal)
    dots = "".join(f'<circle cx="{sx(c["p"]):.1f}" cy="{sy(c["won"]):.1f}" r="4" fill="var(--gold-text)">'
                   f'<title>Predicted {c["p"]:.0f}%: won {c["won"]:.1f}% ({c["n"]:,} minutes)</title></circle>' for c in cal)
    return (f'<svg class="proof-chart" viewBox="0 0 {W} {H}" role="img" aria-label="Calibration: predicted win chance against how often those teams actually won">'
            f'{_axes(W, H, L, B, sx, sy, ticks, ticks, lambda v: f"{v:.0f}%", lambda v: f"{v:.0f}%")}'
            f'<line x1="{sx(0)}" y1="{sy(0)}" x2="{sx(100)}" y2="{sy(100)}" stroke="var(--fog)" stroke-dasharray="4 4"/>'
            f'<polyline points="{pts}" fill="none" stroke="var(--gold-text)" stroke-width="2.5"/>{dots}'
            f'<text x="{(L + W) / 2:.0f}" y="{H - 4}" fill="var(--haze)" font-size="15" text-anchor="middle">Model said (win chance)</text>'
            f'<text x="14" y="{(H - B) / 2:.0f}" fill="var(--haze)" font-size="15" text-anchor="middle" transform="rotate(-90 14 {(H - B) / 2:.0f})">Actually won</text>'
            '</svg>')


def minute_svg(rows: list[dict]) -> str:
    W, H, L, B = 440, 300, 52, 42
    x_max = max(r["m"] for r in rows)
    y_min, y_max = 50, 90
    def sx(v: float) -> float:
        return L + v / x_max * (W - L - R)

    def sy(v: float) -> float:
        return H - B - (max(min(v, y_max), y_min) - y_min) / (y_max - y_min) * (H - B - 12)

    model = " ".join(f"{sx(r['m']):.1f},{sy(r['acc']):.1f}" for r in rows)
    nw = " ".join(f"{sx(r['m']):.1f},{sy(r['nw']):.1f}" for r in rows if "nw" in r)
    xs = [v for v in (0, 10, 20, 30, 40, 50, 60) if v <= x_max]
    return (f'<svg class="proof-chart" viewBox="0 0 {W} {H}" role="img" aria-label="How often the model calls the winner at each game minute, against the team ahead in net worth">'
            f'{_axes(W, H, L, B, sx, sy, xs, [50, 60, 70, 80, 90], lambda v: f"{v:.0f}m", lambda v: f"{v:.0f}%")}'
            f'<polyline points="{nw}" fill="none" stroke="var(--arcane)" stroke-width="2" stroke-dasharray="6 4"/>'
            f'<polyline points="{model}" fill="none" stroke="var(--gold-text)" stroke-width="2.5"/>'
            f'<text x="{(L + W) / 2:.0f}" y="{H - 4}" fill="var(--haze)" font-size="15" text-anchor="middle">Game minute</text>'
            '</svg>'
            '<p class="proof-key"><span class="k-gold"></span>Our model'
            + (' <span class="k-arcane"></span>"Team ahead in net worth wins"' if nw else "") + '</p>')


# ---------- data helpers ----------

class Data:
    def __init__(self, S: dict, P: dict):
        self.S, self.P = S, P
        b = S.get("build") or {}
        self.any = {r["key"]: r for r in b.get("any", [])}
        self.first = (b.get("order") or {}).get("1", {}).get("by_hero", {})
        self.timing = b.get("timing", {})
        self.heroes = {str(h["id"]): h for h in S.get("heroes", [])}

    def name(self, key: str) -> str:
        return self.S["items"].get(key, {}).get("name", key)

    def hero(self, hid: str) -> str:
        return self.heroes.get(str(hid), {}).get("name", str(hid))

    def first_row(self, hero_id: str, key: str) -> dict | None:
        return next((r for r in self.first.get(str(hero_id), []) if r["key"] == key), None)

    def curve(self, key: str, start: int) -> dict | None:
        """The item page's timing row that starts at this minute."""
        b = next((b for b in self.timing.get(key, []) if b["from"] == start), None)
        return b and {**b, "dw": b["dw5"]}


def minutes(b: dict) -> str:
    """A timing bucket's real range, "21 to 24 min": never one minute standing in for the whole bucket."""
    return f"{b['from']} to {b['to']} min"


def rng(r: dict) -> str:
    return f"{signed(r['lo'])} to {signed(r['hi'])}"


def stat(r: dict, label: str = "") -> str:
    """'+2.3% (range +1.9% to +2.7%, 5,975 buys)'"""
    return f"<b>{signed(r['dw'])}</b> <span class=\"dim\">({label}range {rng(r)}, {r['n']:,} {row_word(r)})</span>"


# ---------- sections ----------

def icons(d: Data, key: str, *heroes: str) -> str:
    """The item, then the heroes that have a row for it, each a link to its own page."""
    def link(href: str, name: str, img: str) -> str:
        return f'<a href="{e(href)}" aria-label="{e(name)}" title="{e(name)}">{img}</a>' if img else ""
    out = link(item_url(key), d.name(key), item_img(d, key))
    for h in heroes:
        slug = d.heroes.get(h, {}).get("slug")
        if slug and d.first_row(h, key):
            out += link(f"/heroes/{slug}/", d.hero(h), hero_img(d, h))
    return out

def fold(anchor: str, title: str, inner: str) -> str:
    """A closed fold; site.js opens it when a link points at it or into it."""
    return f'<details class="more-table pfold" id="{anchor}"><summary>{title}</summary><div class="pfold-body">{inner}</div></details>'


def item_img(d: Data, key: str) -> str:
    img = d.S["items"].get(key, {}).get("img")
    return f'<img src="{e(img)}" alt="" width="44" height="32" loading="lazy">' if img else ""


def hero_img(d: Data, hid: str) -> str:
    img = d.heroes.get(hid, {}).get("img")
    return f'<img src="{e(web_images.small(img))}" alt="" width="44" height="25" loading="lazy">' if img else ""


def stat_tiles(m: dict) -> str:
    return f"""<div class="proof-stats">
<div><b>{m['accuracy']:.1f}%</b><span>calls the winner (every minute of every game)</span></div>
<div><b>{m['auc']:.2f}</b><span>AUC (0.5 is a coin flip, 1.0 is perfect)</span></div>
<div><b>{m['ece']:.1f} pts</b><span>average calibration error</span></div>
<div><b>{m['matches']:,}</b><span>games, {m['rows']:,} game minutes</span></div>
</div>"""

def model_section(d: Data) -> str:
    m = (d.P or {}).get("model")
    if not m:
        return ""
    bm = m["by_minute"]
    def at(minute: int) -> dict | None:
        return next((r for r in bm if r["m"] == minute), None)
    m10, m20, m30 = at(10), at(20), at(30)
    peak = max(bm, key=lambda r: r["acc"])
    ahead = [r["acc"] - r["nw"] for r in bm if 10 <= r["m"] <= 40]
    assert ahead, "proof.json has no minutes 10 to 40"
    every = all(r["acc"] > r["nw"] for r in bm)
    gain = sum(ahead) / len(ahead) if ahead else 0
    cal = m["calibration"]
    worst = max(cal, key=lambda c: abs(c["won"] - c["p"]))
    b = m["baselines"]
    site_n = (d.S.get("totals") or {}).get("matches")
    # The model is checked on every pulled game; the item tables only count games with a scored core buy.
    count_note = (f" The model is checked on all {m['matches']:,} games we pulled; the item tables use the {site_n:,} of them"
                  " where at least one core item buy could be scored." if site_n and site_n != m["matches"] else "")
    minutes ="".join(f'<tr><td>{r["m"]} min</td><td class="r num">{r["acc"]:.1f}%</td><td class="r num">{r["nw"]:.1f}%</td>'
                      f'<td class="r num">{r["auc"]:.3f}</td></tr>' for r in (at(5), m10, at(15), m20, at(25), m30, at(40), at(50)) if r)
    tested = f"""<p><strong>How it's tested.</strong> {m['folds']}-fold cross-fitting: the games are split into {m['folds']} groups, and each group is scored by a model trained only on the other {m['folds'] - 1}.
So every number on this page and on the site comes from a model that had never seen that game. The model is also <strong>item-blind</strong>:
it sees gold, XP, net worth, levels, buildings and wards, but not which items anyone bought, so an item can't leak into its own score.{count_note}</p>"""
    table = f"""<div class="method-table"><table><thead><tr><th scope="col">Minute</th><th scope="col" class="r">Model right</th>
<th scope="col" class="r">Net worth lead right</th><th scope="col" class="r">AUC</th></tr></thead><tbody>{minutes}</tbody></table></div>"""
    return f"""<section><div class="wrap"><div class="head" id="model"><h2>1. Is the win chance model any good?</h2>
<p>Every ΔW is built on a model that reads the game state each minute and gives each team a chance to win.
If that model were wrong, every ΔW would be wrong. So it gets tested on games it never trained on.</p></div>
<div class="prose">
<p><strong>Against simple rules.</strong> A coin flip gets 50%, and so does always picking Radiant ({b['radiant']:.1f}%).
"The team ahead in net worth wins" gets <strong>{b['nw_lead']:.1f}%</strong>. The model gets <strong>{m['accuracy']:.1f}%</strong>,
{gain:.1f} points better than net worth alone between minutes 10 and 40{", and ahead at every minute" if every else ""}.</p>
<p><strong>That edge is small on purpose, and it isn't the point.</strong> Net worth already says most of who's winning; any honest model will be close to it.
What ΔW needs is not a yes/no call but a <em>probability</em> that means what it says, so "52% to 55%" is a real 3 points. The net worth rule can't give one.
That's what the calibration chart below checks. Brier score {m['brier']:.3f} (always saying 50% scores {b['brier_climate']:.3f}; lower is better).</p>
</div>
<div class="proof-grid">
<figure><figcaption><h3>When it says 70%, do teams win 70%?</h3>
<p>Each dot is one tenth of all game minutes, grouped by what the model said. On the dashed line the model is exactly right.</p></figcaption>
{calibration_svg(cal)}
<p class="dim">Close to the line. The biggest miss is the {worst['p']:.0f}% group, which actually won {worst['won']:.1f}% of the time. So it's a little too sure of itself either side of 50%, by a few points, never badly wrong.</p></figure>
<figure><figcaption><h3>How often it calls the winner, by minute</h3>
<p>Early on nobody can call a Dota game, so it starts near a coin flip and gets surer as the game takes shape.</p></figcaption>
{minute_svg(bm)}
<p class="dim">{f"{m10['acc']:.0f}% at 10 minutes, {m20['acc']:.0f}% at 20, " if m10 and m20 else ""}peaks at {peak['acc']:.0f}% around minute {peak['m']}. Games that go long are the close ones, so it dips after.</p></figure>
</div>
<div class="prose">{fold("how-tested", "How the model is tested", tested)}</div>
{fold("by-minute", "Accuracy at set minutes, in a table", table)}
</div></section>"""


def below(a: dict, b: dict) -> bool | str:
    """Is a lower than b? True only when the ranges don't overlap, "leans" when only the point values say so."""
    return True if a["hi"] < b["lo"] else "leans" if a["dw"] < b["dw"] else False


def sanity_rows(d: Data) -> list[tuple[str, str, str, str, bool | str]]:
    """(claim a Dota player already believes, what the data says, why it fits, icons, does the data still agree).
    Each skips itself if its data is missing. The agree flag is worked out, so a data refresh can't leave a false mark."""
    out: list[tuple[str, str, str, str, bool]] = []
    early, late = d.curve("bfury", 9), d.curve("bfury", 18)
    if early and late:
        out.append(("A late Battle Fury is a trap",
                    f"Bought at {early['from']} to {early['to']} min: {stat(early)}. At {late['from']} to {late['to']} min: {stat(late)}.",
                    "Battle Fury is a farming item. Late, the farm it would speed up is already gone.",
                    icons(d, "bfury"), below(late, early)))
    early, late = d.curve("radiance", 12), d.curve("radiance", 21)
    if early and late:
        out.append(("Radiance is a timing item",
                    f"At {early['from']} to {early['to']} min: {stat(early)}. At {late['from']} to {late['to']} min: {stat(late)}.",
                    "Its burn matters most while enemy heroes are small. The value falls as they get tanky.",
                    icons(d, "radiance"), below(late, early)))
    rad = [(d.hero(h), d.first_row(h, "radiance")) for h in ("36", "42", "54")]  # Necrophos, Wraith King, Lifestealer
    rad = [(n, r) for n, r in rad if r]
    if rad:
        out.append(("Radiance first on Necrophos, Wraith King, Lifestealer",
                    " ".join(f"{e(n)} {stat(r)}." for n, r in rad), "The textbook Radiance heroes all show clear gains as a first core item.",
                    icons(d, "radiance", "36", "42", "54"), all(r["lo"] > 0 for _, r in rad)))
    dif = [(d.hero(h), d.first_row(h, "diffusal_blade")) for h in ("32", "93")]  # Riki, Slark
    dif = [(n, r) for n, r in dif if r]
    if dif:
        out.append(("Diffusal on Riki and Slark",
                    " ".join(f"{e(n)} {stat(r)}." for n, r in dif), "Mana burn plus the slow is how these heroes catch and kill.",
                    icons(d, "diffusal_blade", "32", "93"), all(r["lo"] > 0 for _, r in dif)))
    blk = [(d.hero(h), d.first_row(h, "blink")) for h in ("7", "16")]  # Earthshaker, Sand King
    blk = [(n, r) for n, r in blk if r]
    if blk:
        out.append(("Blink makes Earthshaker and Sand King",
                    " ".join(f"{e(n)} {stat(r)}." for n, r in blk), "Blink into Echo Slam or Epicenter is the hero. Without it they can't start fights.",
                    icons(d, "blink", "7", "16"), all(r["lo"] > 0 for _, r in blk)))
    bf = [(d.hero(h), d.first_row(h, "bfury")) for h in ("70", "8", "44", "1")]  # Ursa, Jugg, PA, AM
    bf = [(n, r) for n, r in bf if r]
    if len(bf) >= 3:
        gain = sum(r["lo"] > 0 for _, r in bf)
        every = gain == len(bf)
        why = ("The heroes who farm with it all gain." if every
               else "Most of the heroes who farm with it gain." if gain > len(bf) / 2 else "")
        out.append(("Battle Fury on its usual carries",
                    " ".join(f"{e(n)} {signed(r['dw'])}." for n, r in bf)
                    + (" <span class=\"dim\">(every range above 0)</span>" if every else ""),
                    why, icons(d, "bfury", "70", "8", "44", "1"), every))
    mid = d.any.get("hand_of_midas")
    if mid:
        says = "a small gain, close to 0" if mid["lo"] > 0 else "a small loss" if mid["hi"] < 0 else "the range crosses 0"
        out.append(("Hand of Midas doesn't win the next fight",
                    f"{stat(mid)}: {says}. Win rate only {mid['wr']:.1f}%.",
                    f"Midas is a slow investment, not a fight item. Its low win rate is mostly who buys it: their team was at {mid['w0']:.1f}% when they did.",
                    icons(d, "hand_of_midas"), mid["lo"] <= 0))
    rap = d.any.get("rapier")
    if rap:
        average = ("it helps a little" if rap["lo"] > 0 else "it doesn't save the game" if rap["hi"] < 0
                   else "it doesn't move the game")
        out.append(("Divine Rapier is a desperation buy",
                    f"{stat(rap)}. Buyers' team was at {rap['w0']:.1f}% when bought.",
                    f"It drops when its owner dies, so buying one is a gamble. On average {average}.",
                    icons(d, "rapier"), rap["w0"] < 50))
    a1, a2 = d.curve("aeon_disk", 30), d.curve("aeon_disk", 42)
    if a1 and a2:
        out.append(("Aeon Disk is a late-game item",
                    f"At {a1['from']} to {a1['to']} min: {stat(a1)}. At {a2['from']} to {a2['to']} min: {stat(a2)}.",
                    "Late fights are about who gets caught and dies first. That's exactly what it stops.",
                    icons(d, "aeon_disk"), below(a1, a2)))
    return out


def surprises(d: Data) -> str:
    items = []
    helm = d.any.get("helm_of_the_dominator")
    top = max(d.any.values(), key=lambda r: r["dw"]) if d.any else None
    if helm:
        heroes = [(d.hero(h), d.first_row(h, "helm_of_the_dominator")) for h in ("77", "38", "55")]  # Lycan, Beastmaster, Dark Seer
        heroes = [f"{e(n)} {signed(r['dw'])} ({r['n']:,} {row_word(r)})" for n, r in heroes if r]
        rank = "the highest ΔW of any core item" if top and top["key"] == "helm_of_the_dominator" else "one of the highest ΔWs"
        bought = round(helm["w0"], 1)  # the number as shown
        spot = (", so it is often bought from a losing spot, which hides its value in the win rate" if bought < 50
                else ", so it is often bought from a winning spot" if bought > 50 else ", an even spot")
        items.append(f"""<li><div class="picons">{icons(d, "helm_of_the_dominator", "77", "38", "55")}</div><strong>Helm of the Dominator has {rank}</strong> ({stat(helm)}), {"yet" if round(helm["wr"], 1) <= 50 else "and"} its buyers win {"only " if round(helm["wr"], 1) < 50 else ""}{helm['wr']:.1f}% of games.
<br><span class="dim">Why it's plausible:</span> it is bought by push heroes ({", ".join(heroes)}) who turn a dominated creep into towers straight away.
Its buyers' team was at {helm['w0']:.1f}% when they bought it{spot}.</li>""")
    b1, b2 = d.curve("black_king_bar", 21), d.curve("black_king_bar", 30)
    if b1 and b2:
        items.append(f"""<li><div class="picons">{icons(d, "black_king_bar")}</div><strong>BKB adds more at {minutes(b2)} than at {minutes(b1)}</strong>: at {minutes(b1)} {stat(b1)}, at {minutes(b2)} {stat(b2)}.
<br><span class="dim">Why it's plausible:</span> by 30 minutes every enemy has their disables and items, and one fight can end the game, so not being stunned is worth more.
This is not "buy BKB later": it compares different buyers, and the ranges are close.</li>""")
    axe, cent = d.first_row("2", "blink"), d.first_row("96", "blink")
    es = d.first_row("7", "blink")
    if axe and es:
        extra = f", Centaur {signed(cent['dw'])} ({cent['n']:,} {row_word(cent)})" if cent else ""
        items.append(f"""<li><div class="picons">{icons(d, "blink", "2", "96", "7")}</div><strong>Blink first on Axe shows no gain</strong> in the 5 minutes after the buy: {stat(axe)}{extra}, against Earthshaker's {signed(es['dw'])}.
<br><span class="dim">Our best guess:</span> Axe can already start fights with Call and buys Blink on a fixed schedule, so its value comes in fights later than our 5-minute window.
We don't have a firm answer. We show it because a tool that only ever agrees with you isn't measuring anything.</li>""")
    if not items:
        return ""
    return f"""<h3>Three that surprised us</h3><ul class="proof-list">{"".join(items)}</ul>"""


def sanity_section(d: Data) -> str:
    rows = sanity_rows(d)
    if not rows:
        return ""
    heads = ("What players say", "What ΔW says", "Why that fits")
    mark = '<span class="agree">✓ ΔW agrees</span>'
    lean = '<span class="agree">leans that way</span>'
    body = "".join(f'<tr><td><span class="picons">{icons}</span><strong>{c}</strong>{lean if ok == "leans" else mark if ok else ""}</td>'
                   f'<td data-l="{heads[1]}">{what}</td><td class="dim"{f' data-l="{heads[2]}"' if why else ""}>{why}</td></tr>'
                   for c, what, why, icons, ok in rows)
    cols = "".join(f'<th scope="col">{h}</th>' for h in heads)
    return f"""<section><div class="wrap"><div class="head" id="sanity"><h2>2. Does it agree with what good players know?</h2>
<p>If a stat said Midas wins games or late Battle Fury is great, you'd be right to ignore it. Here are {len(rows)} things experienced players already believe, and what ΔW says.
All are the 5 minutes after the buy, Ancient 2+. Hero numbers count first core item buys only, in all roles, so hero pages can differ.</p></div>
<div class="method-table proof-table"><table><thead><tr>{cols}</tr></thead>
<tbody>{body}</tbody></table></div>
<div class="prose">{surprises(d)}</div></div></section>"""


def winrate_section(d: Data) -> str:
    """Worked example: an item with a high win rate and a low ΔW, against one with an average win rate and a high ΔW."""
    hi, lo = d.any.get("octarine_core"), d.any.get("radiance")
    if not hi or not lo:
        return ""
    st = ((d.P or {}).get("stratz") or {}).get("items", {})
    n = len(d.any)

    def rank(key: str, field: str) -> int:
        return next(i for i, r in enumerate(sorted(d.any.values(), key=lambda r: -r[field]), 1) if r["key"] == key)

    wr_scale = max(abs(r["wr"] - 50) for r in (hi, lo)) * 1.05 or 1
    dw_scale = max(abs(r[k]) for r in (hi, lo) for k in ("dw", "lo", "hi")) * 1.05 or 1

    def card(key: str, name: str, r: dict) -> str:
        s = st.get(r["key"])
        swr = f"{s['wr']:.1f}%" if s else "–"
        return f"""<div class="duel"><h3>{item_img(d, key)}{name}</h3>
<p>Win rate <b class="num">{r["wr"]:.1f}%</b> <span class="dim">(#{rank(r["key"], "wr")})</span></p>
{bar({"dw": r["wr"] - 50, "lo": None}, wr_scale, "")}
<p>ΔW (5 min) <b class="num">{signed(r["dw"])}</b> <span class="dim">(#{rank(r["key"], "dw")})</span></p>
{bar(r, dw_scale, "helps" if r["lo"] > 0 else "hurts" if r["hi"] < 0 else "unsure")}
<dl><dt>STRATZ win rate</dt><dd class="num">{swr}</dd><dt>Win chance when bought</dt><dd class="num">{r["w0"]:.1f}%</dd>
<dt>{row_word(r).title()}</dt><dd class="num">{r["n"]:,}</dd></dl></div>"""

    s_hi = st.get("octarine_core")
    confirm = f" STRATZ, with different games, has it at {s_hi['wr']:.1f}%, so this isn't a quirk of our sample." if s_hi else ""
    bought = round(lo["w0"], 1)  # the number as shown
    lead, spot = (("because", "a losing") if bought < 50 else ("though", "a winning") if bought > 50 else ("though", "an even"))
    only = "only " if round(lo["wr"], 1) < 50 else ""
    why = f"""<p>But look at when it's bought. At the moment of purchase, the buyer's team already had a <strong>{hi['w0']:.1f}%</strong> chance to win.
Octarine is a late, luxury item: teams that can afford it are usually already winning, and would have won about {hi['w0']:.0f}% of the time anyway.</p>
<p>ΔW asks a different question: <strong>after the buy, did the win chance go up?</strong> Over the next 5 minutes it moved by just {signed(hi['dw'])} points
(range {rng(hi)}, {hi['n']:,} {row_word(hi)}): #{rank('octarine_core', 'dw')} of {n}.</p>
<p>Radiance is the opposite. Its buyers win {only}{lo['wr']:.1f}%, {lead} it's often bought from {spot} spot ({lo['w0']:.1f}% when bought). But it adds {signed(lo['dw'])} points, #{rank('radiance', 'dw')} of {n}.</p>"""
    return f"""<section><div class="wrap prose" id="winrate"><h2 class="bone">3. Why ΔW beats win rate: Octarine Core</h2>
<div class="duels">{card("octarine_core", "Octarine Core", hi)}{card("radiance", "Radiance", lo)}</div>
<p class="dim">Bars: win rate from 50%, ΔW from zero.</p>
<p>Octarine Core's buyers win <strong>{hi['wr']:.1f}%</strong> of their games: #{rank('octarine_core', 'wr')} of {n} core items. On a win rate site it looks like a must-buy.{confirm}</p>
<p>The two swap places. Win rate rewards items bought while already winning. ΔW only gives credit for what happens after the buy.</p>
{fold("why-swap", "Why the two items swap places", why)}</div></section>"""


def limits_section(d: Data) -> str:
    S = d.S
    w = S.get("data", {})
    word = row_word(next(iter(d.any.values()), {}))
    return f"""<section><div class="wrap prose" id="limits"><h2 class="bone">4. Honest limits</h2>
<p><strong>Not cause and effect.</strong> ΔW removes "bought it while already winning", but not player skill, the enemy draft or what else happened in those 5 minutes.
Read it as "teams that bought this then gained", not "this item makes you win".</p>
<p><strong>One patch, one rank band.</strong> {S['totals']['matches']:,} {e(S['scope']['mode'])} games, {e(S['scope']['rank'])}, patch {e(S['scope']['patch'])},
played {e(w.get('first_match', '?'))} to {e(w.get('last_match', '?'))}. It says nothing about Herald games, pro games or older patches.</p>
<p><strong>Sample sizes.</strong> Every row shows its {'buy count' if word == 'buys' else 'count'} and a 95% range. Under {S['totals']['min_support']:,} {word} there's no verdict at all, and under about 300 the range is still wide.
Hero-by-item rows are much thinner than the all-hero numbers above.</p>
<p><strong>A 5-minute window.</strong> Items that pay off slowly (Midas, some late-game items) can look smaller than they are.</p>
<p><strong>The model is a few points too sure of itself</strong> either side of 50% (see the calibration chart). That can stretch a ΔW slightly, in the same direction for every item, so it moves rankings far less than raw numbers.</p></div></section>"""


def stratz_curve(st: dict, key: str, minute: int) -> list | None:
    return next((c for c in (st.get("curves") or {}).get(key, []) if c[0] == minute and c[1] >= 300), None)


def cross_section(d: Data) -> str:
    st = (d.P or {}).get("stratz")
    if not st or not st.get("items"):
        return ""
    both = [(k, d.any[k], st["items"][k]) for k in d.any if k in st["items"] and st["items"][k]["games"] >= 1000]
    if len(both) < 5:
        return ""
    # Rank agreement (Spearman) between our buyers' win rate and STRATZ's, over every item both have.
    ro = {t[0]: i for i, t in enumerate(sorted(both, key=lambda t: -t[1]["wr"]))}
    rt = {t[0]: i for i, t in enumerate(sorted(both, key=lambda t: -t[2]["wr"]))}
    n = len(both)
    rho = 1 - 6 * sum((ro[k] - rt[k]) ** 2 for k in ro) / (n * (n * n - 1))
    gaps = sorted(abs(t[1]["wr"] - t[2]["wr"]) for t in both)
    median = gaps[n // 2] if n % 2 else (gaps[n // 2 - 1] + gaps[n // 2]) / 2
    close = sum(g <= 2 for g in gaps)
    worst = sorted(both, key=lambda t: -abs(t[1]["wr"] - t[2]["wr"]))[:3]
    worst_txt = ", ".join(f"{e(d.name(k))} (ours {a['wr']:.1f}%, STRATZ {b['wr']:.1f}%)" for k, a, b in worst)
    picks = ["blink", "black_king_bar", "skadi", "octarine_core", "radiance", "bfury", "helm_of_the_dominator", "hand_of_midas", "meteor_hammer"]
    rows = "".join(f'<tr><td>{e(d.name(k))}</td><td class="r num">{d.any[k]["wr"]:.1f}%</td><td class="r num">{st["items"][k]["wr"]:.1f}%</td>'
                   f'<td class="r num">{st["items"][k]["games"]:,}</td><td class="r num">{signed(d.any[k]["dw"])}</td></tr>'
                   for k in picks if k in d.any and k in st["items"])
    timing = ""
    s_bf1, s_bf2 = stratz_curve(st, "bfury", 11), stratz_curve(st, "bfury", 19)
    o_bf1, o_bf2 = d.curve("bfury", 9), d.curve("bfury", 18)
    s_bkb1, s_bkb2 = stratz_curve(st, "black_king_bar", 22), stratz_curve(st, "black_king_bar", 32)
    o_bkb1, o_bkb2 = d.curve("black_king_bar", 21), d.curve("black_king_bar", 30)
    if s_bf1 and s_bf2 and o_bf1 and o_bf2:
        timing += f"""<p><strong>Timing agrees too.</strong> On STRATZ, Battle Fury bought at minute {s_bf1[0]} wins {s_bf1[2]:.1f}%; bought at minute {s_bf2[0]}, {s_bf2[2]:.1f}%.
Our ΔW falls the same way ({signed(o_bf1['dw'])} to {signed(o_bf2['dw'])}), but far less steeply: much of that win rate collapse is "a late BF means you were already losing", which ΔW takes out.</p>"""
    if s_bkb1 and s_bkb2 and o_bkb1 and o_bkb2:
        timing += f"""<p><strong>And here ΔW tells you something win rate can't.</strong> On STRATZ, BKB bought at minute {s_bkb1[0]} wins {s_bkb1[2]:.1f}%; at minute {s_bkb2[0]}, only {s_bkb2[2]:.1f}%.
Win rate says a late BKB is bad. ΔW says a late BKB adds <em>more</em> ({signed(o_bkb1['dw'])} to {signed(o_bkb2['dw'])}). Both are true: late BKB buyers are usually behind, and the BKB helps them anyway.</p>"""
    table = f"""<div class="method-table"><table><thead><tr><th scope="col">Item</th><th scope="col" class="r">Our win rate</th><th scope="col" class="r">STRATZ win rate</th>
<th scope="col" class="r">STRATZ games</th><th scope="col" class="r">Our ΔW</th></tr></thead><tbody>{rows}</tbody></table></div>"""
    weeks = st.get("weeks") or []
    w = d.S.get("data", {})
    return f"""<section><div class="wrap prose" id="cross"><h2 class="bone">5. Checked against an independent source</h2>
<p>Our win rates come from our own match pull. To check the sample isn't skewed, we compared them with
<a href="https://stratz.com/" rel="noopener">STRATZ</a>'s public hero stats ({e(st['bracket'])}{", latest week" if weeks else ""}, fetched {e(st['fetched'])}).
STRATZ uses different games, a higher rank band and its own processing.</p>
<p>Across the {n} core items both have with 1,000+ games, the rankings agree well (rank correlation <strong>{rho:.2f}</strong>; 1 would be the same order).
The typical gap is {median:.1f} points, and {close} of {n} items are within 2 points.</p>
{fold("stratz-items", "Item by item: our numbers against STRATZ", table)}
{fold("stratz-timing", "Timing checks: Battle Fury and BKB", timing) if timing else ""}
<p><strong>Where they differ.</strong> The biggest gaps: {worst_txt}. Likely reasons: we count every buy of a core item (2,000+ gold), except one built into a bigger item within 3 minutes, while STRATZ counts only first purchases; STRATZ is Divine and Immortal only, we start at Ancient 2; and their week isn't exactly our {e(w.get('first_match', ''))} to {e(w.get('last_match', ''))} window.
We haven't pinned the Meteor Hammer gap down yet, which is why it isn't our worked example. Neither source publishes ΔW: it needs minute-by-minute game state, which is why we built the model.</p></div></section>"""


def body(S: dict, P: dict | None, name: str) -> str:
    d = Data(S, P or {})
    jumps = [("model", "Model check"), ("sanity", "Sanity checks"), ("winrate", "ΔW vs win rate"), ("limits", "Limits"), ("cross", "Cross-check")]
    links = "".join(f'<a href="#{a}">{t}</a>' for a, t in jumps)
    return f"""<section><div class="wrap"><div class="head"><h1 class="page-title">Can you trust these numbers?</h1></div>
<div class="qa proof-short"><p>Short on time? The model calls the winner {P['model']['accuracy']:.0f}% of the time on games it never saw, when it says 70% teams win about 70%, it agrees with what experienced players already know, and an independent source (STRATZ) agrees on most items' win rates, with a few big gaps we list below.</p></div>
{stat_tiles(P['model'])}
<div class="head"><p>{e(name)} ranks items by <strong>ΔW</strong>: how much the buyer's win chance moved in the 5 minutes after the buy.
This page shows the checks behind it, with real numbers from the {S['totals']['matches']:,} games in the item tables ({P['model']['matches']:,} for the model check), including where it gets things wrong.</p></div>
<nav class="jump" aria-label="On this page">{links}</nav></div></section>
{model_section(d)}{sanity_section(d)}{winrate_section(d)}{limits_section(d)}{cross_section(d)}
<section><div class="wrap prose"><p>More detail: <a href="/how-it-works/">How it works</a> · <a href="/how-dw-works/">How ΔW works</a> · <a href="/glossary/">Glossary</a> · <a href="/grade/">Grade a game</a>.</p></div>
<div class="wrap"><p class="go-row"><a class="btn primary" href="/heroes/">Find your hero's build</a></p></div></section>""" if P and P.get("model") else ""
