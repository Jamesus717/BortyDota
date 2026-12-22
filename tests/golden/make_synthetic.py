"""Build a tiny SYNTHETIC fixture (constants + a few fake matches) for the
Python-vs-Rust snapshot parity test. Every value is random from a fixed seed:
no real match data is involved. Usage: make_synthetic.py OUT_DIR"""
import json
import random
import sys
from pathlib import Path

ITEMS = [1, 29, 36, 42, 50, 63, 98, 116, 135, 147, 176, 208, 237, 261]
HEROES = list(range(1, 30))


def match(seed: int, n_minutes: int) -> dict:
    rnd = random.Random(seed)
    duration = n_minutes * 60 + rnd.randrange(60)
    times = list(range(0, n_minutes * 60 + 1, 60))
    heroes = rnd.sample(HEROES, 10)
    players, meta_players = [], []
    for i in range(10):
        slot = i if i < 5 else 128 + i - 5
        gold = xp = nw = 0
        gold_t, xp_t, nw_t = [], [], []
        for _ in times:
            gold += rnd.randrange(150, 450)
            xp += rnd.randrange(100, 500)
            nw += rnd.randrange(200, 600)
            gold_t.append(gold)
            xp_t.append(xp)
            nw_t.append(nw)
        buys = sorted(
            ({"time": rnd.randrange(-90, duration), "key": rnd.choice(["flask", "blink", "boots", "ward_observer"])}
             for _ in range(rnd.randrange(4, 12))),
            key=lambda b: b["time"])
        wards = [{"time": rnd.randrange(0, duration), "x": rnd.randrange(64, 190), "y": rnd.randrange(64, 190),
                  "ehandle": rnd.randrange(1000), "player_slot": slot} for _ in range(rnd.randrange(0, 4))]
        players.append({
            "player_slot": slot, "hero_id": heroes[i], "rank_tier": rnd.choice([62, 70, 80]),
            "position": i % 5 + 1, "lane_role": rnd.randrange(1, 4), "is_roaming": False, "role": "CORE",
            "net_worth": nw, "kills": rnd.randrange(12), "deaths": rnd.randrange(12), "assists": rnd.randrange(20),
            "last_hits": rnd.randrange(300), "denies": rnd.randrange(30), "item_neutral": 0,
            "neutral_item_history": [], "ability_upgrades_arr": [], "times": times, "networth_t": nw_t,
            "xp_t": xp_t, "gold_t": gold_t, "purchase_log": buys,
            "obs_log": wards, "sen_log": [], "obs_left_log": [], "sen_left_log": [],
        })
        snaps = [{"game_time": t, "item_id": rnd.sample(ITEMS, rnd.randrange(1, 6)),
                  "backpack_item_id": rnd.sample(ITEMS, rnd.randrange(0, 2)),
                  "neutral_item_id": 0, "level": min(30, 1 + t // 90)} for t in range(-60, duration, 60)]
        meta_players.append({"player_slot": slot, "inventory_snapshot": snaps, "ability_upgrades": [],
                             "level_up_times": []})
    towers = ["npc_dota_%s_tower%d_%s" % (side, tier, lane) for side in ("goodguys", "badguys")
              for tier in (1, 2) for lane in ("top", "mid", "bot")]
    return {
        "match_id": 9000000000 + seed, "start_time": 1790000000 + seed * 3600, "duration": duration,
        "radiant_win": rnd.random() < 0.5, "lobby_type": 7, "game_mode": 22, "human_players": 10, "patch": 61,
        "radiant_gold_adv": [rnd.randrange(-3000, 3000) for _ in times],
        "radiant_xp_adv": [rnd.randrange(-3000, 3000) for _ in times],
        "objectives": [{"time": rnd.randrange(300, duration), "type": "building_kill", "key": k}
                       for k in rnd.sample(towers, rnd.randrange(0, 6))],
        "players": players, "metadata": {"data": {"metadata": {"teams": [
            {"players": meta_players[:5]}, {"players": meta_players[5:]}]}}},
        "od_data": {"has_parsed": True, "has_gcdata": True, "source": "stratz"}, "source": "stratz",
        "stratz": {"rank": 74, "bracket": 7, "game_version_id": 190},
    }


def main(out: Path) -> None:
    (out / "constants").mkdir(parents=True, exist_ok=True)
    (out / "matches").mkdir(exist_ok=True)
    (out / "constants" / "patch.json").write_text(json.dumps([{"name": "7.42a", "date": "2026-11-25T00:00:00Z", "id": 61}]))
    (out / "constants" / "game_mode.json").write_text(json.dumps({"22": {"id": 22, "name": "game_mode_all_draft"}}))
    (out / "constants" / "lobby_type.json").write_text(json.dumps({"7": {"id": 7, "name": "lobby_type_ranked"}}))
    for seed, minutes in enumerate((8, 21, 34, 5), start=1):
        m = match(seed, minutes)
        (out / "matches" / f"{m['match_id']}.json").write_text(json.dumps(m))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
