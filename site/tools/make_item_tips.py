"""Build site/static/item-tips.json (item hover tooltips) from OpenDota dotaconstants build/items.json.

Usage: python site/tools/make_item_tips.py <path to dotaconstants items.json>
Only items in the export's constants.json are kept, keyed by icon file name (what the page's <img src> ends in).
Text is copied exactly; nothing of ours is added. Lore is left out, and notes only when short.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site"))
from herobuild.data import PATCH, REAL  # noqa: E402

EXPORT = REAL / "constants.json"
OUT = ROOT / "site/static/item-tips.json"
NOTE_MAX = 260


def stat(a: dict) -> str | None:
    d = a.get("display")
    v = a.get("value")
    if not d or v is None or str(v).strip() in ("", "0", "0.0"):
        return None
    return re.sub(r"\+\s+", "+", d.replace("{value}", str(a["value"]))).strip()


def tip(it: dict) -> dict:
    t: dict = {"n": it.get("dname") or "", "c": it.get("cost") or 0}
    s = [x for x in (stat(a) for a in it.get("attrib") or []) if x]
    if s:
        t["s"] = s
    ab = [[a.get("type", ""), a.get("title", ""), (a.get("description") or "").strip()] for a in it.get("abilities") or []]
    if ab:
        t["a"] = ab
    for k in ("cd", "mc", "hc"):
        if it.get(k):
            t[k] = it[k]
    notes = [h.strip() for h in it.get("hint") or [] if h and h.strip()]
    n = (it.get("notes") or "").strip()
    if n and len(n) <= NOTE_MAX:
        notes += [x.strip() for x in n.split("\n") if x.strip()]
    if notes:
        t["no"] = notes
    return t


def main(src: str) -> None:
    if not EXPORT.exists():
        sys.exit(f"No export for patch {PATCH} (config/patch_window.json): {EXPORT} is missing.")
    dc = json.loads(Path(src).read_text(encoding="utf-8"))
    ours = json.loads(EXPORT.read_text(encoding="utf-8"))["items"]
    out = {}
    for key, c in ours.items():
        it = dc.get(key)
        if not it or not it.get("dname"):
            continue
        base = (c.get("img") or it.get("img") or key).split("/")[-1].split("?")[0].removesuffix(".png") or key
        out[base] = tip(it)
        if key == "dagon" or key.startswith("dagon_"):  # same "Dagon N" as the pages
            out[base]["n"] = f"Dagon {key.partition('_')[2] or 1}"
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8", newline="\n")
    print(f"{len(out)} items, {OUT.stat().st_size // 1024} KB -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
