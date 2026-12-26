"""Stop when the stats files are not about the same games (visitors would see two totals or date ranges).

    python scripts/check_same_data.py STATS_FOLDER PATCH_FOLDER
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# site.json and draft.json count games with scored buys, the others every game: 111,139 against 111,181
# in the 8 Dec export. A file left over from another run is far outside this.
TOLERANCE = 0.005


def problems(stats: Path, folder: str) -> list[str]:
    def read(name: str) -> dict:
        return json.loads((stats / name).read_text(encoding="utf-8"))

    site, meta = read("site.json"), read(f"{folder}/all/meta.json")
    counts = {"site.json": site["totals"]["matches"], "draft.json": read("draft.json")["totals"]["matches"],
              "matchups.json": read("matchups.json")["totals"]["matches"],
              "proof.json": read("proof.json")["model"]["matches"], f"{folder} meta.json": meta["matches"]}
    print("games: " + ", ".join(f"{name} {n:,}" for name, n in counts.items()))
    days = {"site.json": (site["data"]["first_match"], site["data"]["last_match"]),
            f"{folder} meta.json": (str(meta["window"]["from"])[:10], str(meta["window"]["to"])[:10])}
    print("dates: " + ", ".join(f"{name} {a} to {b}" for name, (a, b) in days.items()))
    found = []
    if max(counts.values()) - min(counts.values()) > max(counts.values()) * TOLERANCE:
        found.append("the game counts differ")
    if len(set(days.values())) > 1:
        found.append("the date ranges differ")
    return found


def main() -> int:
    found = problems(Path(sys.argv[1]), sys.argv[2])
    for line in found:
        print(f"STOP: {line}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
