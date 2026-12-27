"""Four small faults a visitor saw: faint chart line in light mode, clipped chart labels, two dead-end pages."""

import re

import pytest

import build_site as bs
import insights
import proof_page
from sitekit import hero

CSS = (bs.SITE / "static" / "site.css").read_text(encoding="utf-8")


def contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b_ = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    hi, lo = sorted([lum(a), lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_model_line_and_key_show_in_light_mode():
    cal = [{"p": 30, "won": 31, "n": 100}, {"p": 70, "won": 69, "n": 100}]
    minutes = [{"m": 1, "acc": 55, "nw": 54}, {"m": 30, "acc": 80, "nw": 78}]
    charts = proof_page.calibration_svg(cal) + proof_page.minute_svg(minutes)
    used = set(re.findall(r'(?:stroke|fill)="var\(--(gold[\w-]*)\)"', charts))
    used.add(re.search(r"\.k-gold\{background:var\(--([\w-]+)\)\}", hero.PROOF_CSS)[1])
    light = re.findall(r'(?::root\[data-theme="light"\]|:root:not\(\[data-theme="dark"\]\)) \{(.*?)\}', CSS, re.S)
    assert len(light) == 2
    for block in light:
        tokens = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6})", block))
        for name in used:
            assert contrast(tokens[name], tokens["abyss"]) >= 3, name


def test_insight_chart_leaves_room_for_end_labels_on_phones():
    rule = re.search(r"\.ins-track, \.ins-axis \{ margin-left: (\d+)px; margin-right: (\d+)px; \}", insights.CSS)
    assert rule and min(map(int, rule.groups())) >= 16


@pytest.mark.parametrize("build,path", [("build_how", "how-it-works"), ("build_method", "how-dw-works")])
def test_method_pages_end_with_a_way_on(tmp_path, monkeypatch, build, path):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    monkeypatch.setattr(bs, "SHARE_IMAGES", False)
    getattr(bs, build)()
    main = (tmp_path / path / "index.html").read_text(encoding="utf-8").split('<main id="main">')[1].split("</main>")[0]
    assert re.search(r'<a class="btn primary" href="/heroes/">Find your hero\'s build</a></p></div></section>\s*$', main)
