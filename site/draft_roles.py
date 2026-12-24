"""/data/draft-roles.json: each hero's item ΔW per role, for the counter build page's role picker.

The 7.42a hero files already hold every item's mean 5-minute ΔW (`dw5`, points) and buys (`n`) per position
('1'..'5'), measured the same way as src/export_draft.py's raw ΔW. So the page needs no new export: this
re-keys that data to draft.json's units (tenths of a point) and keeps only items the hero has a draft row for.
draft.js shrinks each role number toward the hero's all-role base (scoreDraft), so a thin role stays modest.

Shape: {"roles": {hero_id: {pos: {"g": games, "i": {item_key: [ΔW tenths, buys]}}}},
        "all": {hero_id: {"g": games, "i": {item_key: buys}}}}   (all roles: only for buy shares)
"""

from __future__ import annotations

POSITIONS = ("1", "2", "3", "4", "5")
MIN_ROLE_BUYS = 15     # same floor as export_draft.MIN_HERO_BUYS


def role_rows(block: dict, wanted: set[str]) -> dict[str, list[int]]:
    rows: dict[str, list[int]] = {}
    for group in ("items", "boots", "early"):
        for r in block.get(group) or []:
            key, dw, n = r.get("key"), r.get("dw5"), r.get("n") or 0
            if key in wanted and dw is not None and n >= MIN_ROLE_BUYS and key not in rows:
                rows[key] = [int(round(dw * 10)), int(n)]
    return rows


def all_buys(hero: dict | None, wanted: set[str]) -> dict | None:
    """All-role games and buys per item, or None without them."""
    block = ((hero or {}).get("positions") or {}).get("all") or {}
    games = int(block.get("games") or 0)
    return {"g": games, "i": {k: v[1] for k, v in role_rows(block, wanted).items()}} if games else None


def draft_roles(draft: dict, hero_file) -> dict:
    """hero_file: callable hero id (str) -> that hero's 7.42a file (or None), e.g. HB.hero."""
    roles: dict[str, dict] = {}
    every: dict[str, dict] = {}
    for hid, hero_rows in (draft.get("hero") or {}).items():
        hero = hero_file(hid)
        wanted = set(hero_rows)
        if total := all_buys(hero, wanted):
            every[hid] = total
        out = {}
        for pos in POSITIONS:
            block = ((hero or {}).get("positions") or {}).get(pos)
            if not block:
                continue
            rows = role_rows(block, wanted)
            if rows:
                out[pos] = {"g": int(block.get("games") or 0), "i": rows}
        if out:
            roles[hid] = out
    return {"roles": roles, "all": every}
