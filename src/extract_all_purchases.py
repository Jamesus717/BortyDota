"""Every core-item purchase per player, not just the first.

The original prototype's F-Model-1 commit 5f5d3ab moves extraction from "first qualifying item"
to "every qualifying purchase". This brings that idea in without editing his
extract_item_actions.py: it reuses his match validation, inventory interval
and record helpers, and only changes the loop.

Differences from extract_item_actions.py:
- Every qualifying (core, config/phase1.json) purchase becomes an action.
- Each accepted action gets `core_order`: 1 = the player's first core item,
  2 = second, ... so results can be grouped by item order like Coachless.
- A second copy of an item already held is still skipped (his commit counts
  copies; rare for core items, so not worth forking find_inventory_interval).

Output is the same actions.csv shape (plus core_order), so crossfit_wpa.py,
score_wpa.py and aggregate_wpa.py read it unchanged.

    python src/extract_all_purchases.py
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from extract_item_actions import (
    ACTION_FIELDS,
    DEFAULT_CONSTANTS_DIR,
    DEFAULT_DIAGNOSTICS,
    DEFAULT_MATCHES_DIR,
    DEFAULT_OUTPUT,
    DEFAULT_SPLIT_PLAN,
    base_action_record,
    find_inventory_interval,
    is_qualifying_item,
    next_same_purchase,
    load_item_constants,
    load_split_plan,
    load_target_constants,
    read_json,
    split_name,
    validate_match,
)

FIELDS = ACTION_FIELDS + ["core_order"]


def extract_match_purchases(match, *, source_path, current_patch, ranked_lobby,
                            ranked_game_mode, items_by_key, items_by_id, split_plan):
    players, metadata, slots = validate_match(
        match, current_patch=current_patch, ranked_lobby=ranked_lobby,
        ranked_game_mode=ranked_game_mode)
    duration = int(match["duration"])
    split = split_name(match.get("start_time"), match.get("match_id"), split_plan)
    records: list[dict[str, Any]] = []
    reasons: Counter[str] = Counter()
    for slot in slots:
        player, metadata_player = players[slot], metadata[slot]
        purchase_log = player.get("purchase_log")
        if not isinstance(purchase_log, list):
            reasons["missing_purchase_log"] += 1
            continue
        candidates: list[tuple[int, int, dict[str, Any]]] = []
        for purchase_index, purchase in enumerate(purchase_log):
            if not isinstance(purchase, dict):
                continue
            time, key = purchase.get("time"), purchase.get("key")
            if (not isinstance(time, (int, float)) or not isinstance(key, str)
                    or int(time) <= 0 or int(time) >= duration):
                continue
            item = items_by_key.get(key)
            if item is None or not is_qualifying_item(item):
                continue
            candidates.append((purchase_index, int(time), item))
        bought = [(time, str(item["key"])) for _, time, item in candidates]
        order = 0
        for position, (purchase_index, time, item) in enumerate(candidates):
            record = base_action_record(match, source_path, player, item,
                                        purchase_index, time, split)
            record["core_order"] = ""
            interval = find_inventory_interval(
                metadata_player, item_key=str(item["key"]), item_id=int(item["id"]),
                purchase_time=time, duration=duration, items_by_id=items_by_id,
                next_purchase=next_same_purchase(bought, position))
            if not interval.get("accepted"):
                record["exclusion_reason"] = str(interval["reason"])
                reasons[record["exclusion_reason"]] += 1
                records.append(record)
                continue
            order += 1
            record.update({
                "inventory_first_seen_time": interval["inventory_first_seen_time"],
                "inventory_last_seen_time": interval["inventory_last_seen_time"],
                "end_state_time": interval["inventory_last_seen_time"],
                "end_reason": interval["end_reason"],
                "action_quality": interval["action_quality"],
                "candidate_status": "accepted",
                "core_order": order,
            })
            records.append(record)
            reasons["accepted"] += 1
        if not candidates:
            reasons["no_qualifying_item_purchase"] += 1
    return records, reasons


def extract(args: argparse.Namespace) -> int:
    constants_dir = Path(args.constants_dir)
    patch, lobby, mode = load_target_constants(constants_dir)
    items_by_key, items_by_id = load_item_constants(constants_dir / "items.json")
    split_plan = load_split_plan(Path(args.split_plan))
    paths = sorted(Path(args.matches_dir).glob("*.json"))
    if not paths:
        raise FileNotFoundError(f"No match JSON files found in {args.matches_dir}")

    records: list[dict[str, Any]] = []
    rejections: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    for path in paths:
        try:
            match = read_json(path)
            match_records, match_reasons = extract_match_purchases(
                match, source_path=path, current_patch=patch, ranked_lobby=lobby,
                ranked_game_mode=mode, items_by_key=items_by_key,
                items_by_id=items_by_id, split_plan=split_plan)
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            rejections[str(exc)] += 1
            continue
        records.extend(match_records)
        reasons.update(match_reasons)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)

    accepted = [r for r in records if r["candidate_status"] == "accepted"]
    by_order: dict[int, int] = defaultdict(int)
    for r in accepted:
        by_order[int(r["core_order"])] += 1
    diagnostics = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "all_core_item_purchases",
        "target_patch": patch, "ranked_lobby": lobby, "ranked_game_mode": mode,
        "matches_scanned": len(paths),
        "matches_with_accepted_actions": len({r["match_id"] for r in accepted}),
        "candidate_records": len(records),
        "accepted_actions": len(accepted),
        "accepted_by_core_order": dict(sorted(by_order.items())),
        "action_reasons": dict(sorted(reasons.items())),
        "match_rejections": dict(sorted(rejections.items())),
        "accepted_item_counts": dict(Counter(str(r["item_key"]) for r in accepted).most_common()),
        "accepted_end_reasons": dict(Counter(str(r["end_reason"]) for r in accepted)),
    }
    Path(args.diagnostics).parent.mkdir(parents=True, exist_ok=True)
    Path(args.diagnostics).write_text(json.dumps(diagnostics, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in diagnostics.items() if k != "accepted_item_counts"}, indent=2))
    return 0


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Extract every core-item purchase")
    ap.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    ap.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    ap.add_argument("--output", default=str(DEFAULT_OUTPUT))
    ap.add_argument("--diagnostics", default=str(DEFAULT_DIAGNOSTICS))
    ap.add_argument("--split-plan", default=str(DEFAULT_SPLIT_PLAN))
    return ap.parse_args()


if __name__ == "__main__":
    raise SystemExit(extract(parse_args()))
