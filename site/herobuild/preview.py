"""Render one hero page part on its own, for screenshots while building (no full site build needed).

    python site/herobuild/preview.py juggernaut            # every part that exists, default position
    python site/herobuild/preview.py juggernaut --pos 1 --part card
Writes site/herobuild/_preview/<slug>-<pos>.html (ignored). Serve the repo root to view it:
    python -m http.server 8094   ->  http://localhost:8094/site/herobuild/_preview/juggernaut-1.html
Needs stats: run `python site/mock/make_mock.py` first if there's no real 7.42a export.
"""
from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from herobuild import data  # noqa: E402

PARTS = ("card", "tables", "timing")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("hero", help="hero slug, e.g. juggernaut")
    ap.add_argument("--pos", default=None, help="all, 1..5 (default: the hero's default position)")
    ap.add_argument("--part", choices=PARTS, action="append", help="limit to these parts")
    a = ap.parse_args()
    stats = data.load()
    if not stats:
        sys.exit("No 7.42a stats found. Run: python site/mock/make_mock.py")
    hid = next((i for i, h in stats.const["heroes"].items() if h["slug"] == a.hero), None)
    if not hid:
        sys.exit(f"Unknown hero slug {a.hero}")
    hero = stats.hero(hid)
    pos = a.pos or data.default_position(hero)
    body = []
    for part in a.part or PARTS:
        try:
            mod = importlib.import_module(f"herobuild.{part}")
        except ModuleNotFoundError:
            continue
        body.append(mod.render(stats, hid, pos))
    css = "".join(f'<link rel="stylesheet" href="../../static/{c}">' for c in
                  ["site.css", "hb-base.css"] + [f"hb-{p}.css" for p in PARTS if (HERE.parent / "static" / f"hb-{p}.css").exists()])
    js = "".join(f'<script src="../../static/{j}" defer></script>' for j in [f"hb-{p}.js" for p in PARTS] if (HERE.parent / "static" / j).exists())
    mock = '<div class="mockbar"><div class="wrap">Mock data: not real results.</div></div>' if stats.mock else ""
    out = HERE / "_preview" / f"{a.hero}-{pos}.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Preview {a.hero} {pos}</title>{css}{js}</head>
<body>{mock}<main id="main">{''.join(body)}</main></body></html>""", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
