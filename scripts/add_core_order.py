"""Copy actions.csv and add core_order, which the Rust extractor of full_run.sh does not write.

    python scripts/add_core_order.py IN.csv OUT.csv

Same rule as src/extract_all_purchases.py: each player's accepted buys are numbered 1, 2, 3, ... in
purchase order (the rows' order); excluded buys get none. A file that has the column keeps it.
"""

from __future__ import annotations

import csv
import os
import sys
from collections import Counter
from pathlib import Path


def add(source: Path, target: Path) -> None:
    # A new file renamed over the target: a link left at the target is replaced, never written through.
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    seen: Counter = Counter()
    with open(source, newline="", encoding="utf-8") as src, open(part, "w", newline="", encoding="utf-8") as dst:
        reader = csv.DictReader(src)
        have = "core_order" in reader.fieldnames
        writer = csv.DictWriter(dst, reader.fieldnames + ([] if have else ["core_order"]))
        writer.writeheader()
        for row in reader:
            if not have:
                row["core_order"] = ""
                if row["candidate_status"] == "accepted":
                    player = (row["match_id"], row["player_slot"])
                    seen[player] += 1
                    row["core_order"] = seen[player]
            writer.writerow(row)
    os.replace(part, target)


if __name__ == "__main__":
    add(Path(sys.argv[1]), Path(sys.argv[2]))
