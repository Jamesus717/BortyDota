"""Summarise an export folder and list big jumps against the live site.

    python scripts/check_output.py <stats folder> [live draft.json URL or file]

Prints game count and last match date. Differences are listed, not judged; a live file that cannot be
read is reported and does not fail the run. Exit 1 only if the export itself has no games.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

LIVE = "https://secretstats.co.uk/data/draft.json"
MIN_BUYS = 500


def load(source: str) -> dict:
    if not source.startswith("http"):
        return json.loads(Path(source).read_text(encoding="utf-8"))
    request = urllib.request.Request(source, headers={"User-Agent": "output-check"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main(folder: Path, source: str) -> int:
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    items = {r["key"]: r for r in json.loads((folder / "index.json").read_text(encoding="utf-8"))["items"]}
    print(f"games: {meta['matches']}  buys: {meta['buys']}  last match: {meta['window']['to']}  "
          f"patch: {meta['patch']}  items: {len(items)}")
    if not meta["matches"]:
        return 1
    try:
        live = load(source)
        totals, item_all = live["totals"], live["item_all"]
    except (OSError, ValueError, KeyError) as error:
        print(f"LIVE COMPARISON NOT DONE: {source}: {error}")
        return 0
    jumps = []
    for name, new in (("matches", meta["matches"]), ("buys", meta["buys"])):
        if abs(new / totals[name] - 1) > 0.2:
            jumps.append(f"{name}: live {totals[name]} -> {new}")
    if meta["patch"] != live["scope"]["patch"]:
        jumps.append(f"patch: live {live['scope']['patch']} -> {meta['patch']}")
    # live item_all[key] = [dW in tenths of a point, buys]
    for key, (dw, buys) in sorted(item_all.items()):
        new = items.get(key)
        if new is None:
            if buys >= MIN_BUYS:
                jumps.append(f"{key}: live {buys} buys, missing from this export")
            continue
        if buys < MIN_BUYS or new["buys"] < MIN_BUYS or new["dw5"] is None:
            continue
        share = (new["buys"] / meta["matches"]) / (buys / totals["matches"])
        if not 0.67 <= share <= 1.5:
            jumps.append(f"{key}: buys per game x{share:.2f}")
        if abs(new["dw5"] - dw / 10) > 3:
            jumps.append(f"{key}: dW5 live {dw / 10:+.1f} -> {new['dw5']:+.1f}")
    print(f"big jumps against live (generated {live['generated'][:10]}): {len(jumps)}")
    for line in jumps:
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else LIVE))
