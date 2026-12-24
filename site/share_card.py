"""The item report card as a 1200x630 PNG, for link previews (og:image) and "save as image".

build_site.py calls render() once per item page. It needs Pillow and the site's
fonts (web/node_modules/@fontsource...). If either is missing, available() is
False and the site builds without share images: pages fall back to a plain
text preview, nothing else changes.

The bundled font files are the Latin subset, which has no Greek, so the image
says "win chance added" instead of using the ΔW sign.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import brand

W, H = 1200, 630
BG, PANEL, PANEL_2, LINE = "#0c1024", "#141a31", "#1b2240", "#252c4a"
BONE, HAZE, DUSK, GOLD = "#eceef7", "#9ca3c4", "#8d95b8", "#e8b54a"
GRADE_COLOR = {"A": "#179dac", "B": "#179dac", "D": "#e2552a", "F": "#e2552a", "C": "#9ca3c4", "?": "#9ca3c4"}
GRADE_BORDER = {"A": "#179dac", "B": "#179dac", "D": "#e2552a", "F": "#e2552a", "C": "#4a5275", "?": "#4a5275"}

DISPLAY = "@fontsource-variable/unbounded/files/unbounded-latin-wght-normal.woff2"
BODY = {400: "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-400-normal.woff2",
        600: "@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-600-normal.woff2"}

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow is optional: no share images without it
    Image = ImageDraw = ImageFont = None


def signed(v: float) -> str:
    """+1.3 / −1.3, with a real minus sign; zero has no sign."""
    v = round(v, 1)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.1f}"


def available(fonts: Path) -> bool:
    """True if Pillow is installed and the site's fonts are there."""
    return Image is not None and (fonts / DISPLAY).exists() and all((fonts / p).exists() for p in BODY.values())


class Fonts:
    def __init__(self, root: Path):
        self.root = root
        self.cache: dict = {}

    def display(self, size: int, weight: str = "Bold"):
        k = ("d", size, weight)
        if k not in self.cache:
            f = ImageFont.truetype(str(self.root / DISPLAY), size)
            f.set_variation_by_name(weight)
            self.cache[k] = f
        return self.cache[k]

    def body(self, size: int, weight: int = 400):
        k = ("b", size, weight)
        if k not in self.cache:
            self.cache[k] = ImageFont.truetype(str(self.root / BODY[weight]), size)
        return self.cache[k]


def fit(draw, text: str, make, start: int, width: int, smallest: int = 20):
    """The biggest font from make(size) that fits text in width, and the text (cut with … if even the smallest is too wide)."""
    size = start
    while size > smallest and draw.textlength(text, font=make(size)) > width:
        size -= 2
    font = make(size)
    while draw.textlength(text, font=font) > width and len(text) > 2:
        text = text[:-2].rstrip(" ,") + "…"
    return font, text


def _frame(fonts: Path, site: str, tag: str):
    """A blank card with the brand row. Returns (fonts, image, draw)."""
    f = Fonts(fonts)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((32, 32, W - 32, H - 32), radius=28, fill=PANEL, outline=LINE, width=2)
    # The site logo (favicon): black tile, yellow delta, a rising line through it. 40x40 like the SVG.
    ox, oy = 72, 66
    d.rounded_rectangle((ox, oy, ox + 40, oy + 40), radius=9, fill="#000000", outline=GOLD, width=1)
    d.polygon([(ox + 20, oy + 7), (ox + 34, oy + 32), (ox + 6, oy + 32)], fill=GOLD)
    d.line([(ox + 4, oy + 30), (ox + 15, oy + 22), (ox + 21, oy + 25), (ox + 36, oy + 10)], fill="#000000", width=3, joint="curve")
    # Wordmark as in the site header: 'Borty' light, 'Dota' heavy in yellow (brand.split).
    head, tail = brand.split(site)
    light = f.display(24, "Regular")
    d.text((126, 86), head, font=light, fill=BONE, anchor="lm")
    if tail:
        d.text((126 + d.textlength(head, font=light), 86), tail, font=f.display(24, "ExtraBold"), fill=GOLD, anchor="lm")
    d.text((W - 72, 86), tag, font=f.body(24, 600), fill=DUSK, anchor="rm")
    return f, img, d


def render(facts: dict, scope: str, site: str, fonts: Path, target: Path) -> Path:
    """Draw one item's report card to target (a .png). facts is build_site.card_facts(key);
    scope is a line like 'Patch 7.39 · Ranked Legend+ · 120,000 games'; site the site's name and URL."""
    f, img, d = _frame(fonts, site, "Item report card")

    # grade
    g = facts["grade"]
    d.rounded_rectangle((72, 140, 352, 470), radius=24, fill=PANEL_2, outline=GRADE_BORDER[g], width=5)
    d.text((212, 280), g, font=f.display(190, "Bold"), fill=GRADE_COLOR[g], anchor="mm")
    label_font, label = fit(d, facts["label"], lambda s: f.body(s, 600), 28, 250)
    d.text((212, 425), label, font=label_font, fill=HAZE, anchor="mm")

    # name and cells
    x, right = 396, W - 72
    name_font, name = fit(d, facts["name"], lambda s: f.display(s, "Bold"), 58, right - x, 30)
    d.text((x, 150), name, font=name_font, fill=BONE, anchor="lt")
    d.text((x, 228), "Win chance added in the 5 min after the buy, all heroes", font=f.body(24), fill=HAZE, anchor="lt")
    cells = facts["cells"][:3]
    gap = 16
    cw = (right - x - gap * (len(cells) - 1)) / max(1, len(cells))
    for i, (k, v, sub) in enumerate(cells):
        cx = x + i * (cw + gap)
        d.rounded_rectangle((cx, 280, cx + cw, 400), radius=14, fill=PANEL_2)
        d.text((cx + 18, 298), k.upper(), font=f.body(19, 600), fill=DUSK, anchor="lt")
        vf, vt = fit(d, v, lambda s: f.display(s, "SemiBold"), 38, cw - 36, 22)
        d.text((cx + 18, 330), vt, font=vf, fill=BONE, anchor="lt")
        sf, st = fit(d, sub.split(", range")[0], lambda s: f.body(s), 19, cw - 36, 14)  # the range is on the page
        d.text((cx + 18, 376), st, font=sf, fill=DUSK, anchor="lt")

    # heroes
    def heroes(label: str, picks: list, y: int, none: str) -> None:
        d.text((x, y), label.upper(), font=f.body(19, 600), fill=DUSK, anchor="lm")
        text = ", ".join(f"{h['name']} {signed(dw)}%" for h, dw in picks) or none
        hf, ht = fit(d, text, lambda s: f.body(s, 600 if picks else 400), 26, right - x - 140, 16)
        d.text((x + 140, y), ht, font=hf, fill=BONE if picks else DUSK, anchor="lm")
    heroes("Helps most", facts["best"], 436, "no hero clearly yet")
    heroes("Hurts most", facts["worst"], 476, "no hero clearly")

    # footer
    d.line((72, 520, W - 72, 520), fill=LINE, width=2)
    tag = "Not win rate: the win chance it adds"
    tag_w = d.textlength(tag, font=f.body(22, 600))
    sf, st = fit(d, scope, lambda s: f.body(s), 22, W - 144 - tag_w - 32, 14)
    d.text((72, 556), st, font=sf, fill=DUSK, anchor="lm")
    d.text((W - 72, 556), tag, font=f.body(22, 600), fill=GOLD, anchor="rm")

    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, "PNG", optimize=True)
    return target


def render_hero(facts: dict, scope: str, site: str, fonts: Path, target: Path) -> Path:
    """Draw one hero's share card. facts: name, item (name), dw, label, n (buys), best (name, dw) or None.
    Only the numbers already on the hero page: no match data."""
    f, img, d = _frame(fonts, site, "Hero page")
    x, right = 72, W - 72
    nf, name = fit(d, facts["name"], lambda s: f.display(s, "Bold"), 84, right - x, 36)
    d.text((x, 170), name, font=nf, fill=BONE, anchor="lt")
    d.text((x, 280), "Most bought first core item", font=f.body(26), fill=HAZE, anchor="lt")
    itf, it = fit(d, facts["item"], lambda s: f.display(s, "SemiBold"), 48, 640, 24)
    d.text((x, 322), it, font=itf, fill=BONE, anchor="lt")
    d.rounded_rectangle((760, 280, right, 440), radius=24, fill=PANEL_2, outline=GOLD, width=4)
    d.text(((760 + right) // 2, 350), signed(facts["dw"]) + "%", font=f.display(64, "Bold"), fill=GOLD, anchor="mm")
    d.text(((760 + right) // 2, 410), "win chance added", font=f.body(22, 600), fill=HAZE, anchor="mm")
    d.text((x, 400), f"{facts['label']}, from {facts['n']:,} buys", font=f.body(24), fill=DUSK, anchor="lt")
    if facts.get("best"):
        bf, bt = fit(d, f"Clearest gain: {facts['best'][0]} {signed(facts['best'][1])}%", lambda s: f.body(s, 600), 26, right - x, 16)
        d.text((x, 470), bt, font=bf, fill=BONE, anchor="lt")
    d.line((72, 520, W - 72, 520), fill=LINE, width=2)
    tag = "Not win rate: the win chance it adds"
    tag_w = d.textlength(tag, font=f.body(22, 600))
    sf, st = fit(d, scope, lambda s: f.body(s), 22, W - 144 - tag_w - 32, 14)
    d.text((72, 556), st, font=sf, fill=DUSK, anchor="lm")
    d.text((W - 72, 556), tag, font=f.body(22, 600), fill=GOLD, anchor="rm")
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, "PNG", optimize=True)
    return target


def render_matchups(facts: dict, scope: str, site: str, fonts: Path, target: Path) -> Path:
    """Draw one hero's matchups card. facts: name, worst and best ((enemy name, edge) up to 3 each).
    Only rows already on the matchups page: no match data. Text is large so it reads at 400 px wide."""
    f, img, d = _frame(fonts, site, "Matchups")
    x, right = 72, W - 72
    nf, name = fit(d, facts["name"], lambda s: f.display(s, "Bold"), 72, right - x, 36)
    d.text((x, 164), name, font=nf, fill=BONE, anchor="lm")
    cw = (right - x - 24) // 2
    for cx, label, picks, color in ((x, "Worst against", facts["worst"], "#e2552a"),
                                    (x + cw + 24, "Best against", facts["best"], "#179dac")):
        d.rounded_rectangle((cx, 218, cx + cw, 500), radius=18, fill=PANEL_2, outline=color, width=3)
        d.text((cx + 22, 253), label, font=f.body(34, 600), fill=color, anchor="lm")
        for i, (enemy, edge) in enumerate(picks[:3]):
            y = 320 + i * 66
            value, vf = signed(edge) + "%", f.display(32, "SemiBold")
            ef, et = fit(d, enemy, lambda s: f.body(s, 600), 36, int(cw - 60 - d.textlength(value, font=vf)), 22)
            d.text((cx + 22, y), et, font=ef, fill=BONE, anchor="lm")
            d.text((cx + cw - 22, y), value, font=vf, fill=color, anchor="rm")
    d.line((x, 520, right, 520), fill=LINE, width=2)
    tag = "Win rate vs their usual"
    tag_w = d.textlength(tag, font=f.body(26, 600))
    sf, st = fit(d, scope, lambda s: f.body(s), 26, int(right - x - tag_w - 32), 16)
    d.text((x, 556), st, font=sf, fill=HAZE, anchor="lm")
    d.text((right, 556), tag, font=f.body(26, 600), fill=GOLD, anchor="rm")
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, "PNG", optimize=True)
    return target


def render_tiers(facts: dict, scope: str, site: str, fonts: Path, target: Path) -> Path:
    """Draw the hero tier list card. facts: counts (above/avg/below/thin), top and bottom ((name, win rate) x3), min.
    Only numbers already on the page: no match data."""
    title = facts.get("title", "Hero tier list")
    f, img, d = _frame(fonts, site, title)
    x, right = 72, W - 72
    d.text((x, 140), title, font=f.display(64, "Bold"), fill=BONE, anchor="lt")
    d.text((x, 226), facts.get("sub", "Win rate with a 95% range. Tiers only where the range clears 50%."), font=f.body(26), fill=HAZE, anchor="lt")
    cells = [("Clearly above", facts["counts"]["above"], "#179dac"), (facts.get("middle", "About average"), facts["counts"]["avg"], HAZE),
             ("Clearly below", facts["counts"]["below"], "#e2552a"), (f"Under {facts['min']} games", facts["counts"]["thin"], DUSK)]
    gap = 16
    cw = (right - x - gap * 3) / 4
    for i, (k, v, col) in enumerate(cells):
        cx = x + i * (cw + gap)
        d.rounded_rectangle((cx, 280, cx + cw, 400), radius=14, fill=PANEL_2, outline=col, width=3)
        d.text((cx + cw / 2, 330), str(v), font=f.display(48, "Bold"), fill=col, anchor="mm")
        kf, kt = fit(d, k, lambda s: f.body(s, 600), 22, cw - 20, 14)
        d.text((cx + cw / 2, 376), kt, font=kf, fill=HAZE, anchor="mm")

    def line(label: str, picks: list, y: int) -> None:
        d.text((x, y), label.upper(), font=f.body(19, 600), fill=DUSK, anchor="lm")
        text = ", ".join(f"{n} " + facts.get("fmt", "{:.1f}%").format(w) for n, w in picks)
        hf, ht = fit(d, text, lambda s: f.body(s, 600), 26, right - x - 140, 16)
        d.text((x + 140, y), ht, font=hf, fill=BONE, anchor="lm")
    line("Highest", facts["top"], 436)
    line("Lowest", facts["bottom"], 476)
    d.line((72, 520, W - 72, 520), fill=LINE, width=2)
    tag = facts.get("tag", "Win rate, not the win chance an item adds")
    tag_w = d.textlength(tag, font=f.body(22, 600))
    sf, st = fit(d, scope, lambda s: f.body(s), 22, W - 144 - tag_w - 32, 14)
    d.text((72, 556), st, font=sf, fill=DUSK, anchor="lm")
    d.text((W - 72, 556), tag, font=f.body(22, 600), fill=GOLD, anchor="rm")
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, "PNG", optimize=True)
    return target


def render_ico(target: Path) -> None:
    """/favicon.ico for clients that ask for it without reading the page (the same mark as favicon.svg)."""
    if Image is None:
        return
    img = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 159, 159), radius=36, fill="#000000")
    d.polygon([(80, 28), (136, 128), (24, 128)], fill="#E8B54A")
    d.line([(16, 120), (60, 88), (84, 100), (144, 40)], fill="#000000", width=13, joint="curve")
    img.save(target, "ICO", sizes=[(16, 16), (32, 32), (48, 48)])


def render_timing(facts: dict, scope: str, site: str, fonts: Path, target: Path) -> Path:
    """Draw one hero's item timings card. facts: name, item, when, dw (as printed, "+2.1%"), n, all_roles.
    One row of the timing page's numbers: no match data."""
    f, img, d = _frame(fonts, site, "Item timings")
    x, right = 72, W - 72
    nf, name = fit(d, facts["name"], lambda s: f.display(s, "Bold"), 72, right - x, 36)
    d.text((x, 164), name, font=nf, fill=BONE, anchor="lm")
    d.text((x, 248), "Item timings", font=f.display(40, "SemiBold"), fill=GOLD, anchor="lm")
    itf, it = fit(d, facts["item"], lambda s: f.display(s, "SemiBold"), 52, 620, 28)
    d.text((x, 340), it, font=itf, fill=BONE, anchor="lm")
    d.text((x, 408), f"bought {facts['when']}", font=f.body(40, 600), fill=HAZE, anchor="lm")
    games = f"{facts['n']:,} buys" + (", all roles" if facts["all_roles"] else "")
    d.text((x, 466), games, font=f.body(30), fill=DUSK, anchor="lm")
    d.rounded_rectangle((740, 292, right, 492), radius=24, fill=PANEL_2, outline=GOLD, width=4)
    d.text(((740 + right) // 2, 374), facts["dw"], font=f.display(68, "Bold"), fill=GOLD, anchor="mm")
    d.text(((740 + right) // 2, 448), "win chance added", font=f.body(30, 600), fill=HAZE, anchor="mm")
    d.line((x, 520, right, 520), fill=LINE, width=2)
    sf, st = fit(d, scope, lambda s: f.body(s), 26, right - x, 16)
    d.text((x, 556), st, font=sf, fill=HAZE, anchor="lm")
    target.parent.mkdir(parents=True, exist_ok=True)
    # 64 colours: flat shapes and text look the same, and each file is about a third of the size
    img.quantize(colors=64).save(target, "PNG", optimize=True)
    return target


def render_site(facts: dict, scope: str, site: str, fonts: Path, target: Path) -> Path:
    """The site-wide share card, for pages without their own. facts: tagline. No match data."""
    f, img, d = _frame(fonts, site, "Dota 2")
    x, right = 72, W - 72
    d.text((x, 170), "Which items actually", font=f.display(64, "Bold"), fill=BONE, anchor="lt")
    d.text((x, 250), "help you win?", font=f.display(64, "Bold"), fill=GOLD, anchor="lt")
    tf, t = fit(d, facts["tagline"], lambda s: f.body(s), 30, right - x, 18)
    d.text((x, 366), t, font=tf, fill=HAZE, anchor="lt")
    d.text((x, 424), "Every number shows how many games it comes from.", font=f.body(26), fill=DUSK, anchor="lt")
    d.line((x, 520, right, 520), fill=LINE, width=2)
    sf, st = fit(d, scope, lambda s: f.body(s), 22, right - x, 14)
    d.text((x, 556), st, font=sf, fill=DUSK, anchor="lm")
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, "PNG", optimize=True)
    return target


def wrap(draw, text: str, font, width: int, lines: int) -> list[str]:
    """text broken at spaces into at most `lines` lines; the last one is cut with … if it still does not fit."""
    out = [""]
    for word in text.split():
        joined = f"{out[-1]} {word}".strip()
        if draw.textlength(joined, font=font) <= width or not out[-1] or len(out) == lines:
            out[-1] = joined
        else:
            out.append(word)
    while draw.textlength(out[-1], font=font) > width:
        out[-1] = out[-1][:-2].rstrip(" ,") + "…"
    return out


def render_story(facts: dict, scope: str, site: str, fonts: Path, target: Path) -> Path:
    """Draw one /insights/ page's card. facts: question, big (the headline number), caption."""
    f, img, d = _frame(fonts, site, facts.get("tag", "Insights"))
    x, right = 72, W - 72
    qf = f.display(48, "Bold")
    for i, text in enumerate(wrap(d, facts["question"], qf, right - x, 2)):
        d.text((x, 140 + i * 66), text, font=qf, fill=BONE, anchor="lt")
    bf, bt = fit(d, facts["big"], lambda s: f.display(s, "ExtraBold"), 104, right - x, 48)
    d.text((x, 338), bt, font=bf, fill=GOLD, anchor="lm")
    cf = f.body(30, 600)
    for i, text in enumerate(wrap(d, facts["caption"], cf, right - x, 2)):
        d.text((x, 420 + i * 42), text, font=cf, fill=HAZE, anchor="lt")
    d.line((x, 520, right, 520), fill=LINE, width=2)
    sf, st = fit(d, scope, lambda s: f.body(s), 24, right - x, 14)
    d.text((x, 556), st, font=sf, fill=DUSK, anchor="lm")
    target.parent.mkdir(parents=True, exist_ok=True)
    img.quantize(colors=64).save(target, "PNG", optimize=True)
    return target


def card_hash(kind: str, facts: dict, scope: str, site: str) -> str:
    """Fingerprint of everything a card shows, plus this file's own code, so a redesign refreshes all cards."""
    code = Path(__file__).read_bytes()
    blob = json.dumps([kind, facts, scope, site], sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(code + blob).hexdigest()[:24]


def cached(kind: str, facts: dict, scope: str, site: str, fonts: Path, target: Path, cache: Path) -> Path:
    """Render kind ('item', 'hero', 'matchups', 'timing', 'tiers', 'story' or 'site') to target, reusing cache/<hash>.png when nothing on the card changed."""
    hit = cache / f"{card_hash(kind, facts, scope, site)}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    if hit.exists():
        shutil.copyfile(hit, target)
        return target
    {"hero": render_hero, "matchups": render_matchups, "timing": render_timing, "tiers": render_tiers, "story": render_story, "site": render_site}.get(kind, render)(facts, scope, site, fonts, target)
    cache.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(target, hit)
    return target
