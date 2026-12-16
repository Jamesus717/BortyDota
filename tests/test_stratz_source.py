"""STRATZ -> OpenDota conversion, with made-up constants and no calls."""

import pytest

import stratz_source as ss

RANKED, ALL_PICK = 7, 22


@pytest.fixture(autouse=True)
def constants(monkeypatch):
    cache = {"item_key": {1: "blink", 2: "bfury"}, "patches": [(100.0, 55), (200.0, 56)],
             "ranked_ap": ALL_PICK, "ranked_lobby": RANKED, "npcs": {90: "npc_dota_goodguys_tower1_mid"}}
    monkeypatch.setattr(ss, "_CACHE", cache)


def raw_player(slot, radiant, gold):
    return {"playerSlot": slot, "heroId": slot + 1, "isRadiant": radiant, "steamAccount": {"seasonRank": 62},
            "stats": {"level": [0, 100], "networthPerMinute": [600, 800, 1000], "experiencePerMinute": [100, 200, 300],
                      "goldPerMinute": gold, "itemPurchases": [{"time": 90, "itemId": 1}, {"time": 95, "itemId": 3},
                                                               {"time": 99, "itemId": None}],
                      "wards": [{"time": 200, "type": 1, "positionX": 80, "positionY": 90},
                                {"time": 100, "type": 0, "positionX": 70, "positionY": 75}],
                      "inventoryReport": [{"item0": {"itemId": 1}, "backPack0": {"itemId": 2}}, {}]},
            "playbackData": {"experienceEvents": [{"time": -5, "amount": 40}, {"time": 10, "amount": 999}],
                             "abilityLearnEvents": [{"time": 200, "abilityId": 8}, {"time": 100, "abilityId": 9}]}}


def raw_match():
    return {"id": 123, "didRadiantWin": True, "durationSeconds": 1800, "startDateTime": 250, "lobbyType": "RANKED",
            "gameMode": "ALL_PICK_RANKED", "numHumanPlayers": 10, "parsedDateTime": 300,
            "radiantExperienceLeads": [0, 10, 20], "towerDeaths": [{"time": 400, "npcId": 90}, {"time": 401, "npcId": 91}],
            "players": [raw_player(0, True, [50, 60]), raw_player(128, False, [10, 20])]}


def test_player_series():
    od, meta = ss.convert_player(raw_player(0, True, [50, 60]))
    assert od["times"] == [0, 60, 120]
    assert od["xp_t"] == [40, 140, 340]                     # pre-horn XP, then a running total
    assert od["gold_t"] == [0, 50, 110]
    assert od["purchase_log"] == [{"time": 90, "key": "blink"}, {"time": 95, "key": "item_3"}]
    assert meta["ability_upgrades"] == [9, 8]
    assert meta["level_up_times"] == [100]


def test_inventory_times_land_a_second_before_the_minute():
    _, meta = ss.convert_player(raw_player(0, True, [50, 60]))
    first, second = meta["inventory_snapshot"]
    assert (first["game_time"], second["game_time"]) == (-61, -1)
    assert first["item_id"] == [1] and first["backpack_item_id"] == [2] and first["neutral_item_id"] == 0
    assert first["level"] == 1


def test_wards_are_time_sorted_and_expire_by_type():
    od, _ = ss.convert_player(raw_player(0, True, [50, 60]))
    assert [w["time"] for w in od["obs_log"]] == [100]
    assert od["obs_left_log"][0]["time"] == 100 + ss.OBSERVER_LIFETIME
    assert od["sen_left_log"][0]["time"] == 200 + ss.SENTRY_LIFETIME


def test_match_shape():
    match = ss.convert_match(raw_match())
    assert (match["lobby_type"], match["game_mode"], match["patch"]) == (RANKED, ALL_PICK, 56)
    assert match["radiant_gold_adv"] == [0, 40, 80]
    assert match["radiant_xp_adv"] == [10, 20]              # shifted one minute
    assert [o["key"] for o in match["objectives"]] == ["npc_dota_goodguys_tower1_mid"]
    assert match["od_data"]["has_parsed"] is True
    teams = match["metadata"]["data"]["metadata"]["teams"]
    assert [p["player_slot"] for p in teams[0]["players"]] == [0]
    assert [p["player_slot"] for p in teams[1]["players"]] == [128]


def test_unparsed_match_is_marked():
    raw = raw_match() | {"parsedDateTime": None}
    assert ss.convert_match(raw)["od_data"]["has_parsed"] is False


def test_build_page_fields_position_lane_neutrals():
    raw = raw_player(0, True, [50, 60]) | {"position": "POSITION_3", "lane": "OFF_LANE", "variant": 2,
                                           "networth": 15000, "kills": 4, "neutral0Id": 2}
    raw["stats"]["inventoryReport"] = [{}, {"neutral0": {"itemId": 1}}, {"neutral0": {"itemId": 1}},
                                       {"neutral0": {"itemId": 2}}]
    od, _ = ss.convert_player(raw)
    assert (od["position"], od["lane_role"], od["is_roaming"], od["hero_variant"]) == (3, 3, False, 2)
    assert (od["net_worth"], od["kills"], od["item_neutral"]) == (15000, 4, 2)
    assert od["ability_upgrades_arr"] == [9, 8]               # learn order, by time
    assert od["neutral_item_history"] == [{"time": 0, "item_neutral": "blink"},
                                          {"time": 119, "item_neutral": "bfury"}]


def test_roaming_and_missing_position():
    od, _ = ss.convert_player(raw_player(0, True, [50, 60]) | {"lane": "ROAMING"})
    assert od["is_roaming"] is True and od["lane_role"] is None and od["position"] is None
