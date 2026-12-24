"""Check hero blurbs against the real ability list before they go on the site.

    python site/check_blurbs.py path/to/blurbs.json      # writes site/blurbs.json

A blurb passes only if it names at least 2 of the hero's own abilities and
no ability that belongs to a different hero. One-word names like "Silence" or
"Return" are ordinary words too, so they only count when capitalised
mid-sentence. Any other capitalised name that isn't the hero or one of its
current abilities (an old, renamed or made-up ability) also fails, unless it
is a known spelling variant in ALLOWED. Failing blurbs are left out (the site falls back to its
template line) and listed in site/blurbs_rejected.json with the reason, so
they can be fixed and re-checked.

Needs data/constants/hero_abilities.json and abilities.json (OpenDota constants).
"""

from __future__ import annotations

import os
import json
import re
import sys
from pathlib import Path

from herobuild.data import read_json

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
CONSTANTS = DATA_DIR / "constants"
# Spelling variants and plain nouns seen in checked blurbs; extend after a manual check.
ALLOWED = {"Epicentre", "War Cry", "Heat", "Seeking Missile", "Golem", "Call", "Wild", "Moon Glaive",
           "Whirling Axes", "Walrus Punch"}
STOP = {"The", "His", "Her", "He", "She", "It", "In", "When", "With", "And", "Its", "This", "Then"}


def load(name: str):
    return read_json(CONSTANTS / name)


def ability_names() -> tuple[dict[int, set[str]], dict[str, set[int]]]:
    heroes, hero_abilities, abilities = load("heroes.json"), load("hero_abilities.json"), load("abilities.json")
    by_npc = {h["name"]: int(h["id"]) for h in heroes.values()}
    own: dict[int, set[str]] = {}
    owners: dict[str, set[int]] = {}
    for npc, info in hero_abilities.items():
        hero_id = by_npc.get(npc)
        if hero_id is None:
            continue
        keys = []
        for key in info.get("abilities", []):  # some entries are nested lists
            keys.extend(key if isinstance(key, list) else [key])
        names = set()
        for key in keys:
            if not isinstance(key, str) or key.startswith(("generic_hidden", "special_bonus")):
                continue
            dname = (abilities.get(key) or {}).get("dname")
            if dname:
                names.add(dname)
        own[hero_id] = names
        for name in names:
            owners.setdefault(name.lower(), set()).add(hero_id)
    return own, owners


def mentions(name: str, text: str) -> bool:
    if " " in name:
        return re.search(r"\b" + re.escape(name) + r"\b", text, re.I) is not None
    word = name[:1].upper() + name[1:]
    for match in re.finditer(r"\b" + re.escape(word) + r"\b", text):
        before = text[:match.start()].rstrip()
        if before and before[-1] not in ".!?":
            return True  # capitalised mid-sentence: used as a name
    return False


def check(blurbs: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    own, owners = ability_names()
    names = {int(h["id"]): h["localized_name"] for h in load("heroes.json").values()}
    good, bad = {}, {}
    for key, text in blurbs.items():
        hero_id = int(key)
        mine = own.get(hero_id, set())
        # "Blast Off!" is written "Blast Off" in prose: match names without end punctuation.
        bare = {n: n.rstrip("!.?") for n in mine}
        named = [n for n in mine if re.search(r"\b" + re.escape(bare[n]) + r"\b", text, re.I)]
        # Blank out the hero's own abilities, then its name ("Blink Strike" contains
        # "Blink", "Faceless Void" contains "Void"). Abilities go first so "Viper
        # Strike" isn't cut down to "Strike".
        rest = text
        for n in sorted(mine, key=len, reverse=True):
            rest = re.sub(r"\b" + re.escape(bare[n]) + r"\b[!.?]?", " ", rest, flags=re.I)
        rest = re.sub(re.escape(names.get(hero_id, "")), " ", rest, flags=re.I)
        mine_lower = {m.lower() for m in mine}
        foreign = sorted(n for n, ids in owners.items()
                         if hero_id not in ids and n not in mine_lower and mentions(n, rest))
        heroes_lower = {v.lower() for v in names.values()}
        leftover = rest
        unknown = []
        for m in re.finditer(r"\b[A-Z][a-z'’]+(?:\s+(?:of\s+|the\s+)?[A-Z][a-z'’]+)*", leftover):
            before = leftover[:m.start()].rstrip()
            word = m.group(0)
            if not before or before[-1] in ".!?" or word in STOP or word in ALLOWED or word.lower() in heroes_lower:
                continue
            unknown.append(word)
        if foreign:
            bad[key] = f"{names.get(hero_id)}: names other heroes' abilities {foreign}"
        elif unknown:
            bad[key] = f"{names.get(hero_id)}: names that aren't current abilities {unknown}"
        elif len(named) < 2:
            bad[key] = f"{names.get(hero_id)}: names only {len(named)} of its own abilities {sorted(mine)}"
        else:
            good[key] = text.strip()
    return good, bad


def main() -> int:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site" / "blurbs_source.json"
    good, bad = check(json.loads(source.read_text(encoding="utf-8")))
    (ROOT / "site" / "blurbs.json").write_text(json.dumps(good, indent=1, ensure_ascii=False), encoding="utf-8")
    (ROOT / "site" / "blurbs_rejected.json").write_text(json.dumps(bad, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(good)} blurbs passed -> site/blurbs.json; {len(bad)} rejected -> site/blurbs_rejected.json")
    for reason in bad.values():
        print("  ", reason)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
