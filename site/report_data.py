"""/data/report.json: what the "your games" report on /me/ needs besides draft.json.

draft.json already has each hero + item ΔW and the enemy adjustments (the counter build tool).
This adds the STRATZ item id -> item key map, which items build into which, which are boots,
and the timing curves (site.json build.curves) for the items the report can compare.
pos_minutes adds the usual minute per hero + position (the 7.42a hero files), for the match report card.
role_strength adds each hero's win rate per position (the 7.42a hero files), for the hero pool coach.

The two buy floors live here, in one place: an item needs MIN_ITEM_BUYS buys across all heroes
and MIN_HERO_BUYS on the player's hero before the report compares it or suggests it.
"""

from __future__ import annotations

MIN_ITEM_BUYS = 500
MIN_HERO_BUYS = 100
SMALL_HERO_BUYS = 500   # a comparison resting on fewer buys on the hero is marked "smaller sample"


def all_parts(items: dict, key: str, seen: set[str] | None = None) -> set[str]:
    """Every item that builds into `key`, however deep (dotaconstants recipe tree)."""
    seen = set() if seen is None else seen
    for part in (items.get(key) or {}).get("components") or []:
        if part not in seen:
            seen.add(part)
            all_parts(items, part, seen)
    return seen


MIN_ROLE_GAMES = 300   # a hero + position needs this many games before the hero pool coach uses its win rate


def role_strength(positions: dict) -> dict:
    """{"hero:pos": [games, win rate, low, high, home]} from the 7.42a hero files' positions["1".."5"]
    (win rate and its interval in %). Only positions with MIN_ROLE_GAMES+ games.
    home is 1 when that role's build is the hero page itself (/heroes/<slug>/, herobuild default_position:
    the most played role with 60%+ of games), else 0 (/heroes/<slug>/pos-<n>/)."""
    out = {}
    for hero, by_pos in sorted(positions.items(), key=lambda kv: int(kv[0])):
        played = sorted(((k, v) for k, v in by_pos.items() if k != "all"), key=lambda kv: -(kv[1].get("games") or 0))
        home = played[0][0] if played and (played[0][1].get("share") or 0) >= 60 else None
        for pos in ("1", "2", "3", "4", "5"):
            row = by_pos.get(pos) or {}
            games = row.get("games") or 0
            if games >= MIN_ROLE_GAMES and all(row.get(k) is not None for k in ("wr", "lo", "hi")):
                out[f"{hero}:{pos}"] = [games, round(row["wr"], 1), round(row["lo"], 1), round(row["hi"], 1), int(pos == home)]
    return out


def pos_minutes(positions: dict, eligible: set) -> dict:
    """{"hero:pos:item": [median minute, buys]} from the 7.42a hero files' positions["1".."5"].items.
    Only items the report already compares on that hero, with MIN_HERO_BUYS+ buys in that position:
    a thinner position falls back to the all-roles minute in the browser."""
    out = {}
    for hero, by_pos in sorted(positions.items(), key=lambda kv: int(kv[0])):
        for pos in ("1", "2", "3", "4", "5"):
            for row in (by_pos.get(pos) or {}).get("items") or []:
                key, n, minute = row.get("key"), row.get("n") or 0, row.get("median_min")
                if (hero, key) in eligible and n >= MIN_HERO_BUYS and minute is not None:
                    out[f"{hero}:{pos}:{key}"] = [round(minute, 1), n]
    return out


def report_data(draft: dict, constants: dict, curves: dict, since: int, roles: dict,
                positions: dict | None = None) -> dict:
    """roles: config/item_roles.json "roles", {group: [item keys]}.
    positions: {hero id: the hero file's "positions"} (7.42a export), for pos_minutes and role_strength; None leaves them empty."""
    items = constants.get("items") or {}
    known = draft["items"]
    big = {k for k in known if draft["item_all"].get(k, [0, 0])[1] >= MIN_ITEM_BUYS}
    parts = {k: sorted(all_parts(items, k) & set(known)) for k in known}

    boots = sorted(k for k in known if k == "boots" or "boots" in all_parts(items, k))
    role = {k: group for group, keys in roles.items() for k in keys if k in known}
    role.update({k: "boots" for k in boots})

    def points(kind: str, name: str) -> list:
        # site.json: [minute, dW points, low, high, buys] -> [minute, dW tenths, buys], plus [low, high] minute if stored
        curve = curves[kind][name]
        edges = curves.get("edges", {}).get(kind, {}).get(name) or []
        edges = [[e] for e in edges] if len(edges) == len(curve) else [[]] * len(curve)
        return [[p[0], int(round(p[1] * 10)), p[4], *e] for p, e in zip(curve, edges)]

    eligible = {(hero, key) for hero, rows in draft["hero"].items() for key, row in rows.items()
                if key in big and row[1] >= MIN_HERO_BUYS}
    return {
        "since": since,
        "min_item_buys": MIN_ITEM_BUYS,
        "min_hero_buys": MIN_HERO_BUYS,
        "small_hero_buys": SMALL_HERO_BUYS,
        "ids": {str(items[k]["id"]): k for k in known if k in items and "id" in items[k]},
        "parts": {k: v for k, v in parts.items() if v},
        "roles": role,
        "curves": {
            "item": {k: points("item", k) for k in curves.get("item") or {} if k in big},
            "hero_item": {k: points("hero_item", k) for k in curves.get("hero_item") or {}
                          if tuple(k.split(":", 1)) in eligible},
        },
        "pos_minutes": pos_minutes(positions or {}, eligible),
        "role_strength": role_strength(positions or {}),
    }
