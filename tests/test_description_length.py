"""Every page description stays within 160 characters (and every title within 65) even with the longest hero and item names everywhere:
a full build in its own process, on a copy of the stats where each name is replaced by the longest one."""
import html
import json
import os
import re
import shutil
import subprocess
import sys

from conftest import ROOT

import build_site as bs
import item_stats
from herobuild import data as hb_data
from sitekit.config import DRAFT, MATCHUPS_PATH, STATS

BUILD = """import sys
sys.path[:0] = sys.argv[1:]
sys.argv = ["build_site.py"]
import web_images
def no_pictures(*args, **kwargs):
    raise OSError("tests do not download pictures")
web_images.urlopen = no_pictures
import build_site
build_site.main()
"""


def rename(value, names):
    if isinstance(value, dict):
        return {k: rename(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [rename(v, names) for v in value]
    return names.get(value, value) if isinstance(value, str) else value


def test_descriptions_fit_with_the_longest_names(tmp_path):
    site = json.loads(STATS.read_text(encoding="utf-8"))
    heroes = [h["name"] for h in site["heroes"]]
    items = [i["name"] for i in site["items"].values()]
    hero = max([*heroes, "Keeper of the Light"], key=len)
    item = max([*items, "Eul's Scepter of Divinity"], key=len)
    names = dict.fromkeys(heroes, hero) | dict.fromkeys(items, item)

    stats, export = tmp_path / "stats", tmp_path / "742a"
    shutil.copytree(STATS.parent, stats)
    shutil.copytree(hb_data.stats_dir(), export)
    for f in [*stats.rglob("*.json"), *export.rglob("*.json")]:
        f.write_text(json.dumps(rename(json.loads(f.read_text(encoding="utf-8")), names)), encoding="utf-8")

    env = os.environ | {
        "DOTAWPA_SITE_STATS": str(stats / STATS.name), "DOTAWPA_DRAFT": str(stats / DRAFT.name),
        "DOTAWPA_MATCHUPS": str(stats / MATCHUPS_PATH.name), "DOTAWPA_STATS_742A": str(export),
        "DOTAWPA_SITE_OUT": str(tmp_path / "out"), "DOTAWPA_SHARE_IMAGES": "0"}
    run = subprocess.run([sys.executable, "-c", BUILD, str(ROOT / "site"), str(ROOT / "src"), str(ROOT / "pipeline")],
                         env=env, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-3000:]

    descriptions = {}
    for page in (tmp_path / "out").rglob("*.html"):
        found = re.search(r'<meta name="description" content="([^"]*)"', page.read_text(encoding="utf-8"))
        if found:
            descriptions[page.relative_to(tmp_path / "out").as_posix()] = html.unescape(found[1])
    assert any(hero in d for d in descriptions.values()) and any(item in d for d in descriptions.values())
    titles = {p.relative_to(tmp_path / "out").as_posix(): html.unescape(m[1])
              for p in (tmp_path / "out").rglob("*.html")
              if (m := re.search(r"<title>(.*?)</title>", p.read_text(encoding="utf-8"), re.S))}
    wide = {p: (len(x), x) for p, x in titles.items() if len(x) > 65 and not p.startswith("embed/")}
    assert not wide, f"{len(wide)} titles too long, e.g. {list(wide.items())[:5]}"
    # A stat page lists every item tied for most, so renaming them all to one long name makes a list that can't happen.
    # Those pages are checked below with their real tied names; a single winner still gets the longest name.
    for slug, s in bs.stat_rankings().items():
        solo = {rows[0]["key"] for f in ("amount", "per") if len(rows := item_stats.best(s["rows"], f)) == 1}
        descriptions[f"items/by-stat/{slug}/index.html"] = item_stats.answer(
            s, lambda k: item if k in solo else (bs.S["items"].get(k) or {}).get("name") or bs.HB.item_name(k))
    long = {p: (len(d), d) for p, d in descriptions.items() if len(d) > 160}
    assert not long, f"{len(long)} too long, e.g. {sorted(long.items(), key=lambda x: -x[1][0])[:40:3]}"
