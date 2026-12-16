"""Phase 1 filters shared by every pipeline stage: the rank floor and the
"first core item" rule. Both are set in config/phase1.json so they can be
changed without touching code.
"""

from __future__ import annotations

import json
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "phase1.json"


@lru_cache(maxsize=1)
def config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def min_avg_rank_tier() -> int:
    return int(config()["min_avg_rank_tier"])


def average_rank_tier(match: dict[str, Any]) -> float | None:
    """Mean of the players' OpenDota rank_tier values (e.g. 62 = Ancient 2).
    Players with a hidden rank are skipped; None if nobody has one."""
    tiers = [
        player["rank_tier"]
        for player in match.get("players") or []
        if isinstance(player, dict)
        and isinstance(player.get("rank_tier"), (int, float))
        and not isinstance(player.get("rank_tier"), bool)
        and player["rank_tier"] > 0
    ]
    return sum(tiers) / len(tiers) if tiers else None


def check_rank(match: dict[str, Any]) -> None:
    """Raise ValueError if the match is below the configured rank floor.

    OpenDota's own match list rounds the average to a whole tier, so a match
    whose exact average rounds up to the floor is kept.
    """
    average = average_rank_tier(match)
    if average is None:
        raise ValueError("match has no player ranks")
    if round(average) < min_avg_rank_tier():
        raise ValueError("match is below the rank floor")


def is_core_item(key: str, item: dict[str, Any]) -> bool:
    """True if this OpenDota item counts as a core item for first-item WPA."""
    rule = config()["core_items"]
    if key in rule.get("exclude", []):
        return False
    if key in rule.get("include", []):
        return True
    cost = item.get("cost")
    return bool(
        item.get("created")
        and not key.startswith("recipe_")
        and not str(item.get("qual") or "").lower().startswith("consumable")
        and isinstance(cost, (int, float))
        and cost >= rule["min_cost"]
    )


PATCH_WINDOW_PATH = ROOT / "config" / "patch_window.json"


@lru_cache(maxsize=1)
def patch_window() -> dict[str, Any] | None:
    """The letter-patch window from config/patch_window.json, or None if the
    file is missing (then only OpenDota's patch id is checked, as before)."""
    if not PATCH_WINDOW_PATH.exists():
        return None
    return json.loads(PATCH_WINDOW_PATH.read_text(encoding="utf-8"))


def effective_window(window: dict[str, Any] | None, patches: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The window to collect in. When OpenDota lists a newer numbered patch than the
    config window's (e.g. 7.43 after 7.42a), move to it automatically: games from its
    release date on. Letter patches (7.42b) don't get a new OpenDota id, so those still
    need config/patch_window.json edited by hand."""
    if not patches:
        return window
    newest = max(patches, key=lambda p: int(p["id"]))
    if window and int(newest["id"]) <= int(window.get("opendota_patch_id") or 0):
        return window
    date = newest.get("date")
    try:
        start = int(datetime.fromisoformat(str(date).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return window
    return {"name": str(newest.get("name")), "opendota_patch_id": int(newest["id"]),
            "min_start_time": start, "max_start_time": None, "removed_items": [], "new_items": [],
            "auto": True, "note": "auto: newest OpenDota patch, from its release date"}


def in_patch_window(start_time: Any, window: dict[str, Any] | None = None) -> bool:
    """True if a game that started at start_time (unix seconds) is inside the
    patch window. Always True when there is no window."""
    window = patch_window() if window is None else window
    if not window:
        return True
    if not isinstance(start_time, (int, float)) or isinstance(start_time, bool):
        return False
    low, high = window.get("min_start_time"), window.get("max_start_time")
    if low is not None and start_time < low:
        return False
    return not (high is not None and start_time >= high)
