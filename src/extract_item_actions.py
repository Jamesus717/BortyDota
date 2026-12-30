"""Extract validated first completed-item actions from cached match metadata."""

from __future__ import annotations

import os
import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from .build_snapshots import (
        is_radiant_slot,
        match_players,
        metadata_players,
        ordered_slots,
    )
    from .match_filters import check_rank, is_core_item
except ImportError:
    from build_snapshots import (
        is_radiant_slot,
        match_players,
        metadata_players,
        ordered_slots,
    )
    from match_filters import check_rank, is_core_item


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_MATCHES_DIR = DATA_DIR / "matches"
DEFAULT_CONSTANTS_DIR = DATA_DIR / "constants"
DEFAULT_OUTPUT = DATA_DIR / "wpa" / "actions.csv"
DEFAULT_DIAGNOSTICS = DATA_DIR / "wpa" / "diagnostics.json"
DEFAULT_SPLIT_PLAN = ROOT / "evaluation_split.json"

# Used up the moment it is bought: no snapshot ever holds it, and its effect lasts to the end of the game.
CONSUMED_ON_PURCHASE = {"ultimate_scepter_2"}

ACTION_FIELDS = [
    "action_id",
    "source_path",
    "match_id",
    "match_start_time",
    "patch",
    "match_duration",
    "radiant_win",
    "player_slot",
    "team",
    "hero_id",
    "item_key",
    "item_id",
    "item_name",
    "purchase_log_index",
    "purchase_time",
    "inventory_first_seen_time",
    "inventory_last_seen_time",
    "start_state_time",
    "end_state_time",
    "end_reason",
    "action_quality",
    "candidate_status",
    "exclusion_reason",
    "split",
]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_item_constants(path: Path) -> tuple[dict[str, dict[str, Any]], dict[int, dict[str, Any]]]:
    values = read_json(path)
    if not isinstance(values, dict):
        raise ValueError(f"item constants are not an object: {path}")

    by_key: dict[str, dict[str, Any]] = {}
    by_id: dict[int, dict[str, Any]] = {}
    for key, value in values.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        item_id = value.get("id")
        if not isinstance(item_id, int):
            continue
        record = dict(value)
        record["key"] = key
        by_key[key] = record
        by_id[item_id] = record
    for record in by_key.values():
        record["all_parts"] = all_parts(record, by_key)
    return by_key, by_id


def all_parts(item: dict[str, Any], by_key: dict[str, dict[str, Any]]) -> set[str]:
    """Every item that goes into this one, through all steps (Yasha is in Manta, and in what Manta builds)."""
    found: set[str] = set()
    todo = [item]
    while todo:
        components = todo.pop().get("components")
        for part in components if isinstance(components, list) else []:
            if isinstance(part, str) and part not in found:
                found.add(part)
                if part in by_key:
                    todo.append(by_key[part])
    return found


def load_target_constants(constants_dir: Path) -> tuple[int, int, int]:
    patches = read_json(constants_dir / "patch.json")
    if not isinstance(patches, list) or not patches:
        raise ValueError("patch constants are empty")
    current_patch = max(patches, key=lambda value: int(value["id"]))

    game_modes = read_json(constants_dir / "game_mode.json")
    ranked_game_mode = next(
        int(value["id"])
        for value in game_modes.values()
        if isinstance(value, dict)
        and value.get("name") == "game_mode_all_draft"
    )

    lobby_types = read_json(constants_dir / "lobby_type.json")
    ranked_lobby = next(
        int(value["id"])
        for value in lobby_types.values()
        if isinstance(value, dict)
        and value.get("name") == "lobby_type_ranked"
    )
    return int(current_patch["id"]), ranked_lobby, ranked_game_mode


def load_split_plan(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    value = read_json(path)
    if not isinstance(value, dict):
        raise ValueError(f"split plan is not an object: {path}")
    return value


def split_name(
    match_start_time: Any,
    match_id: Any,
    plan: dict[str, Any] | None,
) -> str:
    if plan is None:
        return ""
    if not isinstance(match_start_time, (int, float)) or not isinstance(
        match_id, (int, float)
    ):
        return ""
    key = (int(match_start_time), int(match_id))
    calibration_cutoff = tuple(plan["calibration_cutoff"])
    test_cutoff = tuple(plan["test_cutoff"])
    if key < calibration_cutoff:
        return "train"
    if key < test_cutoff:
        return "calibration"
    return "test"


def item_ids(value: Any) -> list[int]:
    if isinstance(value, list):
        values = value
    elif isinstance(value, (int, float)):
        values = [value]
    else:
        values = []
    return [
        int(item_id)
        for item_id in values
        if isinstance(item_id, (int, float)) and int(item_id) > 0
    ]


def inventory_item_ids(snapshot: dict[str, Any]) -> list[int]:
    return item_ids(snapshot.get("item_id")) + item_ids(
        snapshot.get("backpack_item_id")
    )


def item_count(snapshot: dict[str, Any], item_id: int) -> int:
    return inventory_item_ids(snapshot).count(item_id)


def sorted_inventory_snapshots(
    metadata_player: dict[str, Any],
) -> list[dict[str, Any]]:
    snapshots = metadata_player.get("inventory_snapshot")
    if not isinstance(snapshots, list):
        return []
    usable = [
        snapshot
        for snapshot in snapshots
        if isinstance(snapshot, dict)
        and isinstance(snapshot.get("game_time"), (int, float))
    ]
    return sorted(usable, key=lambda snapshot: int(snapshot["game_time"]))


def is_qualifying_item(item: dict[str, Any]) -> bool:
    # Phase 1 scope: the first *core* item (config/phase1.json), not the
    # first assembled one, so Wand/Bracer/brown boots don't dominate.
    return is_core_item(str(item.get("key", "")), item)


def is_upgrade_transition(
    item_key: str,
    previous_snapshot: dict[str, Any],
    current_snapshot: dict[str, Any],
    items_by_id: dict[int, dict[str, Any]],
) -> bool:
    previous_ids = Counter(inventory_item_ids(previous_snapshot))
    current_ids = Counter(inventory_item_ids(current_snapshot))
    added_ids = current_ids - previous_ids
    for item_id in added_ids:
        item = items_by_id.get(item_id)
        if item and item_key in (item.get("all_parts") or item.get("components") or ()):
            return True
    return False


def next_same_purchase(purchases: list[tuple[int, str]], position: int) -> int | None:
    """When the player next buys the same item. purchases: (time, item key) in log order."""
    key = purchases[position][1]
    return next((time for time, other in purchases[position + 1:] if other == key), None)


def find_inventory_interval(
    metadata_player: dict[str, Any],
    *,
    item_key: str,
    item_id: int,
    purchase_time: int,
    duration: int,
    items_by_id: dict[int, dict[str, Any]],
    next_purchase: int | None = None,
) -> dict[str, Any]:
    """The snapshots that show a bought item. next_purchase: when the same item is bought again; a first sighting
    from then on belongs to that buy. An item built into a bigger one before any snapshot saw it counts too: its
    window ends at the snapshot that first shows the bigger item."""
    snapshots = sorted_inventory_snapshots(metadata_player)
    if not snapshots:
        return {
            "accepted": False,
            "reason": "missing_inventory_snapshots",
        }

    before = [
        snapshot
        for snapshot in snapshots
        if int(snapshot["game_time"]) < purchase_time
    ]
    before_count = item_count(before[-1], item_id) if before else 0
    if before_count:
        return {
            "accepted": False,
            "reason": "item_already_held_before_purchase",
        }

    if item_key in CONSUMED_ON_PURCHASE:
        seen = [int(s["game_time"]) for s in snapshots if purchase_time <= int(s["game_time"]) < duration]
        if not seen:
            return {"accepted": False, "reason": "item_not_seen_after_purchase"}
        return accepted_interval(purchase_time, seen[0], seen[-1], "terminal_censored", "consumed_on_purchase")

    def in_time(snapshot: dict[str, Any]) -> bool:
        time = int(snapshot["game_time"])
        return time >= purchase_time and (next_purchase is None or time < next_purchase)

    target_count = before_count + 1
    first_index = next(
        (
            index
            for index, snapshot in enumerate(snapshots)
            if in_time(snapshot)
            and item_count(snapshot, item_id) >= target_count
        ),
        None,
    )
    if first_index is None:
        held_before = before[-1] if before else {}
        for snapshot in filter(in_time, snapshots):
            seen_time = int(snapshot["game_time"])
            if seen_time < duration and is_upgrade_transition(item_key, held_before, snapshot, items_by_id):
                return accepted_interval(purchase_time, seen_time, seen_time, "upgraded", "seen_as_upgrade")
        return {
            "accepted": False,
            "reason": "item_not_seen_after_purchase",
        }

    first_seen = int(snapshots[first_index]["game_time"])
    if first_seen >= duration:
        return {
            "accepted": False,
            "reason": "item_first_seen_at_or_after_match_end",
        }

    exit_index: int | None = None
    for index in range(first_index + 1, len(snapshots)):
        if item_count(snapshots[index], item_id) < target_count:
            exit_index = index
            break

    last_index = (exit_index - 1) if exit_index is not None else len(snapshots) - 1
    valid_seen_indices = [
        index
        for index in range(first_index, last_index + 1)
        if int(snapshots[index]["game_time"]) < duration
        and item_count(snapshots[index], item_id) >= target_count
    ]
    if not valid_seen_indices:
        return {
            "accepted": False,
            "reason": "item_has_no_valid_end_state",
        }

    last_seen_index = valid_seen_indices[-1]
    last_seen = int(snapshots[last_seen_index]["game_time"])
    if exit_index is None or exit_index >= len(snapshots):
        end_reason = "terminal_censored"
    elif is_upgrade_transition(
        item_key,
        snapshots[exit_index - 1],
        snapshots[exit_index],
        items_by_id,
    ):
        end_reason = "upgraded"
    else:
        end_reason = "inventory_exit_unknown"

    return accepted_interval(purchase_time, first_seen, last_seen, end_reason,
                             "unknown_exit" if end_reason == "inventory_exit_unknown" else "")


def accepted_interval(purchase_time: int, first_seen: int, last_seen: int, end_reason: str, note: str) -> dict[str, Any]:
    quality = ["validated"]
    inventory_lag = first_seen - purchase_time
    if inventory_lag > 60:
        quality.append("inventory_lag_gt_60")
    if note:
        quality.append(note)
    return {
        "accepted": True,
        "inventory_first_seen_time": first_seen,
        "inventory_last_seen_time": last_seen,
        "end_reason": end_reason,
        "action_quality": ";".join(quality),
        "inventory_lag_seconds": inventory_lag,
    }


def validate_match(
    match: dict[str, Any],
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]], list[int]]:
    od_data = match.get("od_data")
    if not isinstance(od_data, dict) or not od_data.get("has_parsed"):
        raise ValueError("match is not parsed")
    if not od_data.get("has_gcdata"):
        raise ValueError("match has no GC metadata")
    if match.get("patch") != current_patch:
        raise ValueError("match is not on the target patch")
    if match.get("lobby_type") != ranked_lobby:
        raise ValueError("match is not ranked")
    if match.get("game_mode") != ranked_game_mode:
        raise ValueError("match is not ranked All Pick")
    if match.get("human_players") != 10:
        raise ValueError("match does not have ten human players")
    if not isinstance(match.get("radiant_win"), bool):
        raise ValueError("match has no result")
    duration = match.get("duration")
    if not isinstance(duration, (int, float)) or duration <= 0:
        raise ValueError("match has no valid duration")
    check_rank(match)

    players = match_players(match)
    metadata = metadata_players(match)
    slots = ordered_slots(players)
    if set(slots) != set(metadata):
        raise ValueError("match and metadata player slots do not match")
    if any(
        not isinstance(metadata[slot].get("inventory_snapshot"), list)
        for slot in slots
    ):
        raise ValueError("one or more players have no inventory snapshots")
    return players, metadata, slots


def base_action_record(
    match: dict[str, Any],
    source_path: Path,
    player: dict[str, Any],
    item: dict[str, Any],
    purchase_index: int,
    purchase_time: int,
    split: str,
) -> dict[str, Any]:
    player_slot = int(player["player_slot"])
    match_id = int(match["match_id"])
    item_id = int(item["id"])
    return {
        "action_id": f"{match_id}:{player_slot}:{purchase_index}",
        "source_path": str(source_path),
        "match_id": match_id,
        "match_start_time": match.get("start_time"),
        "patch": match.get("patch"),
        "match_duration": match.get("duration"),
        "radiant_win": int(bool(match["radiant_win"])),
        "player_slot": player_slot,
        "team": "radiant" if is_radiant_slot(player_slot) else "dire",
        "hero_id": player.get("hero_id"),
        "item_key": item.get("key"),
        "item_id": item_id,
        "item_name": item.get("dname") or item.get("key"),
        "purchase_log_index": purchase_index,
        "purchase_time": purchase_time,
        "inventory_first_seen_time": "",
        "inventory_last_seen_time": "",
        "start_state_time": max(0, purchase_time - 1),
        "end_state_time": "",
        "end_reason": "",
        "action_quality": "",
        "candidate_status": "excluded",
        "exclusion_reason": "",
        "split": split,
    }


def extract_match_actions(
    match: dict[str, Any],
    *,
    source_path: Path,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
    items_by_key: dict[str, dict[str, Any]],
    items_by_id: dict[int, dict[str, Any]],
    split_plan: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], Counter[str]]:
    players, metadata, slots = validate_match(
        match,
        current_patch=current_patch,
        ranked_lobby=ranked_lobby,
        ranked_game_mode=ranked_game_mode,
    )
    duration = int(match["duration"])
    records: list[dict[str, Any]] = []
    reasons: Counter[str] = Counter()
    for slot in slots:
        player = players[slot]
        metadata_player = metadata[slot]
        purchase_log = player.get("purchase_log")
        if not isinstance(purchase_log, list):
            reasons["missing_purchase_log"] += 1
            continue

        candidates: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
        for purchase_index, purchase in enumerate(purchase_log):
            if not isinstance(purchase, dict):
                continue
            purchase_time = purchase.get("time")
            key = purchase.get("key")
            if (
                not isinstance(purchase_time, (int, float))
                or not isinstance(key, str)
                or int(purchase_time) <= 0
                or int(purchase_time) >= duration
            ):
                continue
            item = items_by_key.get(key)
            if item is not None and is_qualifying_item(item):
                candidates.append((purchase_index, purchase, item))

        if not candidates:
            reasons["no_qualifying_item_purchase"] += 1
            continue

        first_time = int(candidates[0][1]["time"])
        tied = [candidate for candidate in candidates if int(candidate[1]["time"]) == first_time]
        purchase_index, purchase, item = candidates[0]
        record = base_action_record(
            match,
            source_path,
            player,
            item,
            purchase_index,
            first_time,
            split_name(match.get("start_time"), match.get("match_id"), split_plan),
        )
        if len(tied) > 1:
            record["exclusion_reason"] = "tied_first_qualifying_purchase"
            reasons["tied_first_qualifying_purchase"] += 1
            records.append(record)
            continue

        interval = find_inventory_interval(
            metadata_player,
            item_key=str(item["key"]),
            item_id=int(item["id"]),
            purchase_time=first_time,
            duration=duration,
            items_by_id=items_by_id,
            next_purchase=next_same_purchase([(int(p["time"]), str(i["key"])) for _, p, i in candidates], 0),
        )
        if not interval.get("accepted"):
            reason = str(interval["reason"])
            record["exclusion_reason"] = reason
            reasons[reason] += 1
            records.append(record)
            continue

        record.update(
            {
                "inventory_first_seen_time": interval["inventory_first_seen_time"],
                "inventory_last_seen_time": interval["inventory_last_seen_time"],
                "end_state_time": interval["inventory_last_seen_time"],
                "end_reason": interval["end_reason"],
                "action_quality": interval["action_quality"],
                "candidate_status": "accepted",
            }
        )
        records.append(record)
        reasons["accepted"] += 1
    return records, reasons


def write_records(output: Path, records: list[dict[str, Any]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ACTION_FIELDS)
        writer.writeheader()
        writer.writerows(records)


def extract(args: argparse.Namespace) -> int:
    matches_dir = Path(args.matches_dir)
    constants_dir = Path(args.constants_dir)
    output = Path(args.output)
    diagnostics_path = Path(args.diagnostics)
    split_plan = load_split_plan(Path(args.split_plan))
    if args.patch_id is None or args.lobby_type is None or args.game_mode is None:
        current_patch, ranked_lobby, ranked_game_mode = load_target_constants(
            constants_dir
        )
    else:
        current_patch = args.patch_id
        ranked_lobby = args.lobby_type
        ranked_game_mode = args.game_mode
    if args.patch_id is not None:
        current_patch = args.patch_id
    if args.lobby_type is not None:
        ranked_lobby = args.lobby_type
    if args.game_mode is not None:
        ranked_game_mode = args.game_mode

    items_by_key, items_by_id = load_item_constants(
        constants_dir / "items.json"
    )
    paths = sorted(matches_dir.glob("*.json"))
    if not paths:
        raise FileNotFoundError(f"No match JSON files found in {matches_dir}")

    records: list[dict[str, Any]] = []
    match_rejections: Counter[str] = Counter()
    action_reasons: Counter[str] = Counter()
    accepted_matches: set[int] = set()
    for path in paths:
        try:
            match = read_json(path)
            match_records, reasons = extract_match_actions(
                match,
                source_path=path,
                current_patch=current_patch,
                ranked_lobby=ranked_lobby,
                ranked_game_mode=ranked_game_mode,
                items_by_key=items_by_key,
                items_by_id=items_by_id,
                split_plan=split_plan,
            )
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            match_rejections[str(exc)] += 1
            continue
        records.extend(match_records)
        action_reasons.update(reasons)
        if any(record["candidate_status"] == "accepted" for record in match_records):
            accepted_matches.add(int(match["match_id"]))

    write_records(output, records)
    accepted = [
        record for record in records if record["candidate_status"] == "accepted"
    ]
    item_counts = Counter(str(record["item_key"]) for record in accepted)
    diagnostics = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "first_core_item",
        "target_patch": current_patch,
        "ranked_lobby": ranked_lobby,
        "ranked_game_mode": ranked_game_mode,
        "matches_scanned": len(paths),
        "matches_with_accepted_actions": len(accepted_matches),
        "candidate_records": len(records),
        "accepted_actions": len(accepted),
        "excluded_candidates": len(records) - len(accepted),
        "action_reasons": dict(sorted(action_reasons.items())),
        "match_rejections": dict(sorted(match_rejections.items())),
        "accepted_item_counts": dict(item_counts.most_common()),
        "accepted_end_reasons": dict(
            Counter(str(record["end_reason"]) for record in accepted)
        ),
        "accepted_splits": dict(
            Counter(str(record["split"]) for record in accepted)
        ),
    }
    diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
    diagnostics_path.write_text(
        json.dumps(diagnostics, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    print(json.dumps(diagnostics, indent=2))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract first completed-item actions from cached matches"
    )
    parser.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    parser.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--diagnostics", default=str(DEFAULT_DIAGNOSTICS))
    parser.add_argument("--split-plan", default=str(DEFAULT_SPLIT_PLAN))
    parser.add_argument("--patch-id", type=int)
    parser.add_argument("--game-mode", type=int)
    parser.add_argument("--lobby-type", type=int)
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(extract(parse_args()))
