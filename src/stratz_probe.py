"""Free STRATZ check: what data it has and how much we can pull per day.

Needs a free STRATZ token in .env as STRATZ_TOKEN (stratz.com -> log in with
Steam -> API -> copy the token). Uses about 4 calls, no money.

It prints:
1. Rate-limit headers STRATZ sends back (the real quota for our token).
2. Whether a batch `matches(ids: [...])` field exists (many games per call).
3. Which per-player fields exist (per-minute net worth/XP, purchases, inventory).
4. One match we already have from OpenDota, fetched from STRATZ, side by side.

    python src/stratz_probe.py
    python src/stratz_probe.py --match-id 9043505956
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
URL = "https://api.stratz.com/graphql"
load_dotenv(ROOT / ".env")

WANTED = ["networthPerMinute", "experiencePerMinute", "goldPerMinute", "itemPurchases",
          "inventoryReport", "purchaseEvents", "inventoryEvents", "wards", "killEvents"]


def call(session: requests.Session, query: str, variables: dict | None = None) -> dict:
    r = session.post(URL, json={"query": query, "variables": variables or {}}, timeout=60)
    limits = {k: v for k, v in r.headers.items() if "rate" in k.lower() or "limit" in k.lower()}
    if limits:
        print("  rate-limit headers:", limits)
    if r.status_code != 200:
        print(f"  HTTP {r.status_code}: {r.text[:300]}")
        return {}
    body = r.json()
    for err in body.get("errors", [])[:3]:
        print("  error:", err.get("message"))
    return body.get("data") or {}


def type_fields(session: requests.Session, name: str) -> list[str]:
    data = call(session, "query($n:String!){__type(name:$n){fields{name}}}", {"n": name})
    return [f["name"] for f in ((data.get("__type") or {}).get("fields") or [])]


def main() -> int:
    ap = argparse.ArgumentParser(description="Probe the STRATZ API with a free token")
    ap.add_argument("--match-id", type=int, help="a match we already have in data/matches")
    args = ap.parse_args()
    token = os.getenv("STRATZ_TOKEN")
    if not token:
        raise SystemExit("Add STRATZ_TOKEN=... to .env first (free: stratz.com -> API)")

    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}",
                            "User-Agent": "STRATZ_API", "Content-Type": "application/json"})

    print("1. Root query fields")
    root = type_fields(session, "DotaQuery")
    print("  match/matches fields:", [f for f in root if f.lower().startswith("match")])

    print("2. Player and stats fields")
    player = type_fields(session, "MatchPlayerType")
    stats = type_fields(session, "MatchPlayerStatsType")
    playback = type_fields(session, "MatchPlayerPlaybackDataType")
    for want in WANTED:
        where = [n for n, fs in (("player", player), ("stats", stats), ("playback", playback)) if want in fs]
        print(f"  {want:22} {'in ' + ', '.join(where) if where else 'NOT FOUND'}")

    match_id = args.match_id or int(sorted((DATA_DIR / "matches").glob("*.json"))[-1].stem)
    print(f"3. Match {match_id} from STRATZ")
    data = call(session, """query($id:Long!){ match(id:$id){
        id durationSeconds didRadiantWin gameMode lobbyType rank bracket parsedDateTime
        players { heroId isRadiant
          stats { networthPerMinute experiencePerMinute itemPurchases { time itemId } } } } }""",
                {"id": match_id})
    match = data.get("match")
    if not match:
        print("  no match returned (not parsed on STRATZ, or a field name changed)")
        return 0
    p0 = match["players"][0]
    stats0 = p0.get("stats") or {}
    print(f"  duration {match['durationSeconds']}s, radiant win {match['didRadiantWin']}, "
          f"mode {match['gameMode']}, lobby {match['lobbyType']}, rank {match.get('rank')}")
    print(f"  player 0 hero {p0['heroId']}: {len(stats0.get('networthPerMinute') or [])} net worth points, "
          f"{len(stats0.get('itemPurchases') or [])} purchases")
    local = DATA_DIR / "matches" / f"{match_id}.json"
    if local.exists():
        od = json.loads(local.read_text(encoding="utf-8"))
        odp = od["players"][0]
        print(f"  OpenDota same player: hero {odp.get('hero_id')}, "
              f"{len(odp.get('gold_t') or [])} gold points, {len(odp.get('purchase_log') or [])} purchases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
