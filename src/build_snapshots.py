"""Build leakage-safe current-state snapshots from parsed OpenDota matches."""

from __future__ import annotations

import os
import argparse
import csv
import json
from bisect import bisect_right
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

try:
    from .match_filters import check_rank
except ImportError:
    from match_filters import check_rank


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_MATCHES_DIR = DATA_DIR / "matches"
DEFAULT_CONSTANTS_DIR = DATA_DIR / "constants"
DEFAULT_OUTPUT = DATA_DIR / "snapshots.csv"
DEFAULT_MANIFEST = DATA_DIR / "snapshot_manifest.jsonl"
VISION_GRID_SIZE = 8
VISION_MIN = 64.0
VISION_MAX = 192.0
RECENT_VISION_SECONDS = 180


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def is_radiant_slot(player_slot: int) -> bool:
    return player_slot < 128


def side_prefix(player_slot: int) -> str:
    return "r" if is_radiant_slot(player_slot) else "d"


def metadata_players(match: dict[str, Any]) -> dict[int, dict[str, Any]]:
    metadata = match.get("metadata")
    data = metadata.get("data") if isinstance(metadata, dict) else None
    inner = data.get("metadata") if isinstance(data, dict) else None
    teams = inner.get("teams") if isinstance(inner, dict) else None
    if not isinstance(teams, list):
        return {}

    result: dict[int, dict[str, Any]] = {}
    for team in teams:
        if not isinstance(team, dict):
            continue
        for player in team.get("players", []):
            if not isinstance(player, dict):
                continue
            slot = player.get("player_slot")
            if isinstance(slot, int):
                result[slot] = player
    return result


def match_players(match: dict[str, Any]) -> dict[int, dict[str, Any]]:
    result: dict[int, dict[str, Any]] = {}
    for player in match.get("players", []):
        slot = player.get("player_slot")
        if isinstance(slot, int):
            result[slot] = player
    return result


def ordered_slots(players: dict[int, dict[str, Any]]) -> list[int]:
    radiant = sorted(slot for slot in players if is_radiant_slot(slot))
    dire = sorted(slot for slot in players if not is_radiant_slot(slot))
    if len(radiant) != 5 or len(dire) != 5:
        raise ValueError("match does not contain five players per team")
    return radiant + dire


def latest_at_or_before(
    values: list[dict[str, Any]], timestamp: int
) -> dict[str, Any] | None:
    usable = [
        value
        for value in values
        if isinstance(value, dict) and isinstance(value.get("game_time"), (int, float))
    ]
    usable.sort(key=lambda value: float(value["game_time"]))
    selected: dict[str, Any] | None = None
    for value in usable:
        if float(value["game_time"]) <= timestamp:
            selected = value
        else:
            break
    return selected


def time_series_value(
    player: dict[str, Any], field: str, timestamp: int
) -> int | float | None:
    times = player.get("times")
    values = player.get(field)
    if not isinstance(times, list) or not isinstance(values, list):
        return None
    length = min(len(times), len(values))
    pairs = [
        (int(times[index]), values[index])
        for index in range(length)
        if isinstance(times[index], (int, float))
    ]
    if not pairs:
        return None
    timestamps = [pair[0] for pair in pairs]
    index = bisect_right(timestamps, timestamp) - 1
    if index < 0:
        return None
    value = pairs[index][1]
    return value if isinstance(value, (int, float)) else None


def match_advantage_value(
    match: dict[str, Any], field: str, timestamp: int
) -> int | float | None:
    values = match.get(field)
    if not isinstance(values, list) or not values:
        return None
    index = min(max(timestamp // 60, 0), len(values) - 1)
    value = values[index]
    return value if isinstance(value, (int, float)) else None


def normalize_slots(value: Any, count: int) -> list[int]:
    if isinstance(value, list):
        result = [
            int(item) if isinstance(item, (int, float)) else 0 for item in value
        ]
    elif isinstance(value, (int, float)):
        result = [int(value)]
    else:
        result = []
    return (result + [0] * count)[:count]


def inventory_features(
    metadata_player: dict[str, Any], timestamp: int
) -> dict[str, Any]:
    snapshots = metadata_player.get("inventory_snapshot")
    if not isinstance(snapshots, list):
        return {
            "snapshot": None,
            "age": None,
            "complete": False,
            "level": None,
            "items": [0] * 6,
            "backpack": [0] * 3,
            "neutral": 0,
        }

    snapshot = latest_at_or_before(snapshots, timestamp)
    if snapshot is None:
        return {
            "snapshot": None,
            "age": None,
            "complete": False,
            "level": None,
            "items": [0] * 6,
            "backpack": [0] * 3,
            "neutral": 0,
        }

    game_time = int(snapshot["game_time"])
    neutral_value = snapshot.get("neutral_item_id", snapshot.get("neutral_item", 0))
    neutral = normalize_slots(neutral_value, 1)[0]
    level = snapshot.get("level")
    return {
        "snapshot": snapshot,
        "age": timestamp - game_time,
        "complete": isinstance(level, (int, float)),
        "level": int(level) if isinstance(level, (int, float)) else None,
        "items": normalize_slots(snapshot.get("item_id"), 6),
        "backpack": normalize_slots(snapshot.get("backpack_item_id"), 3),
        "neutral": neutral,
    }


def ability_features(
    metadata_player: dict[str, Any], timestamp: int
) -> tuple[dict[str, int] | None, bool]:
    upgrades = metadata_player.get("ability_upgrades")
    level_times = metadata_player.get("level_up_times")
    if not isinstance(upgrades, list) or not isinstance(level_times, list):
        return None, False

    upgrades = [
        int(value) for value in upgrades if isinstance(value, (int, float))
    ]
    level_times = [
        int(value) for value in level_times if isinstance(value, (int, float))
    ]
    if not upgrades:
        return {}, True

    if len(upgrades) == len(level_times) + 1:
        event_times = [0] + level_times
    elif len(upgrades) == len(level_times):
        event_times = level_times
    else:
        # The API does not expose enough timing information to place unusual
        # multi-upgrade sequences without inventing timestamps.
        return None, False

    counts: Counter[str] = Counter()
    for ability_id, event_time in zip(upgrades, event_times):
        if event_time <= timestamp:
            counts[str(ability_id)] += 1
    return dict(counts), True


def event_time(event: dict[str, Any]) -> int | None:
    value = event.get("time")
    return int(value) if isinstance(value, (int, float)) else None


def event_key(event: dict[str, Any]) -> str:
    return str(event.get("key", ""))


def event_team(player_slot: int) -> str:
    return "r" if is_radiant_slot(player_slot) else "d"


def vision_grid_index(value: Any) -> int | None:
    if not isinstance(value, (int, float)):
        return None
    normalized = (float(value) - VISION_MIN) / (VISION_MAX - VISION_MIN)
    index = int(normalized * VISION_GRID_SIZE)
    return max(0, min(VISION_GRID_SIZE - 1, index))


def build_vision_state(
    players: dict[int, dict[str, Any]], timestamp: int
) -> dict[str, int]:
    active: dict[tuple[str, str], dict[str, Any]] = {}
    placements: list[tuple[int, str, str, dict[str, Any]]] = []
    removals: list[tuple[int, str, str, dict[str, Any]]] = []

    for slot, player in players.items():
        team = event_team(slot)
        for kind, placed_field, left_field in (
            ("obs", "obs_log", "obs_left_log"),
            ("sen", "sen_log", "sen_left_log"),
        ):
            for event in player.get(placed_field, []):
                if isinstance(event, dict) and event_time(event) is not None:
                    placements.append((event_time(event), kind, team, event))
            for event in player.get(left_field, []):
                if isinstance(event, dict) and event_time(event) is not None:
                    removals.append((event_time(event), kind, team, event))

    placements.sort(key=lambda item: item[0])
    removals.sort(key=lambda item: item[0])

    for event_timestamp, kind, team, event in placements:
        if event_timestamp > timestamp:
            break
        handle = event.get("ehandle")
        key = (
            kind,
            f"handle:{handle}"
            if handle is not None
            else f"fallback:{team}:{event_key(event)}:{event_timestamp}",
        )
        active[key] = {
            "kind": kind,
            "team": team,
            "x": event.get("x"),
            "y": event.get("y"),
            "time": event_timestamp,
            "key": event_key(event),
        }

    for event_timestamp, kind, team, event in removals:
        if event_timestamp > timestamp:
            break
        handle = event.get("ehandle")
        if handle is not None:
            active.pop((kind, f"handle:{handle}"), None)
            continue
        candidates = [
            key
            for key, value in active.items()
            if value["kind"] == kind
            and value["team"] == team
            and event_key(value) == event_key(event)
        ]
        if candidates:
            active.pop(candidates[0], None)

    result = {
        "obs_active_r": 0,
        "obs_active_d": 0,
        "sen_active_r": 0,
        "sen_active_d": 0,
        "obs_recent_r": 0,
        "obs_recent_d": 0,
        "sen_recent_r": 0,
        "sen_recent_d": 0,
        "obs_removed_recent_r": 0,
        "obs_removed_recent_d": 0,
        "sen_removed_recent_r": 0,
        "sen_removed_recent_d": 0,
    }
    for kind, team, x_index, y_index in (
        ("obs", "r", x, y)
        for x in range(VISION_GRID_SIZE)
        for y in range(VISION_GRID_SIZE)
    ):
        result[f"vision_{kind}_{team}_{x_index}_{y_index}"] = 0
        result[f"vision_{kind}_d_{x_index}_{y_index}"] = 0
        result[f"vision_sen_{team}_{x_index}_{y_index}"] = 0
        result[f"vision_sen_d_{x_index}_{y_index}"] = 0

    for value in active.values():
        kind = value["kind"]
        team = value["team"]
        result[f"{kind}_active_{team}"] += 1
        x_index = vision_grid_index(value.get("x"))
        y_index = vision_grid_index(value.get("y"))
        if x_index is not None and y_index is not None:
            result[f"vision_{kind}_{team}_{x_index}_{y_index}"] += 1

    recent_start = timestamp - RECENT_VISION_SECONDS
    for event_timestamp, kind, team, _ in placements:
        if recent_start < event_timestamp <= timestamp:
            result[f"{kind}_recent_{team}"] += 1
    for event_timestamp, kind, team, _ in removals:
        if recent_start < event_timestamp <= timestamp:
            result[f"{kind}_removed_recent_{team}"] += 1
    return result


def building_state(
    objectives: list[dict[str, Any]], timestamp: int
) -> dict[str, int]:
    state = {
        "radiant_towers_destroyed": 0,
        "dire_towers_destroyed": 0,
        "radiant_barracks_destroyed": 0,
        "dire_barracks_destroyed": 0,
        "radiant_ancient_destroyed": 0,
        "dire_ancient_destroyed": 0,
    }
    for objective in objectives:
        if not isinstance(objective, dict):
            continue
        if objective.get("type") != "building_kill":
            continue
        timestamp_value = event_time(objective)
        if timestamp_value is None or timestamp_value > timestamp:
            continue
        key = event_key(objective)
        team = "radiant" if "goodguys" in key else "dire" if "badguys" in key else None
        if team is None:
            continue
        if "tower" in key:
            state[f"{team}_towers_destroyed"] += 1
        elif "rax" in key or "barracks" in key:
            state[f"{team}_barracks_destroyed"] += 1
        elif "fort" in key or "ancient" in key:
            state[f"{team}_ancient_destroyed"] += 1
    return state


def snapshot_times(match: dict[str, Any]) -> list[int]:
    duration = match.get("duration")
    if not isinstance(duration, (int, float)) or duration <= 0:
        return []
    times: set[int] = set()
    for player in match.get("players", []):
        for value in player.get("times", []):
            if isinstance(value, (int, float)) and 0 <= value < duration:
                times.add(int(value))
    return sorted(times)


def player_columns(row: dict[str, Any], prefix: str, player: dict[str, Any],
                   metadata_player: dict[str, Any], timestamp: int) -> None:
    inventory = inventory_features(metadata_player, timestamp)
    abilities, ability_quality = ability_features(metadata_player, timestamp)
    row[f"hero_{prefix}"] = player.get("hero_id")
    row[f"xp_{prefix}"] = time_series_value(player, "xp_t", timestamp)
    row[f"gold_{prefix}"] = time_series_value(player, "gold_t", timestamp)
    row[f"networth_{prefix}"] = time_series_value(
        player, "networth_t", timestamp
    )
    row[f"level_{prefix}"] = inventory["level"]
    row[f"inventory_age_{prefix}"] = inventory["age"]
    row[f"inventory_quality_{prefix}"] = int(inventory["complete"])
    row[f"ability_quality_{prefix}"] = int(ability_quality)
    row[f"ability_state_{prefix}"] = json.dumps(
        abilities, sort_keys=True, separators=(",", ":")
    )
    for index, item_id in enumerate(inventory["items"]):
        row[f"item_{prefix}_{index}"] = item_id
    for index, item_id in enumerate(inventory["backpack"]):
        row[f"backpack_{prefix}_{index}"] = item_id
    row[f"neutral_{prefix}"] = inventory["neutral"]


def add_team_features(row: dict[str, Any]) -> None:
    metrics = ("xp", "gold", "networth", "level")
    for metric in metrics:
        radiant = [
            row.get(f"{metric}_r{index}") for index in range(5)
        ]
        dire = [row.get(f"{metric}_d{index}") for index in range(5)]
        radiant = [float(value) for value in radiant if isinstance(value, (int, float))]
        dire = [float(value) for value in dire if isinstance(value, (int, float))]
        if not radiant or not dire:
            continue
        row[f"{metric}_total_r"] = sum(radiant)
        row[f"{metric}_total_d"] = sum(dire)
        row[f"{metric}_mean_r"] = sum(radiant) / len(radiant)
        row[f"{metric}_mean_d"] = sum(dire) / len(dire)
        row[f"{metric}_max_r"] = max(radiant)
        row[f"{metric}_max_d"] = max(dire)
        row[f"{metric}_min_r"] = min(radiant)
        row[f"{metric}_min_d"] = min(dire)
        row[f"{metric}_spread_r"] = max(radiant) - min(radiant)
        row[f"{metric}_spread_d"] = max(dire) - min(dire)
        row[f"{metric}_total_diff"] = row[f"{metric}_total_r"] - row[f"{metric}_total_d"]
        row[f"{metric}_mean_diff"] = row[f"{metric}_mean_r"] - row[f"{metric}_mean_d"]
        row[f"{metric}_max_diff"] = row[f"{metric}_max_r"] - row[f"{metric}_max_d"]
        row[f"{metric}_min_diff"] = row[f"{metric}_min_r"] - row[f"{metric}_min_d"]
        row[f"{metric}_spread_diff"] = (
            row[f"{metric}_spread_r"] - row[f"{metric}_spread_d"]
        )


def fieldnames() -> list[str]:
    names = [
        "match_id",
        "match_start_time",
        "patch",
        "snapshot_time",
        "match_duration",
        "radiant_win",
    ]
    for side in ("r", "d"):
        for index in range(5):
            prefix = f"{side}{index}"
            names.extend(
                [
                    f"hero_{prefix}",
                    f"xp_{prefix}",
                    f"gold_{prefix}",
                    f"networth_{prefix}",
                    f"level_{prefix}",
                    f"inventory_age_{prefix}",
                    f"inventory_quality_{prefix}",
                    f"ability_quality_{prefix}",
                    f"ability_state_{prefix}",
                ]
            )
            names.extend(f"item_{prefix}_{slot}" for slot in range(6))
            names.extend(f"backpack_{prefix}_{slot}" for slot in range(3))
            names.append(f"neutral_{prefix}")
    names.extend(
        [
            "obs_active_r",
            "obs_active_d",
            "sen_active_r",
            "sen_active_d",
            "obs_recent_r",
            "obs_recent_d",
            "sen_recent_r",
            "sen_recent_d",
            "obs_removed_recent_r",
            "obs_removed_recent_d",
            "sen_removed_recent_r",
            "sen_removed_recent_d",
            "radiant_towers_destroyed",
            "dire_towers_destroyed",
            "radiant_barracks_destroyed",
            "dire_barracks_destroyed",
            "radiant_ancient_destroyed",
            "dire_ancient_destroyed",
            "radiant_gold_adv_api",
            "radiant_xp_adv_api",
        ]
    )
    for metric in ("xp", "gold", "networth", "level"):
        names.extend(
            [
                f"{metric}_total_r",
                f"{metric}_total_d",
                f"{metric}_mean_r",
                f"{metric}_mean_d",
                f"{metric}_max_r",
                f"{metric}_max_d",
                f"{metric}_min_r",
                f"{metric}_min_d",
                f"{metric}_spread_r",
                f"{metric}_spread_d",
                f"{metric}_total_diff",
                f"{metric}_mean_diff",
                f"{metric}_max_diff",
                f"{metric}_min_diff",
                f"{metric}_spread_diff",
            ]
        )
    for kind in ("obs", "sen"):
        for side in ("r", "d"):
            names.extend(
                f"vision_{kind}_{side}_{x}_{y}"
                for x in range(VISION_GRID_SIZE)
                for y in range(VISION_GRID_SIZE)
            )
    return names


def build_match_rows(
    match: dict[str, Any],
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
    timestamps: Iterable[int] | None = None,
) -> list[dict[str, Any]]:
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

    if timestamps is None:
        times = snapshot_times(match)
    else:
        duration = match.get("duration")
        if not isinstance(duration, (int, float)) or duration <= 0:
            times = []
        else:
            times = sorted(
                {
                    int(timestamp)
                    for timestamp in timestamps
                    if isinstance(timestamp, (int, float))
                    and 0 <= int(timestamp) < duration
                }
            )
    if not times:
        raise ValueError("match has no valid snapshot times")

    radiant_slots = [slot for slot in slots if is_radiant_slot(slot)]
    dire_slots = [slot for slot in slots if not is_radiant_slot(slot)]
    rows: list[dict[str, Any]] = []
    for timestamp in times:
        row: dict[str, Any] = {
            "match_id": match.get("match_id"),
            "match_start_time": match.get("start_time"),
            "patch": match.get("patch"),
            "snapshot_time": timestamp,
            "match_duration": match.get("duration"),
            "radiant_win": int(bool(match["radiant_win"])),
        }
        for side, side_slots in (("r", radiant_slots), ("d", dire_slots)):
            for index, slot in enumerate(side_slots):
                player_columns(
                    row,
                    f"{side}{index}",
                    players[slot],
                    metadata[slot],
                    timestamp,
                )
        row.update(build_vision_state(players, timestamp))
        row.update(building_state(match.get("objectives", []), timestamp))
        row["radiant_gold_adv_api"] = match_advantage_value(
            match, "radiant_gold_adv", timestamp
        )
        row["radiant_xp_adv_api"] = match_advantage_value(
            match, "radiant_xp_adv", timestamp
        )
        add_team_features(row)
        rows.append(row)
    return rows


def write_rows(output: Path, rows: Iterable[dict[str, Any]]) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    names = fieldnames()
    count = 0
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=names, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name) for name in names})
            count += 1
    return count


def build(args: argparse.Namespace) -> int:
    matches_dir = Path(args.matches_dir)
    constants_dir = Path(args.constants_dir)
    output = Path(args.output)
    manifest = Path(args.manifest)
    paths = sorted(matches_dir.glob("*.json"))
    if not paths:
        raise FileNotFoundError(f"No match JSON files found in {matches_dir}")

    if args.patch_id is None:
        patches = json.loads(
            (constants_dir / "patch.json").read_text(encoding="utf-8")
        )
        current_patch = max(patches, key=lambda patch: int(patch["id"]))
        patch_id = int(current_patch["id"])
    else:
        patch_id = args.patch_id
    if args.game_mode is None:
        game_modes = json.loads(
            (constants_dir / "game_mode.json").read_text(encoding="utf-8")
        )
        game_mode = next(
            int(value["id"])
            for value in game_modes.values()
            if value.get("name") == "game_mode_all_draft"
        )
    else:
        game_mode = args.game_mode
    if args.lobby_type is None:
        lobby_types = json.loads(
            (constants_dir / "lobby_type.json").read_text(encoding="utf-8")
        )
        lobby_type = next(
            int(value["id"])
            for value in lobby_types.values()
            if value.get("name") == "lobby_type_ranked"
        )
    else:
        lobby_type = args.lobby_type

    all_rows: list[dict[str, Any]] = []
    manifest_records: list[dict[str, Any]] = []
    for path in paths:
        try:
            match = read_json(path)
            rows = build_match_rows(
                match,
                current_patch=patch_id,
                ranked_lobby=lobby_type,
                ranked_game_mode=game_mode,
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            record = {
                "path": str(path),
                "accepted": False,
                "reason": str(exc),
                "rows": 0,
            }
            manifest_records.append(record)
            print(f"{path.name}: rejected: {exc}")
            continue

        all_rows.extend(rows)
        record = {
            "path": str(path),
            "match_id": match.get("match_id"),
            "accepted": True,
            "reason": "accepted",
            "rows": len(rows),
        }
        manifest_records.append(record)
        print(f"{path.name}: {len(rows)} snapshots")

    rows_written = write_rows(output, all_rows)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        "\n".join(json.dumps(record, ensure_ascii=True) for record in manifest_records)
        + ("\n" if manifest_records else ""),
        encoding="utf-8",
    )
    print(
        f"Wrote {rows_written} snapshots from "
        f"{sum(record['accepted'] for record in manifest_records)} matches "
        f"to {output}"
    )
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build current-state snapshots from parsed match JSON"
    )
    parser.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    parser.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    parser.add_argument("--patch-id", type=int)
    parser.add_argument("--game-mode", type=int)
    parser.add_argument("--lobby-type", type=int)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(build(parse_args()))
