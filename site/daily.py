"""The daily item question (/daily/): which item pairs are clear enough to ask about. Pure, no files.

A question is one enemy hero and two items. The numbers are draft.json's item-vs-enemy cells with the enemy's
average taken off (as the item pages show them): how much better or worse than its usual the item did, for all
buyers together, when that hero was on the enemy team. The player's own hero is not in those cells.
"""
from __future__ import annotations

import hashlib
import math
from itertools import combinations

from changes import counts, noise

MIN_BUYS = 1000       # each side
MIN_GAP = 15          # tenths of a point
NOISES = 2            # standard errors of the difference
MAX_COST_GAP = 0.25   # of the dearer item
HERO_GAP = 14         # days before an enemy hero may come back
MAX_QUESTIONS = 200
MIN_QUESTIONS = 60    # fewer: no page
BOOTS = {"arcane_boots", "berserkers_sabatons", "boots_of_bearing", "guardian_greaves", "phase_boots",
         "power_treads", "tranquil_boots", "travel_boots", "travel_boots_2"}


def mix(*parts) -> str:
    """A fixed shuffle: same input, same order, on every machine."""
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()


def clear(a: tuple[int, int], b: tuple[int, int], sd: float, k: int) -> bool:
    """Two (tenths, buys) cells far enough apart to have one right answer."""
    (x, n), (y, m) = a, b
    if min(n, m) < MIN_BUYS or abs(x - y) < MIN_GAP:
        return False
    if (x * (n + k) / n - y * (m + k) / m) * (x - y) <= 0:   # the shrinking must not have swapped them
        return False
    return abs(x - y) >= NOISES * math.hypot(noise(n, sd, k), noise(m, sd, k))


def pairs(vs: dict, costs: dict, heroes: set[str], sd: float, k: int, rule: dict) -> dict[str, list[tuple[str, str]]]:
    """{enemy hero id: [(item, item), ...]} for every pair that may be asked. vs: {item: {hero id: (tenths, buys)}}."""
    items = sorted(key for key in vs if key not in BOOTS and costs.get(key) and counts(key, costs[key], rule))
    found = {}
    for a, b in combinations(items, 2):
        if abs(costs[a] - costs[b]) > MAX_COST_GAP * max(costs[a], costs[b]):
            continue
        for hero in vs[a].keys() & vs[b].keys() & heroes:
            if clear(vs[a][hero], vs[b][hero], sd, k):
                found.setdefault(hero, []).append((a, b))
    return found


def questions(found: dict[str, list[tuple[str, str]]]) -> list[tuple[str, str, str]]:
    """(hero id, item A, item B) in day order: round after round of one question per hero, the least used items
    first. No hero twice within HERO_GAP days, also where the list wraps round to the start."""
    left = {hero: sorted(rows, key=lambda p: mix(hero, *p)) for hero, rows in found.items()}
    used: dict[str, int] = {}
    asked, out = set(), []
    order = sorted(left, key=mix)
    while len(out) < MAX_QUESTIONS:
        start = len(out)
        for hero in order:
            if len(out) >= MAX_QUESTIONS or hero in (q[0] for q in out[-(HERO_GAP - 1):]):
                continue
            fresh = [p for p in left[hero] if p not in asked]
            if not fresh:
                continue
            a, b = min(fresh, key=lambda p: (max(used.get(p[0], 0), used.get(p[1], 0)),
                                             used.get(p[0], 0) + used.get(p[1], 0), mix(hero, *p)))
            asked.add((a, b))
            for key in (a, b):
                used[key] = used.get(key, 0) + 1
            if int(mix(a, hero, b), 16) % 2:   # so the right answer is not always on one side
                a, b = b, a
            out.append((hero, a, b))
        if len(out) == start:
            break
    while out and {q[0] for q in out[:HERO_GAP - 1]} & {q[0] for q in out[-(HERO_GAP - 1):]} and len(out) >= 2 * HERO_GAP:
        out.pop()
    return out
