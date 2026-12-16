"""Same matches from OpenDota and STRATZ: do they give the same answers?

1. Picks N ranked matches we already have from OpenDota (seeded random).
2. Fetches them from STRATZ (1 call each, cached in data/stratz/raw).
3. For every match STRATZ has parsed, compares:
   - snapshot features minute by minute, by group (XP, net worth, gold, ...)
   - extracted core-item purchases (same item, same time, same holding window)
   - the win % model's W and dW per purchase, scored from each source
4. Optional discovery check: pages OpenDota's free publicMatches list (no key,
   no spend) for new high-rank games and asks STRATZ how many are parsed.

Writes data/stratz/compare_report.json and prints a summary.

    python src/compare_sources.py --matches 200 --discover 100
"""

from __future__ import annotations

import os
import argparse
import json
import random
import time
from collections import defaultdict
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests

from build_snapshots import build_match_rows
from extract_all_purchases import extract_match_purchases
from extract_item_actions import load_item_constants, load_target_constants
from collect_matches import candidate_rows, mature_cursor
from match_filters import min_avg_rank_tier
from score_wpa import score_match_actions
from stratz_source import DEFAULT_RAW_DIR, StratzClient, ensure_npcs, fetch_and_convert

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
MATCHES = DATA_DIR / "matches"
OUT_DIR = DATA_DIR / "stratz" / "matches"
MODEL = DATA_DIR / "model" / "wpa_win_probability.joblib"
REPORT = DATA_DIR / "stratz" / "compare_report.json"

GROUPS = {
    "xp": ("xp_",), "networth": ("networth_",), "gold": ("gold_", "radiant_gold_adv"),
    "level": ("level_",), "inventory": ("item_", "backpack_", "neutral_"),
    "buildings": ("radiant_towers", "dire_towers", "radiant_barracks", "dire_barracks",
                  "radiant_ancient", "dire_ancient"),
    "wards": ("obs_", "sen_", "vision_"), "xp_lead": ("radiant_xp_adv",),
}


def group_of(column: str) -> str | None:
    for name, prefixes in GROUPS.items():
        if column.startswith(prefixes):
            return name
    return None


def compare_features(a_rows, b_rows) -> dict[str, list[float]]:
    """Relative difference per feature group, over shared minutes."""
    out: dict[str, list[float]] = defaultdict(list)
    b_by_time = {r["snapshot_time"]: r for r in b_rows}
    for ra in a_rows:
        rb = b_by_time.get(ra["snapshot_time"])
        if rb is None or ra["snapshot_time"] % 60:
            continue
        for column, value in ra.items():
            group = group_of(column)
            other = rb.get(column)
            if group is None or not isinstance(value, (int, float)) or not isinstance(other, (int, float)):
                continue
            if group == "inventory":
                out[group].append(float(value != other))
            else:
                scale = max(abs(value), abs(other), 1.0)
                out[group].append(abs(value - other) / scale)
    return out


def actions_frame(match, items_by_key, items_by_id, patch, lobby, mode) -> pd.DataFrame:
    records, _ = extract_match_purchases(
        match, source_path=Path("."), current_patch=patch, ranked_lobby=lobby,
        ranked_game_mode=mode, items_by_key=items_by_key, items_by_id=items_by_id, split_plan=None)
    frame = pd.DataFrame(records)
    return frame[frame["candidate_status"] == "accepted"] if len(frame) else frame


def discover(client: StratzClient, count: int, known: set[int], age_hours: float = 5) -> dict:
    """New high-rank ranked games from OpenDota's free list, checked on STRATZ."""
    candidates: list[dict] = []
    cursor = None
    od_calls = 0
    min_rank = min_avg_rank_tier()
    while len(candidates) < count and od_calls < 20:
        params = {"min_rank": min_rank}
        if cursor:
            params["less_than_match_id"] = cursor
        rows = requests.get("https://api.opendota.com/api/publicMatches", params=params, timeout=60).json()
        od_calls += 1
        time.sleep(1.1)  # free tier: 60/min
        if not rows:
            break
        if cursor is None:
            # The newest page is minutes old; jump to games that started 4+ hours ago.
            cursor = mature_cursor(rows, age_hours * 3600)
            if cursor:
                continue
        cursor = min(r["match_id"] for r in rows)
        keep = candidate_rows(rows, lobby=7, mode=22, min_rank=min_rank, min_age_seconds=3600,
                              skip=known, min_start_age_seconds=4 * 3600)
        starts = {r["match_id"]: r for r in rows}
        candidates.extend(starts[k["match_id"]] for k in keep)
    candidates = candidates[:count]
    parsed, by_age = 0, defaultdict(lambda: [0, 0])
    for r in candidates:
        match = fetch_and_convert(client, r["match_id"], DEFAULT_RAW_DIR, OUT_DIR)
        ok = bool(match and match["od_data"]["has_parsed"])
        parsed += ok
        age_h = int((time.time() - r["start_time"] - r["duration"]) // 3600)
        bucket = "4-8h" if age_h < 8 else "8-24h" if age_h < 24 else "24-48h" if age_h < 48 else "48h+"
        by_age[bucket][0] += ok
        by_age[bucket][1] += 1
    return {"opendota_calls": od_calls, "candidates": len(candidates), "stratz_parsed": parsed,
            "parsed_by_age": {k: f"{v[0]}/{v[1]}" for k, v in by_age.items()},
            "candidates_per_opendota_call": round(len(candidates) / max(od_calls, 1), 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Compare OpenDota and STRATZ on the same matches")
    ap.add_argument("--matches", type=int, default=200)
    ap.add_argument("--discover", type=int, default=0, help="also check N new games for STRATZ parse rate")
    ap.add_argument("--discover-age-hours", type=float, default=5,
                    help="how old the discovered games should be (STRATZ parses more of older games)")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    patch, lobby, mode = load_target_constants(DATA_DIR / "constants")
    items_by_key, items_by_id = load_item_constants(DATA_DIR / "constants" / "items.json")
    manifest = [json.loads(line) for line in open(DATA_DIR / "match_manifest.jsonl", encoding="utf-8")]
    ranked = sorted({m["match_id"] for m in manifest
                     if m.get("game_mode") == 22 and m.get("lobby_type") == 7
                     and (MATCHES / f"{m['match_id']}.json").exists()})
    random.Random(args.seed).shuffle(ranked)

    client = StratzClient()
    ensure_npcs(client)
    artifact = joblib.load(MODEL)

    features: dict[str, list[float]] = defaultdict(list)
    action_stats = defaultdict(int)
    w_pairs, dw_pairs, dw5_pairs = [], [], []
    counts = defaultdict(int)
    for n, match_id in enumerate(ranked[:args.matches], 1):
        od = json.loads((MATCHES / f"{match_id}.json").read_text(encoding="utf-8"))
        st = fetch_and_convert(client, match_id, DEFAULT_RAW_DIR, OUT_DIR)
        if not st or not st["od_data"]["has_parsed"]:
            counts["not_parsed_on_stratz"] += 1
            continue
        try:
            a_rows = build_match_rows(od, current_patch=patch, ranked_lobby=lobby, ranked_game_mode=mode)
        except ValueError:
            counts["opendota_match_rejected"] += 1
            continue
        try:
            b_rows = build_match_rows(st, current_patch=patch, ranked_lobby=lobby, ranked_game_mode=mode)
        except ValueError as exc:
            counts[f"stratz_rejected: {exc}"] += 1
            continue
        counts["compared"] += 1
        for group, values in compare_features(a_rows, b_rows).items():
            features[group].extend(values)

        a_act = actions_frame(od, items_by_key, items_by_id, patch, lobby, mode)
        b_act = actions_frame(st, items_by_key, items_by_id, patch, lobby, mode)
        action_stats["opendota_buys"] += len(a_act)
        action_stats["stratz_buys"] += len(b_act)
        if a_act.empty or b_act.empty:
            continue
        a_sc = pd.DataFrame(score_match_actions(od, a_act, current_patch=patch, ranked_lobby=lobby,
                                                ranked_game_mode=mode, artifact=artifact, model_artifact="od"))
        b_sc = pd.DataFrame(score_match_actions(st, b_act, current_patch=patch, ranked_lobby=lobby,
                                                ranked_game_mode=mode, artifact=artifact, model_artifact="stratz"))
        b_index = {(r.player_slot, r.item_key): r for r in b_sc.itertuples()}
        for r in a_sc.itertuples():
            other = b_index.get((r.player_slot, r.item_key))
            if other is None or abs(int(other.purchase_time) - int(r.purchase_time)) > 3:
                action_stats["opendota_buy_missing_in_stratz"] += 1
                continue
            action_stats["matched_buys"] += 1
            if abs(int(other.end_state_time) - int(r.end_state_time)) <= 61:
                action_stats["same_holding_window"] += 1
            w_pairs.append((r.p_team_start, other.p_team_start))
            dw_pairs.append((r.delta_w, other.delta_w))
            if r.delta_w_5m != "" and other.delta_w_5m != "":
                dw5_pairs.append((float(r.delta_w_5m), float(other.delta_w_5m)))
        if n % 20 == 0:
            print(f"[{n}/{args.matches}] compared {counts['compared']}, STRATZ calls {client.calls}", flush=True)

    def agreement(pairs):
        if not pairs:
            return None
        x = np.asarray(pairs, dtype=float)
        return {"n": len(x), "corr": round(float(np.corrcoef(x[:, 0], x[:, 1])[0, 1]), 4),
                "mean_abs_diff_pts": round(float(np.abs(x[:, 0] - x[:, 1]).mean() * 100), 2),
                "mean_opendota_pts": round(float(x[:, 0].mean() * 100), 2),
                "mean_stratz_pts": round(float(x[:, 1].mean() * 100), 2)}

    report = {
        "matches_tried": min(args.matches, len(ranked)),
        "counts": dict(counts),
        "feature_mismatch": {g: {"mean_rel_diff" if g != "inventory" else "share_different":
                                 round(float(np.mean(v)), 4), "n": len(v)} for g, v in sorted(features.items())},
        "buys": dict(action_stats),
        "W_at_purchase": agreement(w_pairs),
        "dW_to_end": agreement(dw_pairs),
        "dW_5m": agreement(dw5_pairs),
    }
    if args.discover:
        report["discovery"] = discover(client, args.discover, set(ranked),
                                       args.discover_age_hours)
    report["stratz_calls"] = client.calls
    report["stratz_remaining"] = client.remaining
    REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
