"""Search basics over a built site, per page type: python site/seo_audit.py <dist>. tests/test_seo.py holds the rules."""
import html
import json
import re
import sys
from collections import Counter
from pathlib import Path


def read_pages(dist: Path) -> dict[str, dict]:
    """path -> what a crawler sees. Embed cards are left out: _headers marks them noindex."""
    out = {}
    for f in sorted(dist.rglob("*.html")):
        path = "/" + f.relative_to(dist).as_posix().removesuffix("index.html")
        if path.startswith("/embed/"):
            continue
        t = f.read_text(encoding="utf-8")
        first = lambda rx: html.unescape((re.findall(rx, t) or [""])[0])  # noqa: E731
        out[path] = {
            "title": first(r"<title>([^<]*)</title>"), "desc": first(r'<meta name="description" content="([^"]*)"'),
            "h1": len(re.findall(r"<h1[ >]", t)), "canonical": first(r'<link rel="canonical" href="[^"]*?//[^/"]+([^"]*)"'),
            "noindex": bool(re.search(r'<meta name="robots"[^>]*noindex', t)) or path == "/404.html",
            "links": {m.split("#")[0].split("?")[0] for m in re.findall(r'<a [^>]*href="(/[^"]*)"', t)} - {path},
            "ld": [json.loads(b).get("@type", "?") for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)],
        }
    return out


def kind(path: str) -> str:
    parts = path.strip("/").split("/")
    if parts[0] in ("items", "heroes") and len(parts) > 1 and not re.match(r"role$|pos-\d", parts[1]):
        return {"items": "item", "heroes": "hero" if len(parts) == 2 else "hero sub"}[parts[0]]
    return parts[0] if parts[0] in ("compare", "compare-items", "tiers") else "other"


def problems(dist: Path) -> dict[str, list[str]]:
    """rule -> the paths that break it."""
    pages = read_pages(dist)
    live = {p: d for p, d in pages.items() if not d["noindex"]}
    smap = set(re.findall(r"<loc>[^<]*?//[^/<]+([^<]*)</loc>", (dist / "sitemap.xml").read_text(encoding="utf-8")))
    titles, descs = Counter(d["title"] for d in live.values()), Counter(d["desc"] for d in live.values())
    linked = {x for d in pages.values() for x in d["links"]} | {"/"}
    return {
        "title over 70": [p for p, d in live.items() if len(d["title"]) > 70],
        "description outside 50-160": [p for p, d in live.items() if not 50 <= len(d["desc"]) <= 160],
        "duplicate title": [p for p, d in live.items() if titles[d["title"]] > 1],
        "duplicate description": [p for p, d in live.items() if descs[d["desc"]] > 1],
        "item/hero description without a number": [p for p, d in live.items() if kind(p) in ("item", "hero")
                                                   and not re.search(r"\d", re.sub(r"patch [\d.a-z]+|7\.\d+[a-z]?", "", d["desc"]))],
        "h1 count not 1": [p for p, d in live.items() if d["h1"] != 1],
        "canonical missing or wrong": [p for p, d in live.items() if d["canonical"] != p],
        "not in sitemap": sorted(set(live) - smap),
        "sitemap without an indexable page": sorted(smap - set(live)),
        "no page links to it": sorted(set(live) - linked),
        "item/hero without BreadcrumbList": [p for p, d in live.items() if kind(p) in ("item", "hero") and "BreadcrumbList" not in d["ld"]],
    }


def report(dist: Path) -> None:
    pages, bad = read_pages(dist), problems(dist)
    kinds = sorted({kind(p) for p in pages})
    print("| rule | " + " | ".join(f"{k} ({sum(kind(p) == k for p in pages)})" for k in kinds) + " |")
    print("|---" * (len(kinds) + 1) + "|")
    for rule, hit in bad.items():
        print(f"| {rule} | " + " | ".join(str(sum(kind(p) == k for p in hit)) for k in kinds) + " |")
    for field in ("title", "desc"):
        lens = {k: [len(d[field]) for p, d in pages.items() if kind(p) == k] for k in kinds}
        print(f"| {field} length min-max | " + " | ".join(f"{min(v)}-{max(v)}" for v in lens.values()) + " |")
    print("| structured data | " + " | ".join(", ".join(sorted({t for p, d in pages.items() if kind(p) == k for t in d["ld"]})) or "none" for k in kinds) + " |")
    for rule, hit in bad.items():
        if hit:
            print(f"\n{rule}: {hit[:6]}", file=sys.stderr)


if __name__ == "__main__":
    report(Path(sys.argv[1]))
