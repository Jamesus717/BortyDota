"""What changed since the last data: old draft.json against new draft.json, per hero. Pure, no files.

A row is [item, old, new, buys old, buys new]; old and new are the hero's item number (dW) in tenths of a
point, as in draft.json. A move is listed only when both sides have MIN_BUYS+ buys and it is MIN_MOVE or
more AND at least NOISES times the noise of the difference.
"""
from __future__ import annotations

import math

MIN_BUYS = 100
MIN_MOVE = 5   # tenths of a point
NOISES = 3
PER_SIDE = 3   # up to this many up and this many down per hero


def noise(n: int, sd: float, k: int) -> float:
    """Standard error of one draft.json number: n buys of spread sd, shrunk n / (n + k) of the way."""
    return sd * math.sqrt(n) / (n + k)


def counts(key: str, cost: float | None, rule: dict) -> bool:
    """The site's core item rule (config/core_items.json): consumables and cheap pickups are out."""
    return key not in rule.get("exclude", []) and (key in rule.get("include", []) or (cost or 0) >= rule["min_cost"])


def readable(old) -> bool:
    """True if `old` has everything diff() reads from the previous export, in the right shape."""
    try:
        old["generated"] + "", old["method"]["k_hero"] + 0, old.get("scope", {}).get("patch")
        for items in old["hero"].values():
            for row in items.values():
                row[0] + 0, row[1] + 0
    except (AttributeError, IndexError, KeyError, TypeError):
        return False
    return True


def diff(old: dict, new: dict, sd: float, rule: dict) -> dict | None:
    """The data/changes.json content, or None when the new data is not newer than the old."""
    dates = old["generated"][:10], new["generated"][:10]
    if dates[0] >= dates[1]:
        return None
    heroes = {}
    for hero, items in new["hero"].items():
        moved = []
        for key, row in items.items():
            was = old["hero"].get(hero, {}).get(key)
            info = new["items"].get(key)
            if not was or not info or not counts(key, info[2], rule) or min(was[1], row[1]) < MIN_BUYS:
                continue
            move = abs(row[0] - was[0])
            spread = math.hypot(noise(was[1], sd, old["method"]["k_hero"]), noise(row[1], sd, new["method"]["k_hero"]))
            if move >= MIN_MOVE and move >= NOISES * spread:
                moved.append([key, was[0], row[0], was[1], row[1]])
        moved.sort(key=lambda r: (-abs(r[2] - r[1]), r[0]))
        up = [r for r in moved if r[2] > r[1]][:PER_SIDE]
        down = [r for r in moved if r[2] < r[1]][:PER_SIDE]
        if up or down:
            heroes[hero] = {"up": up, "down": down}
    return {"old": dates[0], "new": dates[1],
            "patch": [old.get("scope", {}).get("patch"), new.get("scope", {}).get("patch")], "heroes": heroes}
