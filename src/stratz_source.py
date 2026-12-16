"""STRATZ as a second, free match source, converted to OpenDota's shape.

The whole pipeline (build_snapshots, extract_item_actions, score_wpa) reads
OpenDota parsed-match JSON. This fetches a match from STRATZ's GraphQL API
and rewrites it into that same shape, so a STRATZ match can sit in
data/matches next to OpenDota ones and nothing downstream changes.

Free default token: 15,000 calls/day, 1,500/hour, 150/min, 8/sec (from the
response headers). One call per match (the batch `matches` field is admin
only). The client reads the remaining-quota headers and waits instead of
hitting a limit. Calls are counted in data/stratz_usage.json.

How fields map (checked against the same match from both sources):
- net worth per minute     -> networth_t                   exact
- XP per minute (deltas)   -> xp_t (pre-horn XP + running total)   exact
- tower kills (npcId)      -> objectives building_kill      same times
- XP lead                  -> radiant_xp_adv (shifted 1 min)          exact
- gold lead                -> radiant_gold_adv = Radiant minus Dire gold_t, as
                              OpenDota defines it (so it inherits the gold gap)
- per-minute inventory     -> inventory_snapshot (index i = game time 60*(i-1) - 1)
- completed-item purchases -> purchase_log (no components; we only score
                              completed items anyway)
- wards                    -> obs_log / sen_log, removal = expiry time
                              (STRATZ has no per-ward removal, so dewards are
                              approximated)
- gold per minute          -> gold_t  NOT the same quantity as OpenDota's
                              gold_t, see compare_sources.py
- season rank              -> rank_tier per player

    python src/stratz_source.py --ids 9043656123 9043697089
    python src/stratz_source.py --ids-file ids.txt --out-dir data/stratz/matches
"""

from __future__ import annotations

import argparse
import gzip
import itertools
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
URL = "https://api.stratz.com/graphql"
CONSTANTS = DATA_DIR / "constants"
DEFAULT_RAW_DIR = DATA_DIR / "stratz" / "raw"
DEFAULT_OUT_DIR = DATA_DIR / "stratz" / "matches"
USAGE_PATH = DATA_DIR / "stratz_usage.json"
load_dotenv(ROOT / ".env")

OBSERVER_LIFETIME = 360
SENTRY_LIFETIME = 420
# Keep a margin under each window so other tools using the token still work.
RESERVE = {"second": 2, "minute": 10, "hour": 25, "day": 300}

INVENTORY_SLOTS = ("item0", "item1", "item2", "item3", "item4", "item5")
BACKPACK_SLOTS = ("backPack0", "backPack1", "backPack2")

MATCH_QUERY = """query($id: Long!) { match(id: $id) {
  id didRadiantWin durationSeconds startDateTime lobbyType gameMode numHumanPlayers
  parsedDateTime gameVersionId rank bracket actualRank averageRank
  radiantNetworthLeads radiantExperienceLeads
  towerDeaths { time npcId isRadiant }
  players {
    playerSlot heroId isRadiant steamAccount { seasonRank }
    variant lane position role roleBasic isRandom leaverStatus
    networth kills deaths assists numLastHits numDenies neutral0Id
    stats {
      level networthPerMinute experiencePerMinute goldPerMinute
      itemPurchases { time itemId }
      wards { time type positionX positionY }
      inventoryReport {
        item0 { itemId } item1 { itemId } item2 { itemId }
        item3 { itemId } item4 { itemId } item5 { itemId }
        backPack0 { itemId } backPack1 { itemId } backPack2 { itemId }
        neutral0 { itemId }
      }
    }
    playbackData { abilityLearnEvents { time abilityId } experienceEvents { time amount } }
  }
} }"""

# Finding games without OpenDota's publicMatches (its free day is the bottleneck): a player's
# recent parsed games. LOBBY / MODE are filled with the same numeric ids OpenDota uses.
RECENT_QUERY = """query($id: Long!, $since: Long!, $take: Int!) {
  player(steamAccountId: $id) { matches(request: {take: $take, startDateTime: $since, isParsed: true,
                                                  lobbyTypeIds: [LOBBY], gameModeIds: [MODE]}) {
    id startDateTime durationSeconds actualRank players { steamAccountId }
  } }
}"""


# Hero focus (a new hero's first days): one player's games of this lobby/mode that had HERO on
# either side. heroIds = the player played it, withFriendHeroIds / withEnemyHeroIds = a teammate /
# an opponent did; three lists in one request, so one call. LOBBY / MODE / HERO are filled in.
FOCUS_FILTER = ("take: $take, startDateTime: $since, isParsed: true, "
                "lobbyTypeIds: [LOBBY], gameModeIds: [MODE]")
FOCUS_FIELDS = "id startDateTime durationSeconds actualRank players { steamAccountId heroId }"
FOCUS_QUERY = ("query($id: Long!, $since: Long!, $take: Int!) { player(steamAccountId: $id) { "
               + " ".join(f"{alias}: matches(request: {{{FOCUS_FILTER}, {key}: [HERO]}}) {{ {FOCUS_FIELDS} }}"
                          for alias, key in (("own", "heroIds"), ("ally", "withFriendHeroIds"),
                                             ("enemy", "withEnemyHeroIds")))
               + " } }")


class StratzClient:
    """Rate-limited STRATZ GraphQL client driven by the quota headers."""

    def __init__(self, token: str | None = None, usage_path: Path = USAGE_PATH,
                 day_reserve: int | None = None):
        token = token or os.getenv("STRATZ_TOKEN")
        if not token:
            raise SystemExit("STRATZ_TOKEN missing from .env (free: stratz.com -> API)")
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}",
                                     "User-Agent": "STRATZ_API",
                                     "Content-Type": "application/json"})
        self.usage_path = usage_path
        self.remaining: dict[str, int] = {}
        self.hour_read: tuple | None = None  # clock hour (UTC) of the last hourly-quota reading
        self.calls = 0
        # Calls left unspent each day, so other users of the token (the site's /me/ relay) still work.
        self.day_reserve = RESERVE["day"] if day_reserve is None else int(day_reserve)

    def _wait_for_quota(self) -> None:
        reserve = getattr(self, "day_reserve", RESERVE["day"])
        if self.remaining.get("day", 10**9) <= reserve:
            raise RuntimeError(f"STRATZ daily quota used up (kept {reserve} in reserve); "
                               "try again tomorrow")
        if self.remaining.get("hour", 10**9) <= RESERVE["hour"]:
            now = datetime.now(timezone.utc)
            if self.hour_read != (now.date(), now.hour):
                # The low reading is from an earlier clock hour (the quota resets on the hour):
                # make one call to re-read it instead of waiting another full hour.
                self.remaining.pop("hour", None)
                return
            wait = 3600 - now.minute * 60 - now.second + 5
            print(f"STRATZ hourly quota low at {now:%H:%M} UTC, waiting {wait // 60} min", flush=True)
            time.sleep(wait)
            self.remaining.pop("hour", None)
        if self.remaining.get("minute", 10**9) <= RESERVE["minute"]:
            time.sleep(61 - datetime.now(timezone.utc).second)
            self.remaining.pop("minute", None)
        time.sleep(0.35)  # ~3 calls/sec, well under the 8/sec cap

    def _record(self, response: requests.Response) -> None:
        for window in ("second", "minute", "hour", "day"):
            value = response.headers.get(f"x-ratelimit-remaining-{window}")
            if value is not None:
                self.remaining[window] = int(value)
                if window == "hour":
                    now = datetime.now(timezone.utc)
                    self.hour_read = (now.date(), now.hour)
        self.calls += 1
        try:
            usage = json.loads(self.usage_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            usage = {}
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        usage[day] = usage.get(day, 0) + 1
        usage["remaining"] = self.remaining
        self.usage_path.parent.mkdir(parents=True, exist_ok=True)
        self.usage_path.write_text(json.dumps(usage, indent=1), encoding="utf-8")

    def query(self, query: str, variables: dict | None = None) -> dict[str, Any]:
        for attempt in range(4):
            self._wait_for_quota()
            response = self.session.post(URL, json={"query": query, "variables": variables or {}},
                                         timeout=90)
            self._record(response)
            if response.status_code == 429:
                time.sleep(30 * (attempt + 1))
                continue
            if response.status_code >= 500:
                time.sleep(5 * (attempt + 1))
                continue
            response.raise_for_status()
            body = response.json()
            if body.get("errors") and not body.get("data"):
                raise RuntimeError(f"STRATZ error: {body['errors'][0].get('message')}")
            return body.get("data") or {}
        raise RuntimeError(f"STRATZ kept failing ({response.status_code})")

    def match(self, match_id: int) -> dict[str, Any] | None:
        return self.query(MATCH_QUERY, {"id": int(match_id)}).get("match")

    def recent_matches(self, account_id: int, since: int, *, lobby: int, mode: int,
                       take: int = 100) -> tuple[list[dict[str, Any]], set[int]]:
        """A player's parsed games of this lobby/mode since `since`, as OpenDota-style
        publicMatches rows, plus the other players met (more discovery seeds). One call."""
        query = RECENT_QUERY.replace("LOBBY", str(int(lobby))).replace("MODE", str(int(mode)))
        data = self.query(query, {"id": int(account_id), "since": int(since), "take": int(take)})
        rows, seeds = [], set()
        for m in ((data.get("player") or {}).get("matches") or []):
            if not isinstance(m.get("id"), int):
                continue
            rows.append({"match_id": m["id"], "start_time": m.get("startDateTime"),
                         "duration": m.get("durationSeconds"), "avg_rank_tier": m.get("actualRank"),
                         "lobby_type": lobby, "game_mode": mode})
            seeds.update(p["steamAccountId"] for p in (m.get("players") or [])
                         if isinstance(p.get("steamAccountId"), int) and p["steamAccountId"] > 0)
        return rows, seeds

    def hero_matches(self, account_id: int, since: int, hero: int, *, lobby: int, mode: int,
                     take: int = 50) -> tuple[list[dict[str, Any]], set[int], set[int]]:
        """A player's parsed games since `since` with `hero` on either side, as publicMatches-style
        rows (with a `heroes` list), plus every player met in them and the players who played the
        hero themselves (the best next seeds: they keep picking it). One call."""
        query = (FOCUS_QUERY.replace("LOBBY", str(int(lobby))).replace("MODE", str(int(mode)))
                 .replace("HERO", str(int(hero))))
        data = self.query(query, {"id": int(account_id), "since": int(since), "take": int(take)})
        player = data.get("player") or {}
        rows, met, pickers, seen = [], set(), set(), set()
        for m in (player.get("own") or []) + (player.get("ally") or []) + (player.get("enemy") or []):
            if not isinstance(m.get("id"), int) or m["id"] in seen:
                continue
            seen.add(m["id"])
            players = m.get("players") or []
            rows.append({"match_id": m["id"], "start_time": m.get("startDateTime"),
                         "duration": m.get("durationSeconds"), "avg_rank_tier": m.get("actualRank"),
                         "lobby_type": lobby, "game_mode": mode,
                         "heroes": [p.get("heroId") for p in players]})
            for p in players:
                account = p.get("steamAccountId")
                if isinstance(account, int) and account > 0:
                    met.add(account)
                    if p.get("heroId") == hero:
                        pickers.add(account)
        return rows, met, pickers


# --- conversion ---------------------------------------------------------------

def _load(name: str) -> Any:
    return json.loads((CONSTANTS / name).read_text(encoding="utf-8"))


_CACHE: dict[str, Any] = {}


def constants() -> dict[str, Any]:
    if not _CACHE:
        items = _load("items.json")
        _CACHE["item_key"] = {int(v["id"]): k for k, v in items.items() if isinstance(v, dict) and "id" in v}
        patches = sorted(_load("patch.json"), key=lambda p: p["date"])
        _CACHE["patches"] = [(datetime.fromisoformat(p["date"].replace("Z", "+00:00")).timestamp(),
                              int(p["id"])) for p in patches]
        game_modes = _load("game_mode.json")
        lobbies = _load("lobby_type.json")
        _CACHE["ranked_ap"] = next(int(v["id"]) for v in game_modes.values()
                                   if isinstance(v, dict) and v.get("name") == "game_mode_all_draft")
        _CACHE["ranked_lobby"] = next(int(v["id"]) for v in lobbies.values()
                                      if isinstance(v, dict) and v.get("name") == "lobby_type_ranked")
        npcs_path = CONSTANTS / "stratz_npcs.json"
        _CACHE["npcs"] = ({int(k): v for k, v in json.loads(npcs_path.read_text()).items()}
                          if npcs_path.exists() else {})
    return _CACHE


def ensure_npcs(client: StratzClient) -> None:
    """Building names for towerDeaths.npcId (one call, cached on disk)."""
    path = CONSTANTS / "stratz_npcs.json"
    if path.exists():
        return
    data = client.query("{ constants { npcs { id name } } }")
    path.write_text(json.dumps({n["id"]: n["name"] for n in data["constants"]["npcs"]}), encoding="utf-8")
    _CACHE.clear()


def patch_for(start_time: int) -> int | None:
    current = None
    for released, patch_id in constants()["patches"]:
        if start_time >= released:
            current = patch_id
    return current


def _item_ids(slots: dict[str, Any] | None, names: tuple[str, ...]) -> list[int]:
    slots = slots or {}
    return [int(slots[n]["itemId"]) for n in names if slots.get(n) and slots[n].get("itemId")]


POSITIONS = {f"POSITION_{n}": n for n in range(1, 6)}
# OpenDota lane_role: 1 safe, 2 mid, 3 off, 4 jungle (roaming has its own flag).
LANES = {"SAFE_LANE": 1, "MID_LANE": 2, "OFF_LANE": 3, "JUNGLE": 4}


def neutral_history(inventory: list[dict[str, Any]], item_key: dict[int, str]) -> list[dict[str, Any]]:
    """Neutral item changes from the per-minute inventory, in OpenDota's
    neutral_item_history shape (STRATZ has no enchantments, so none here)."""
    history, held = [], 0
    for snap in inventory:
        current = snap.get("neutral_item_id") or 0
        if current and current != held:
            history.append({"time": max(0, snap["game_time"]),
                            "item_neutral": item_key.get(current, f"item_{current}")})
        held = current or held
    return history


def _level_at(level_times: list[int], game_time: int) -> int:
    return max(1, sum(1 for t in level_times if t <= game_time))


def convert_player(player: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (OpenDota players[] entry, GC metadata player entry)."""
    c = constants()
    slot = int(player["playerSlot"])
    stats = player.get("stats") or {}
    playback = player.get("playbackData") or {}
    networth = list(stats.get("networthPerMinute") or [])
    minutes = len(networth)

    pre_horn_xp = sum(e["amount"] for e in playback.get("experienceEvents") or [] if e["time"] <= 0)
    xp_deltas = list(stats.get("experiencePerMinute") or [])
    xp_t = [pre_horn_xp] + [pre_horn_xp + x for x in itertools.accumulate(xp_deltas)]
    gold_t = [0] + list(itertools.accumulate(stats.get("goldPerMinute") or []))

    level_times = sorted(int(t) for t in stats.get("level") or [])
    inventory = []
    for index, report in enumerate(stats.get("inventoryReport") or []):
        game_time = 60 * (index - 1) - 1  # OpenDota's snapshots land a second before the minute
        inventory.append({
            "game_time": game_time,
            "item_id": _item_ids(report, INVENTORY_SLOTS),
            "backpack_item_id": _item_ids(report, BACKPACK_SLOTS),
            "neutral_item_id": (_item_ids(report, ("neutral0",)) or [0])[0],
            "level": _level_at(level_times, game_time),
        })

    wards: dict[str, list] = {"obs_log": [], "sen_log": [], "obs_left_log": [], "sen_left_log": []}
    for n, ward in enumerate(sorted(stats.get("wards") or [], key=lambda w: w["time"])):
        kind = "obs" if int(ward["type"]) == 0 else "sen"
        x, y = ward.get("positionX"), ward.get("positionY")
        event = {"time": int(ward["time"]), "x": x, "y": y, "key": f"[{x},{y}]",
                 "ehandle": slot * 10_000 + n, "player_slot": slot}
        wards[f"{kind}_log"].append(event)
        lifetime = OBSERVER_LIFETIME if kind == "obs" else SENTRY_LIFETIME
        wards[f"{kind}_left_log"].append({**event, "time": event["time"] + lifetime})

    purchases = [{"time": int(p["time"]), "key": c["item_key"].get(int(p["itemId"]), f"item_{p['itemId']}")}
                 for p in stats.get("itemPurchases") or [] if p.get("itemId")]
    learned = sorted(playback.get("abilityLearnEvents") or [], key=lambda e: e["time"])

    lane = player.get("lane")
    od_player = {
        "player_slot": slot,
        "hero_id": int(player["heroId"]),
        "rank_tier": (player.get("steamAccount") or {}).get("seasonRank"),
        # Build-page fields (frontend contract): position, lane, facet, end-of-game stats.
        "position": POSITIONS.get(player.get("position")),
        "lane_role": LANES.get(lane),
        "is_roaming": lane == "ROAMING",
        "role": player.get("role"),
        "hero_variant": player.get("variant"),
        "is_random": player.get("isRandom"),
        "leaver_status": player.get("leaverStatus"),
        "net_worth": player.get("networth"),
        "kills": player.get("kills"),
        "deaths": player.get("deaths"),
        "assists": player.get("assists"),
        "last_hits": player.get("numLastHits"),
        "denies": player.get("numDenies"),
        "item_neutral": player.get("neutral0Id"),
        "neutral_item_history": neutral_history(inventory, c["item_key"]),
        "ability_upgrades_arr": [int(e["abilityId"]) for e in learned],
        "times": [60 * i for i in range(minutes)],
        "networth_t": networth,
        "xp_t": xp_t[:minutes],
        "gold_t": gold_t[:minutes],
        "purchase_log": purchases,
        **wards,
    }
    metadata_player = {
        "player_slot": slot,
        "inventory_snapshot": inventory,
        "ability_upgrades": [int(e["abilityId"]) for e in learned],
        "level_up_times": level_times[1:],
    }
    return od_player, metadata_player


def gold_lead(players: list[dict[str, Any]]) -> list[int]:
    """OpenDota's radiant_gold_adv is the Radiant minus Dire sum of gold_t."""
    minutes = min((len(p["gold_t"]) for p in players), default=0)
    sign = [1 if p["player_slot"] < 128 else -1 for p in players]
    return [sum(s * p["gold_t"][i] for s, p in zip(sign, players)) for i in range(minutes)]


def convert_match(raw: dict[str, Any]) -> dict[str, Any]:
    """STRATZ match -> OpenDota parsed-match dict (the fields our pipeline reads)."""
    c = constants()
    players, teams = [], {True: [], False: []}
    for player in raw.get("players") or []:
        od_player, metadata_player = convert_player(player)
        players.append(od_player)
        teams[bool(player.get("isRadiant"))].append(metadata_player)

    objectives = []
    for death in raw.get("towerDeaths") or []:
        name = c["npcs"].get(int(death["npcId"]))
        if name:
            objectives.append({"time": int(death["time"]), "type": "building_kill", "key": name})

    parsed = bool(raw.get("parsedDateTime")) and all(p["networth_t"] for p in players)
    start_time = int(raw.get("startDateTime") or 0)
    return {
        "match_id": int(raw["id"]),
        "start_time": start_time,
        "duration": int(raw.get("durationSeconds") or 0),
        "radiant_win": raw.get("didRadiantWin"),
        "lobby_type": c["ranked_lobby"] if raw.get("lobbyType") == "RANKED" else raw.get("lobbyType"),
        "game_mode": c["ranked_ap"] if raw.get("gameMode") == "ALL_PICK_RANKED" else raw.get("gameMode"),
        "human_players": raw.get("numHumanPlayers"),
        "patch": patch_for(start_time),
        "radiant_gold_adv": gold_lead(players),
        "radiant_xp_adv": list(raw.get("radiantExperienceLeads") or [])[1:],
        "objectives": objectives,
        "players": players,
        "metadata": {"data": {"metadata": {"teams": [
            {"players": teams[True]}, {"players": teams[False]}]}}},
        "od_data": {"has_parsed": parsed, "has_gcdata": parsed, "source": "stratz"},
        "source": "stratz",
        "stratz": {"rank": raw.get("rank"), "bracket": raw.get("bracket"),
                   "game_version_id": raw.get("gameVersionId")},
    }


def read_raw(raw_dir: Path, match_id: int) -> dict | None:
    """The cached STRATZ response: <id>.json.gz (current) or <id>.json (older pulls). None if absent."""
    gz = raw_dir / f"{match_id}.json.gz"
    if gz.exists():
        return json.loads(gzip.decompress(gz.read_bytes()).decode("utf-8"))
    plain = raw_dir / f"{match_id}.json"
    if plain.exists():
        return json.loads(plain.read_text(encoding="utf-8"))
    return None


def write_raw(raw_dir: Path, match_id: int, raw: dict) -> Path:
    """Raw responses are only kept to re-convert without a re-pull, so store them gzipped (~90% smaller)."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{match_id}.json.gz"
    tmp = path.with_suffix(".gz.tmp")
    tmp.write_bytes(gzip.compress(json.dumps(raw).encode("utf-8"), compresslevel=6))
    tmp.replace(path)
    return path


def fetch_and_convert(client: StratzClient, match_id: int, raw_dir: Path, out_dir: Path) -> dict | None:
    raw = read_raw(raw_dir, match_id)
    if raw is None:
        raw = client.match(match_id)
        if raw is None:
            return None
        write_raw(raw_dir, match_id, raw)
    match = convert_match(raw)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{match_id}.json").write_text(json.dumps(match), encoding="utf-8")
    return match


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch matches from STRATZ in OpenDota's shape")
    ap.add_argument("--ids", type=int, nargs="*", default=[])
    ap.add_argument("--ids-file", help="one match id per line")
    ap.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    args = ap.parse_args()
    ids = list(args.ids)
    if args.ids_file:
        ids += [int(line) for line in Path(args.ids_file).read_text().split() if line.strip()]
    client = StratzClient()
    ensure_npcs(client)
    parsed = 0
    for n, match_id in enumerate(ids, 1):
        match = fetch_and_convert(client, match_id, Path(args.raw_dir), Path(args.out_dir))
        ok = bool(match and match["od_data"]["has_parsed"])
        parsed += ok
        print(f"[{n}/{len(ids)}] {match_id}: {'parsed' if ok else 'not parsed on STRATZ'}", flush=True)
    print(f"{parsed}/{len(ids)} parsed, {client.calls} STRATZ calls, remaining {client.remaining}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
