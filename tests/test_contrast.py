"""Words stay readable: skill grid cells in both themes, and no see-through text."""

import re

import build_site as bs

STATIC = bs.SITE / "static"
# Pictures, chart fills, drag states and switched-off buttons may be see-through. Text may not: give it a quieter colour.
ALLOWED = {
    ("grade.css", ".g-add:disabled"), ("hb-base.css", ".tm-dragging"), ("hb-base.css", ".tm-tools .btn[disabled]"),
    ("hb-tables.css", ".hbt tr.thin img"), ("hb-tables.css", ".hicon.thin"), ("hb-timing.css", ".tlegend .kb::before"),
    ("hb-timing.css", ".tchart .win"), ("hb-timing.css", ".tchart .dwband"), ("hb-timing.css", ".tchart .wrband"),
    ("intro.css", ".tour-b .btn:disabled"), ("jarvis.css", ".thinbox::before"), ("reportcard.css", ".tl-buy::after"),
    ("jarvis.css", '.clock .btn[aria-disabled="true"]'),
    ("reportcard.css", ".rc-share:disabled"), ("reportcard.css", ".tl-buy.na img"), ("site.css", ".btn.primary:disabled"),
    ("site.css", ".ac.weak img"), ("site.css", "tr.thin .item img"), ("site.css", ".btn[disabled]"), ("sort.css", ".sort-mark::before"),
}


def rgb(h: str) -> list[int]:
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def contrast(a: list[float], b: list[float]) -> float:
    def lum(c: list[float]) -> float:
        r, g, b_ = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (x / 255 for x in c)]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    hi, lo = sorted([lum(a), lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def tokens(theme: str) -> dict[str, str]:
    """The colours a page ends up with: site.css, then jarvis.css (its :root is dark only)."""
    site, jarvis = [(STATIC / f).read_text(encoding="utf-8") for f in ("site.css", "jarvis.css")]
    root = r"(?m)^:root \{(.*?)^\}"
    blocks = [re.search(root, site, re.S)[1], re.search(root, jarvis, re.S)[1]]
    if theme == "light":
        blocks.append(re.search(r':root\[data-theme="light"\] \{(.*?)^\}', site, re.S | re.M)[1])
    return {k: v for b in blocks for k, v in re.findall(r"--([\w-]+): (#[0-9a-f]{6})", b)}


def test_skill_grid_words_are_readable_in_both_themes():
    css = (STATIC / "hb-tables.css").read_text(encoding="utf-8")
    shares = [int(n) for n in re.findall(r"td\.s\d \{ background: color-mix\(in srgb, var\(--arcane\) (\d+)%, var\(--slate\)\)", css)]
    assert len(shares) == 5 and shares == sorted(shares)
    for theme in ("dark", "light"):
        t = tokens(theme)
        for n in shares:
            fill = [a * n / 100 + s * (1 - n / 100) for a, s in zip(rgb(t["arcane"]), rgb(t["slate"]))]
            assert contrast(rgb(t["bone"]), fill) >= 4.5, (theme, n)


def test_no_new_see_through_text():
    found = set()
    for f in STATIC.glob("*.css"):
        css = re.sub(r"/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)
        css = re.sub(r"@keyframes [^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
        for selector, body in re.findall(r"([^{};]+)\{([^{}]*)\}", css):
            if re.search(r"(?<![\w-])opacity: *0?\.\d*[1-9]", body):
                found.add((f.name, " ".join(selector.split())))
    assert found - ALLOWED == set(), "use a quieter colour (var(--haze)) for text"
    assert ALLOWED - found == set(), "gone from the CSS: take it off the list"
