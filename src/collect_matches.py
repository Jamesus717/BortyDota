"""Fast, resumable collector for Phase 1: ranked All Pick, Ancient 2+.

Builds on fetch_matches.py (API client, rate limiter, constants, validation)
and changes how candidates are found and how unparsed matches are handled:

1. Rank first. /publicMatches is asked for min_rank, and every row is checked
   for ranked lobby, All Pick, rank floor and age BEFORE a detail call is spent.
2. No waiting on parses. An unparsed match gets one parse request and goes
   into a waiting list; the collector keeps fetching other matches and comes
   back to it a few minutes later.
3. Starts where matches are mature. A fresh scan jumps straight to games
   finished at least --min-age-minutes ago instead of paging through new ones.
4. Knows the free tier. Without a key OpenDota allows 3,000 calls a day; the
   collector reads the remaining daily allowance from each response and stops
   cleanly before it runs out. Progress is saved, so the same command carries
   on the next day.

5. Optional second source (--stratz). Each candidate is asked from STRATZ
   first (free token, 15,000 calls/day) and converted to OpenDota's shape
   (stratz_source.py). Only games STRATZ hasn't parsed cost OpenDota calls,
   so OpenDota's free allowance goes on finding games and on the leftovers.
   STRATZ parses about 65% of day-old games, so use --min-start-age-hours 24.
   --stratz-only skips games STRATZ hasn't parsed: OpenDota's 3,000 free calls
   a day then only find games, and STRATZ's 15,000 a day set the pace.

The target is the total number of accepted matches in data/matches:

    python src/collect_matches.py 5000                 # free tier
    python src/collect_matches.py 20000 --free-tier --stratz --min-start-age-hours 24   # both, free
    python src/collect_matches.py 5000 --per-minute 1200 --workers 16   # with key
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from fetch_matches import (
    API,
    DEFAULT_CONSTANTS_DIR,
    DEFAULT_MANIFEST,
    DEFAULT_MATCHES_DIR,
    DEFAULT_USAGE,
    OpenDotaClient,
    append_manifest,
    fetch_constants,
    read_json,
    resolve_constant_id,
    resolve_current_patch,
    usage_file_lock,
    validate_match,
    write_json,
)
from match_filters import average_rank_tier, effective_window, in_patch_window, min_avg_rank_tier, patch_window
from stratz_source import DEFAULT_RAW_DIR as STRATZ_RAW_DIR, StratzClient, ensure_npcs, fetch_and_convert

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_STATE = DATA_DIR / "collect_state.json"
FREE_DAILY_CALLS = 3000
DAILY_MARGIN = 25          # stop this many calls short of the free daily cap
PARSE_RECHECK_SECONDS = 8 * 60
MAX_PARSE_CHECKS = 4       # detail re-fetches after a parse request
EXPECTED_PARSE_YIELD = 0.8  # share of parse-requested matches that end up accepted
PAGE_ROWS = 100
SEEDED_KEPT = 30000        # STRATZ players already searched, kept in the state file
OD_BLOCK_BACKOFF_S = 1800  # first wait after a hard OpenDota 429 (doubles, max 2 h)


PAID_DIR = DATA_DIR / "logs" / "opendota_paid"  # keyed calls per UTC day (--paid-daily-cap)


class PaidCapReached(RuntimeError):
    """Today's paid OpenDota calls (--paid-daily-cap) are used up."""


def paid_count_path(paid_dir: Path, now: float | None = None) -> Path:
    day = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).date().isoformat()
    return Path(paid_dir) / f"{day}.json"


def paid_calls_today(paid_dir: Path, now: float | None = None) -> int | None:
    """Keyed calls made today (UTC), by every process; None when the count can't be read."""
    path = paid_count_path(paid_dir, now)
    if not path.exists():
        return 0
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("requests", 0)
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return value if type(value) is int and value >= 0 else None  # anything else: fail closed


def reserve_paid_call(paid_dir: Path, cap: int, now: float | None = None) -> bool:
    """Count one keyed call against today's cap, under a file lock shared by every process.
    False (and nothing counted) when the cap is reached or the count can't be read."""
    path = paid_count_path(paid_dir, now)
    try:
        with usage_file_lock(path.with_name(path.name + ".lock")):
            spent = paid_calls_today(paid_dir, now)
            if spent is None or spent >= cap:
                return False
            tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"day": path.stem, "requests": spent + 1, "cap": cap}), encoding="utf-8")
            os.replace(tmp, path)
    except OSError:
        return False  # can't count it, so don't make it
    return True


class TrackingClient(OpenDotaClient):
    """OpenDotaClient that remembers OpenDota's remaining daily allowance."""

    remaining_day: int | None = None
    retry_at: float | None = None  # after a hard 429: when to try OpenDota again
    blocks = 0                     # hard 429s in a row (sets the back-off)
    paid_cap: int | None = None    # --paid-daily-cap: keyed calls allowed per UTC day
    paid_dir: Path = PAID_DIR

    def _new_session(self):
        """Every HTTP attempt (the base client retries 429s, timeouts and 5xx up to 4 times)
        is a keyed request, so each one is counted against --paid-daily-cap before it is sent."""
        session = super()._new_session()
        send = session.request

        def counted_request(*args, **kwargs):
            self._reserve_paid()
            return send(*args, **kwargs)

        session.request = counted_request
        return session

    def _reserve_paid(self) -> None:
        if self.paid_cap is not None and not reserve_paid_call(self.paid_dir, self.paid_cap):
            raise PaidCapReached(f"today's paid OpenDota calls ({self.paid_cap:,}) are used up"
                                 " (or the count file can't be read or written)")

    def _request(self, method, endpoint, params=None):
        try:
            response = super()._request(method, endpoint, params)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 429:
                self.note_blocked()
            raise
        self.blocks = 0
        value = response.headers.get("X-Rate-Limit-Remaining-Day")
        if value is not None and value.lstrip("-").isdigit():
            self.remaining_day = int(value)
        return response

    def note_blocked(self) -> None:
        """A 429 that survived the client's own Retry-After retries: OpenDota is refusing us
        (usually the free day is used up, often before X-Rate-Limit-Remaining-Day says so).
        Treat the day as spent, so STRATZ carries on alone, and try OpenDota again after
        30, 60, then 120 min (never later than the next UTC day)."""
        self.blocks += 1
        self.remaining_day = 0
        backoff = OD_BLOCK_BACKOFF_S * 2 ** min(self.blocks - 1, 2)
        now = time.time()
        next_day = (now // 86400 + 1) * 86400
        self.retry_at = min(now + backoff, next_day)
        print(f"OpenDota answered 429 after retries: STRATZ carries on alone; OpenDota tried again "
              f"at {datetime.fromtimestamp(self.retry_at, timezone.utc):%H:%M} UTC.", flush=True)


class Budget:
    """Calls this run may still make: the run cap, and on the free tier the
    daily allowance OpenDota reports."""

    def __init__(self, client: TrackingClient, run_limit: int | None, keyed: bool):
        self.client, self.run_limit, self.keyed = client, run_limit, keyed

    def left(self) -> int:
        left = 10**9
        if self.run_limit is not None:
            left = self.run_limit - self.client.usage.run_requests
        if not self.keyed and self.client.remaining_day is not None:
            left = min(left, self.client.remaining_day - DAILY_MARGIN)
        if self.client.paid_cap is not None:
            spent = paid_calls_today(self.client.paid_dir)
            left = min(left, 0 if spent is None else self.client.paid_cap - spent)
        return left

    def why_stopped(self) -> str:
        if self.client.paid_cap is not None and self.left() <= 0:
            return "Today's paid OpenDota calls are used up. Progress is saved."
        if (not self.keyed and self.client.remaining_day is not None
                and self.client.remaining_day - DAILY_MARGIN <= 0):
            return ("Free-tier daily limit reached (3,000 calls/day). Progress is "
                    "saved: run the same command tomorrow to continue.")
        return "Call budget for this run used up. Progress is saved."


CONSTANT_FILES = ("heroes", "items", "patch", "game_mode", "lobby_type")


def constants_or_cache(client, constants_dir: Path) -> dict[str, Any]:
    """fetch_constants always re-asks OpenDota for the patch list. Once the free day is used
    up that call gets a 429, which used to crash the run before STRATZ got to work; fall back
    to the cached files then (patch day refreshes them properly)."""
    try:
        return fetch_constants(client, constants_dir, refresh=False)
    except (requests.RequestException, RuntimeError, ValueError):
        if not all((constants_dir / f"{name}.json").exists() for name in CONSTANT_FILES):
            raise
        cached = {name: read_json(constants_dir / f"{name}.json") for name in CONSTANT_FILES}
        try:
            newest = resolve_current_patch(cached["patch"]).get("name")
        except (KeyError, TypeError, ValueError, IndexError):
            newest = "?"
        # The patch list can't be refreshed now, so a patch released since the cache was written is
        # missed until OpenDota answers again (the next run); say which patch this run uses.
        print(f"OpenDota refused the constants call; using the cached copies (newest cached patch {newest}).",
              flush=True)
        return cached


def has_purchase_logs(match: dict[str, Any]) -> bool:
    """A parsed OpenDota game carries every player's purchase_log; without them it's no use
    for item stats (Borty, 2026-11-26: parsed games with purchase logs only)."""
    players = match.get("players") or []
    return bool(players) and all(isinstance(p.get("purchase_log"), list) for p in players)


def opendota_first_active(remaining_day: int | None, reserve: int | None, *, keyed: bool,
                          stratz_only: bool) -> bool:
    """--opendota-first: while OpenDota's free day has more than `reserve` calls left, half the
    new candidates go to OpenDota instead of STRATZ. Only OpenDota parses carry buys of items
    STRATZ doesn't know yet (the 7.42 new items), so the free calls are spent from the start
    of the day instead of after STRATZ's quota, and the reserve still pays for finding games."""
    return (reserve is not None and not keyed and not stratz_only and remaining_day is not None
            and remaining_day - DAILY_MARGIN > reserve)


def opendota_day_spent(remaining_day: int | None, keyed: bool) -> bool:
    """OpenDota's free daily allowance is used up (only matters without a key)."""
    return not keyed and remaining_day is not None and remaining_day - DAILY_MARGIN <= 0


def seed_accounts(matches_dir: Path, limit: int = 300) -> list[int]:
    """Steam accounts from the newest OpenDota-parsed match files: the first seeds for
    finding games through STRATZ player histories (STRATZ-converted files carry no ids)."""
    seeds: list[int] = []
    for path in sorted(matches_dir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)[:4000]:
        try:
            players = read_json(path).get("players") or []
        except (OSError, ValueError, AttributeError):
            continue
        seeds += [p["account_id"] for p in players if isinstance(p.get("account_id"), int) and p["account_id"] > 0]
        if len(seeds) >= limit:
            break
    return list(dict.fromkeys(seeds))


def load_state(path: Path) -> dict[str, Any]:
    if path.exists():
        state = read_json(path)
        state.setdefault("queue", [])
        state.setdefault("waiting", {})
        return state
    return {"cursor": None, "queue": [], "waiting": {}}


def save_state(path: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    write_json(path, state)


def accepted_ids(manifest: Path, min_rank: int) -> set[int]:
    """Match IDs whose latest manifest record is accepted at or above the rank
    floor. Records without a rank (older pulls) don't count toward the target."""
    latest: dict[int, bool] = {}
    if manifest.exists():
        with manifest.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record.get("match_id"), int):
                    rank = record.get("avg_rank_tier")
                    latest[record["match_id"]] = bool(
                        record.get("accepted") and isinstance(rank, (int, float))
                        and rank >= min_rank)
    return {match_id for match_id, ok in latest.items() if ok}


FOCUS_STATUS = DATA_DIR / "logs" / "focus_status.json"
ANONYMOUS_ACCOUNT = 4294967295  # the account id private profiles show as
BLOCKED = object()  # fetch() result for a hard OpenDota 429: keep the game, retry later


def focus_accepted(manifest: Path, hero: int) -> set[int]:
    """Accepted games that had the focus hero in them (manifest records carry focus_hero)."""
    latest: dict[int, bool] = {}
    if manifest.exists():
        with manifest.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record.get("match_id"), int):
                    latest[record["match_id"]] = bool(record.get("accepted")
                                                      and record.get("focus_hero") == hero)
    return {match_id for match_id, ok in latest.items() if ok}


def parse_since(value: str | None) -> int | None:
    """--focus-since: unix seconds or an ISO time (Z allowed)."""
    if not value:
        return None
    if value.isdecimal():
        return int(value)
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def write_focus_status(path: Path, **fields: Any) -> None:
    """Games collected for the focus hero, for the site and the Pi's health checks to read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), **fields})


def known_ids(manifest: Path, matches_dir: Path) -> set[int]:
    """Everything already decided on, so it's never fetched twice."""
    ids = {int(p.stem) for p in matches_dir.glob("*.json") if p.stem.isdecimal()}
    if manifest.exists():
        with manifest.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    ids.add(int(json.loads(line)["match_id"]))
                except (ValueError, KeyError, TypeError):
                    continue
    return ids


def mature_cursor(rows: list[dict[str, Any]], min_age_seconds: float) -> int | None:
    """Estimate the match ID of games that *started* about min_age_seconds ago,
    using how fast IDs grow across the newest page. Starting there skips pages
    of games that are too fresh to use."""
    pairs = [(r["match_id"], r["start_time"]) for r in rows
             if isinstance(r.get("match_id"), int) and isinstance(r.get("start_time"), int)]
    if len(pairs) < 10 or min_age_seconds <= 0:
        return None
    ids = [p[0] for p in pairs]
    starts = [p[1] for p in pairs]
    span = max(starts) - min(starts)
    if span <= 0:
        return None
    per_second = (max(ids) - min(ids)) / span
    lag = max(0.0, time.time() - max(starts))
    jump = per_second * max(0.0, min_age_seconds - lag) * 1.05
    return int(max(ids) - jump) if jump > 0 else None


def row_heroes(row: dict[str, Any]) -> list[Any]:
    """Hero ids in a candidate row: STRATZ focus rows carry `heroes`, OpenDota's publicMatches
    rows radiant_team / dire_team."""
    if isinstance(row.get("heroes"), list):
        return row["heroes"]
    return [h for side in ("radiant_team", "dire_team") for h in (row.get(side) or [])]


def has_hero(match: dict[str, Any], hero: int) -> bool:
    return any(p.get("hero_id") == hero for p in match.get("players") or [])


def candidate_rows(rows, *, lobby, mode, min_rank, min_age_seconds, skip, min_start_age_seconds=0.0,
                   window=None, hero=None):
    now = time.time()
    keep = []
    for row in rows:
        match_id = row.get("match_id")
        if not isinstance(match_id, int) or match_id in skip:
            continue
        if hero is not None and hero not in row_heroes(row):
            continue
        if row.get("lobby_type") != lobby or row.get("game_mode") != mode:
            continue
        if not isinstance(row.get("avg_rank_tier"), (int, float)) or row["avg_rank_tier"] < min_rank:
            continue
        if not isinstance(row.get("duration"), (int, float)) or row["duration"] <= 0:
            continue
        ended = (row.get("start_time") or 0) + row["duration"]
        if now - ended < min_age_seconds:
            continue
        # Newest-games bias: near the scan edge only short games have finished.
        # Requiring the game to have *started* hours ago lets long games finish too.
        if now - (row.get("start_time") or 0) < min_start_age_seconds:
            continue
        if window and not in_patch_window(row.get("start_time"), window):
            continue
        keep.append({"match_id": match_id, "avg_rank_tier": row["avg_rank_tier"],
                     "start_time": row.get("start_time") or 0})
    return keep


SLICE_SECONDS = 3600


def slice_of(start_time: int) -> int:
    return int(start_time // SLICE_SECONDS)


def slice_quota(slice_index: int, patch_start: float, now: float, per_hour: float, older: float) -> int:
    """Spread mode (Borty, 2026-11-26): candidates to take from one hour of games. The newest
    hour gets `per_hour`, the patch's first hour `older` x that, linear in between, so every
    day of the patch is sampled and newer days weigh more."""
    mid = (slice_index + 0.5) * SLICE_SECONDS
    span = max(1.0, now - patch_start)
    frac = min(1.0, max(0.0, (mid - patch_start) / span))
    return max(1, round(per_hour * SLICE_SECONDS / 3600 * (older + (1 - older) * frac)))


def estimate_id(target_time: float, anchors: list[tuple[int, int]]) -> int | None:
    """Match ID of a game that started at target_time, by linear fit between the two
    farthest-apart (match_id, start_time) anchors. IDs grow almost linearly with time."""
    pts = sorted({a for a in anchors if a and a[1]}, key=lambda a: a[1])
    if len(pts) < 2 or pts[-1][1] == pts[0][1]:
        return None
    (id0, t0), (id1, t1) = pts[0], pts[-1]
    return int(id0 + (id1 - id0) * (target_time - t0) / (t1 - t0))


def spread_filter(new: list[dict[str, Any]], counts: dict[str, int], quota) -> list[dict[str, Any]]:
    """Keep candidates while their hour still has quota; counts is updated in place."""
    keep = []
    for c in new:
        key = str(slice_of(c["start_time"]))
        if counts.get(key, 0) < quota(int(key)):
            counts[key] = counts.get(key, 0) + 1
            keep.append(c)
    return keep


def sweep_finished(rows: list[dict[str, Any]], cursor: int | None, state: dict[str, Any],
                   window: dict[str, Any] | None) -> bool:
    """True when a backwards scan has nothing new left below this point: the
    whole page started before the patch window, or the scan has reached the
    top of the previous sweep (everything below it was already listed)."""
    floor_id = state.get("floor_id")
    if floor_id and cursor is not None and cursor <= floor_id:
        return True
    if not window or window.get("min_start_time") is None:
        return False
    starts = [r["start_time"] for r in rows if isinstance(r.get("start_time"), int)]
    return bool(starts) and max(starts) < window["min_start_time"]


def finish_sweep(state: dict[str, Any]) -> None:
    """Remember where this sweep started, so the next one stops there."""
    top = state.pop("sweep_top", None)
    if top:
        state["floor_id"] = max(int(state.get("floor_id") or 0), int(top))
    state["cursor"] = 0
    state.pop("slice_counts", None)


def collect(args: argparse.Namespace) -> int:
    if args.paid_daily_cap is not None and args.focus_hero is None:
        raise SystemExit("--paid-daily-cap is only for focus games: it needs --focus-hero")
    if args.focus_hero is not None and args.paid_daily_cap is None and os.getenv("OPENDOTA_API_KEY"):
        print("Focus without --paid-daily-cap: the OpenDota key isn't used (free calls only).")
        args.free_tier = True
    if args.free_tier:
        os.environ.pop("OPENDOTA_API_KEY", None)  # never spend: free daily allowance only
    keyed = bool(os.getenv("OPENDOTA_API_KEY"))
    if args.per_minute > 60 and not keyed:
        raise SystemExit("More than 60 calls/minute needs OPENDOTA_API_KEY in .env")
    client = TrackingClient(API, max_requests=args.per_minute,
                            usage_path=Path(args.usage), request_limit=args.budget)
    if keyed and args.paid_daily_cap is not None:
        client.paid_cap, client.paid_dir = args.paid_daily_cap, Path(args.paid_dir)
        spent = paid_calls_today(client.paid_dir)
        print(f"Paid OpenDota calls today: {spent if spent is not None else '?'} of {args.paid_daily_cap:,} "
              f"(${args.paid_daily_cap * 0.0001:.2f}/day cap)", flush=True)
    budget = Budget(client, args.budget, keyed)
    matches_dir, manifest, state_path = Path(args.matches_dir), Path(args.manifest), Path(args.state)
    matches_dir.mkdir(parents=True, exist_ok=True)

    constants = constants_or_cache(client, Path(args.constants_dir))
    patch = int(resolve_current_patch(constants["patch"])["id"])
    window = patch_window()
    if args.auto_patch:
        moved = effective_window(window, constants["patch"])
        if moved is not window:
            print(f"New patch {moved['name']} (OpenDota id {moved['opendota_patch_id']}): collecting games "
                  f"from {datetime.fromtimestamp(moved['min_start_time'], timezone.utc):%Y-%m-%d %H:%M} UTC.",
                  flush=True)
        window = moved
    if window and window.get("opendota_patch_id") not in (None, patch):
        raise SystemExit(f"config/patch_window.json is for OpenDota patch {window['opendota_patch_id']}, "
                         f"but the newest patch is {patch}. Update or delete the window file.")
    mode = resolve_constant_id(constants["game_mode"], "game_mode_all_draft")
    lobby = resolve_constant_id(constants["lobby_type"], "lobby_type_ranked")
    min_rank = args.min_rank if args.min_rank is not None else min_avg_rank_tier()
    min_age = args.min_age_minutes * 60
    min_start_age = args.min_start_age_hours * 3600
    # Where a fresh scan starts: games that started long enough ago on both counts.
    scan_back = max(min_start_age, min_age + 3600)

    focus = args.focus_hero
    focus_since = parse_since(args.focus_since)
    if focus is not None:
        if not args.stratz:
            raise SystemExit("--focus-hero needs --stratz (games are found through STRATZ)")
        if args.state == str(DEFAULT_STATE):
            # Its own queue and seeds: the normal sweep's queue is left as it was for when focus ends.
            state_path = state_path.with_name(f"collect_state_focus_{focus}.json")
        # Only games since the hero came out, still inside the patch window.
        start = (max(focus_since or 0, int((window or {}).get("min_start_time") or 0))
                 or int(time.time() - 7 * 86400))
        window = {**(window or {}), "min_start_time": start,
                  "min_start_time_iso": datetime.fromtimestamp(start, timezone.utc).isoformat()}

    state = load_state(state_path)
    if focus is not None and not state.get("stratz_seeds"):
        main_state = Path(args.state) if args.state != str(DEFAULT_STATE) else DEFAULT_STATE
        if main_state != state_path and main_state.exists():
            state["stratz_seeds"] = list(load_state(main_state).get("stratz_seeds") or [])[-20000:]
    if args.fresh_start:
        state["cursor"] = None  # sample today's games; queued and waiting matches are kept
    if window and state.get("cursor") == 0:
        state["cursor"] = None  # last sweep reached the patch start: sweep the newer games
    done = accepted_ids(manifest, min_rank)
    if args.add:
        args.target = min(args.target, len(done) + args.add)
    skip = known_ids(manifest, matches_dir) | {c["match_id"] for c in state["queue"]} \
        | {int(k) for k in state["waiting"]}
    if window:
        print(f"Patch window {window.get('name')}: games started from {window.get('min_start_time_iso')}"
              + (f" to {window['max_start_time']}" if window.get("max_start_time") else ""))
    print(f"Patch {patch}, ranked All Pick, rank floor {min_rank} | "
          f"{len(done)} accepted so far, target {args.target} | "
          f"{'API key' if keyed else 'free tier'}, {args.per_minute}/min, {args.workers} workers")
    if focus is not None:
        state.setdefault("focus_started", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        print(f"Hero focus on hero {focus}: only games with it, started from "
              f"{window.get('min_start_time_iso')}; state in {state_path.name}")
    if len(done) >= args.target:
        print("Target already reached.")
        return 0

    stats = {"accepted": 0, "rejected": 0, "parse_requested": 0, "gave_up": 0, "pages": 0,
             "stratz_accepted": 0, "stratz_not_parsed": 0, "stratz_searches": 0}
    stratz = None
    if args.stratz:
        stratz = StratzClient(day_reserve=args.stratz_reserve)
        ensure_npcs(stratz)
    focus_done: set[int] = focus_accepted(manifest, focus) if focus is not None else set()
    focus_run = {"accepted": 0, "searches": 0, "od_pages": 0, "od_searches": 0}

    def record(match_id: int, match: dict | None, accepted: bool, reason: str, rank=None,
               source: str = "collect_matches"):
        entry = {"match_id": match_id, "accepted": accepted, "reason": reason,
                 "source": source, "avg_rank_tier": rank,
                 "fetched_at": datetime.now(timezone.utc).isoformat()}
        if match:
            od = match.get("od_data") or {}
            entry.update(patch=match.get("patch"), game_mode=match.get("game_mode"),
                         lobby_type=match.get("lobby_type"), duration=match.get("duration"),
                         has_parsed=od.get("has_parsed"), has_gcdata=od.get("has_gcdata"))
            if focus is not None and has_hero(match, focus):
                entry["focus_hero"] = focus
                grow_focus_pools(match)
                if accepted and match_id not in focus_done:
                    focus_done.add(match_id)
                    focus_run["accepted"] += 1
        append_manifest(manifest, entry)

    def grow_focus_pools(match: dict) -> None:
        """Players in a game with the focus hero: its pickers are searched first, the rest later."""
        hot, seeds = state.setdefault("focus_hot", []), state.setdefault("stratz_seeds", [])
        for player in match.get("players") or []:
            account = player.get("account_id")
            if isinstance(account, int) and 0 < account < ANONYMOUS_ACCOUNT:
                (hot if player.get("hero_id") == focus else seeds).append(account)

    def fetch(match_id: int) -> Any:
        """The match, None on an error, or BLOCKED on a hard 429 (the game is kept for later)."""
        try:
            match = client.get_json(f"matches/{match_id}", params={"meta": 1})
            return match if isinstance(match, dict) else None
        except PaidCapReached:
            return BLOCKED  # keep the game for tomorrow's calls (or the free ones)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 429:
                return BLOCKED
            print(f"{match_id}: fetch error: {exc}")
            return None
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            print(f"{match_id}: fetch error: {exc}")
            return None

    def handle(match_id: int, match: dict | None, rank, checks: int) -> None:
        """Decide a fetched match: accept, wait for its parse, or reject."""
        if match is None:
            record(match_id, None, False, "fetch_error", rank)
            stats["rejected"] += 1
            return
        # Player ranks are there before parsing, so check the floor first and
        # don't spend a parse request + re-fetch on a match that will fail it.
        average = average_rank_tier(match)
        if average is not None and round(average) < min_rank:
            record(match_id, match, False, "below_rank_floor", rank)
            stats["rejected"] += 1
            return
        if window and not in_patch_window(match.get("start_time"), window):
            record(match_id, match, False, "outside_patch_window", rank)
            stats["rejected"] += 1
            return
        if not (match.get("od_data") or {}).get("has_parsed"):
            if checks >= MAX_PARSE_CHECKS:
                record(match_id, match, False, "parse_timeout", rank)
                stats["gave_up"] += 1
                return
            if checks == 0:
                try:
                    client.request_parse(match_id)
                    stats["parse_requested"] += 1
                except (requests.RequestException, RuntimeError) as exc:
                    print(f"{match_id}: parse request failed: {exc}")
            state["waiting"][str(match_id)] = {
                "ready_at": time.time() + PARSE_RECHECK_SECONDS,
                "checks": checks + 1, "avg_rank_tier": rank}
            return
        ok, reason = validate_match(match, current_patch=patch,
                                    ranked_lobby=lobby, ranked_game_mode=mode)
        if ok and not has_purchase_logs(match):
            ok, reason = False, "no_purchase_logs"
        if ok:
            average = average_rank_tier(match)
            if average is None or round(average) < min_rank:
                ok, reason = False, "below_rank_floor"
        write_json(matches_dir / f"{match_id}.json", match)
        record(match_id, match, ok, reason, rank)
        if ok:
            stats["accepted"] += 1
            done.add(match_id)
        else:
            stats["rejected"] += 1

    def try_stratz(match_id: int, rank) -> bool:
        """Settle a new candidate from STRATZ if it has the game parsed.
        Returns False when OpenDota should handle it instead."""
        nonlocal stratz
        client = stratz
        if client is None:  # switched off earlier in this batch (e.g. daily quota): OpenDota takes it
            return False
        try:
            match = fetch_and_convert(client, match_id, STRATZ_RAW_DIR, matches_dir)
        except (RuntimeError, requests.RequestException) as exc:
            if args.stratz_only:
                raise RuntimeError(f"STRATZ unavailable ({exc})") from exc
            print(f"STRATZ off for the rest of this run: {exc}", flush=True)
            stratz = None
            return False
        if not match or not match["od_data"]["has_parsed"]:
            (matches_dir / f"{match_id}.json").unlink(missing_ok=True)
            stats["stratz_not_parsed"] += 1
            if args.stratz_only:
                # Skip it: candidates are plentiful, OpenDota calls are not.
                record(match_id, None, False, "not_parsed_on_stratz", rank, source="stratz")
                stats["rejected"] += 1
                return True
            return False
        ok, reason = validate_match(match, current_patch=patch,
                                    ranked_lobby=lobby, ranked_game_mode=mode)
        average = average_rank_tier(match)
        if ok and (average is None or round(average) < min_rank):
            ok, reason = False, "below_rank_floor"
        if ok and window and not in_patch_window(match.get("start_time"), window):
            ok, reason = False, "outside_patch_window"
        if not ok:
            (matches_dir / f"{match_id}.json").unlink(missing_ok=True)
        record(match_id, match, ok, reason, rank, source="stratz")
        if ok:
            stats["accepted"] += 1
            stats["stratz_accepted"] += 1
            done.add(match_id)
        else:
            stats["rejected"] += 1
        return True

    def run_batch(items: list[tuple[int, Any, int]]) -> None:
        if stratz is not None:
            od_turn = opendota_first_active(client.remaining_day, args.opendota_first, keyed=keyed,
                                            stratz_only=args.stratz_only)
            items = [item for i, item in enumerate(items)
                     if item[2] > 0 or (od_turn and i % 2 == 0) or not try_stratz(item[0], item[1])]
            if not items:
                return
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            fetched = list(pool.map(lambda item: fetch(item[0]), items))
        for (match_id, rank, checks), match in zip(items, fetched):
            if match is BLOCKED:
                keep_blocked(match_id, rank, checks)
            else:
                handle(match_id, match, rank, checks)

    def keep_blocked(match_id: int, rank, checks: int) -> None:
        """OpenDota said 429 mid-batch: keep the game (waiting, or back in the queue), not a reject."""
        if checks > 0:
            state["waiting"][str(match_id)] = {"ready_at": max(time.time() + 60, client.retry_at or 0),
                                              "checks": checks,
                                              "avg_rank_tier": rank}
        else:
            held.append({"match_id": match_id, "avg_rank_tier": rank})

    held: list[dict[str, Any]] = []  # queued games STRATZ hasn't parsed: back to OpenDota later
    seeded: set[int] | None = None  # players already searched on STRATZ (loaded on first use)
    od_spent_day = None  # UTC date OpenDota's free day ran out in this run

    def stratz_step() -> str | None:
        """OpenDota's free day is spent: settle queued games on STRATZ, and when the queue is
        empty find more through a STRATZ player history (the seeds snowball from the players
        met). Returns a stop message, or None to carry on."""
        nonlocal od_spent_day, seeded
        today = datetime.now(timezone.utc).date()
        if od_spent_day is None:
            od_spent_day = today
            print("OpenDota's free day is spent: STRATZ carries on alone (finding games through "
                  "player histories) until the next UTC day.", flush=True)
        elif today != od_spent_day or (client.retry_at is not None and time.time() >= client.retry_at):
            new_day = today != od_spent_day
            od_spent_day = None
            client.remaining_day = None  # the next OpenDota call reads the fresh allowance
            client.retry_at = None
            if new_day:
                client.blocks = 0
            print("New UTC day: OpenDota is back on." if new_day
                  else "Trying OpenDota again after its 429 back-off.", flush=True)
            return None
        if state["queue"]:
            batch, state["queue"] = state["queue"][: args.workers * 4], state["queue"][args.workers * 4:]
            for c in batch:  # a game STRATZ missed once waits for OpenDota: no repeat STRATZ calls
                if c.get("stratz_miss") or not try_stratz(c["match_id"], c["avg_rank_tier"]):
                    held.append(c | {"stratz_miss": 1})
        else:
            seeds = state.setdefault("stratz_seeds", [])
            if not seeds:
                seeds.extend(seed_accounts(matches_dir))
            if seeded is None:
                seeded = set(state.setdefault("stratz_seeded", []))
                seeds[:] = [a for a in seeds if a not in seeded]
            if not seeds:
                return "OpenDota's free day is spent and STRATZ has no players left to search. Progress is saved."
            account = seeds.pop(random.randrange(len(seeds)))  # random pick: don't drift into one clique
            seeded.add(account)
            state["stratz_seeded"].append(account)
            if len(state["stratz_seeded"]) > SEEDED_KEPT:  # cap the state file; old players may be searched again
                del state["stratz_seeded"][: len(state["stratz_seeded"]) - SEEDED_KEPT]
            since = window["min_start_time"] if window else int(time.time() - 7 * 86400)
            try:
                rows, met = stratz.recent_matches(account, since, lobby=lobby, mode=mode)
            except (RuntimeError, requests.RequestException) as exc:
                return f"OpenDota's free day is spent and STRATZ stopped ({exc}). Progress is saved."
            stats["stratz_searches"] += 1
            seeds.extend(a for a in met if a not in seeded and a != account)
            if len(seeds) > 20000:
                del seeds[: len(seeds) - 20000]
            new = candidate_rows(rows, lobby=lobby, mode=mode, min_rank=min_rank, min_age_seconds=min_age,
                                 skip=skip, min_start_age_seconds=min_start_age, window=window)
            if args.spread_per_hour and window:
                counts = state.setdefault("slice_counts", {})
                patch_start, now_t = window["min_start_time"], time.time() - min_start_age
                new = spread_filter(new, counts, lambda sl: slice_quota(sl, patch_start, now_t,
                                                                        args.spread_per_hour, args.spread_older))
            skip.update(c["match_id"] for c in new)
            state["queue"].extend(new)
        if stratz is None:
            return "OpenDota's free day is spent and STRATZ is off for this run. Progress is saved."
        return None

    def od_page(params: dict[str, Any]) -> Any:
        """One /publicMatches page, or None when OpenDota refused with a 429 after retries
        (client.note_blocked has marked the day spent, so the loop hands over to STRATZ, or
        stops cleanly on the budget when STRATZ is off). Other errors still stop the run."""
        try:
            return client.get_json("publicMatches", params=params)
        except PaidCapReached:
            return None  # today's paid calls are spent: the budget check stops the paid part
        except requests.HTTPError as exc:
            if (exc.response is not None and exc.response.status_code == 429
                    and stratz is not None and not keyed):
                return None
            raise

    focus_od_spent: str | None = None  # UTC date OpenDota's free day ran out (hero focus)

    def od_fetch(items: list[dict[str, Any]]) -> None:
        """New candidates STRATZ hasn't parsed: OpenDota details (and a parse request if needed)."""
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            fetched = list(pool.map(lambda c: fetch(c["match_id"]), items))
        for c, match in zip(items, fetched):
            if match is BLOCKED:
                held.append(c | {"stratz_miss": 1})
            else:
                handle(c["match_id"], match, c["avg_rank_tier"], 0)

    def pick_focus_account() -> tuple[int | None, bool]:
        """A player not searched yet: Bex pickers first, then the other players met. Random
        within a pool, so the search doesn't drift into one clique. (account, was a picker)."""
        nonlocal seeded
        hot, seeds = state.setdefault("focus_hot", []), state.setdefault("stratz_seeds", [])
        for pool in (hot, seeds):
            if len(pool) > 20000:
                del pool[: len(pool) - 20000]
        if not seeds and not hot:
            seeds.extend(seed_accounts(matches_dir))
        if seeded is None:
            seeded = set(state.setdefault("stratz_seeded", []))
        for pool, picker in ((hot, True), (seeds, False)):
            while pool:
                pick = pool.pop(random.randrange(len(pool)))
                if pick not in seeded:
                    return pick, picker
        return None, False

    def mark_searched(account: int) -> None:
        seeded.add(account)
        state.setdefault("stratz_seeded", []).append(account)
        if len(state["stratz_seeded"]) > SEEDED_KEPT:
            del state["stratz_seeded"][: len(state["stratz_seeded"]) - SEEDED_KEPT]

    def od_hero_search(account: int, picker: bool) -> None:
        """One OpenDota player history, filtered to ranked AP games with the focus hero: the
        player's own picks for a known picker, else games with it as teammate or opponent."""
        days = max(1, -(-int(time.time() - window["min_start_time"]) // 86400))
        params: dict[str, Any] = {"date": days, "lobby_type": lobby, "game_mode": mode}
        params[("hero_id" if picker else random.choice(("with_hero_id", "against_hero_id")))] = focus
        mark_searched(account)
        focus_run["od_searches"] += 1
        try:
            rows = client.get_json(f"players/{account}/matches", params=params)
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            print(f"OpenDota search for player {account} failed: {exc}", flush=True)
            return
        if not isinstance(rows, list):
            return
        shaped = [{"match_id": r.get("match_id"), "lobby_type": r.get("lobby_type"),
                   "game_mode": r.get("game_mode"), "duration": r.get("duration"),
                   "start_time": r.get("start_time"), "heroes": [focus],
                   # Recent games often lack OpenDota's average rank: let the details decide.
                   "avg_rank_tier": r.get("average_rank") or min_rank}
                  for r in rows if isinstance(r, dict)]
        new = candidate_rows(shaped, lobby=lobby, mode=mode, min_rank=min_rank, min_age_seconds=min_age,
                             skip=skip, min_start_age_seconds=min_start_age, window=window, hero=focus)
        skip.update(c["match_id"] for c in new)
        state["queue"].extend(new)

    def focus_step() -> str | None:
        """--focus-hero: only games with the focus hero. Settle queued ones on STRATZ (OpenDota for
        the ones STRATZ hasn't parsed, while its free day lasts); with the queue empty, find more
        through one STRATZ player history filtered to games with the hero (players who picked it
        are searched first: they keep picking it). OpenDota's publicMatches, filtered to rows with
        the hero, only once STRATZ is off. Returns a stop message, or None to carry on."""
        nonlocal stratz, seeded, focus_od_spent
        today = datetime.now(timezone.utc).date().isoformat()
        if client.retry_at is not None and time.time() >= client.retry_at:
            client.remaining_day, client.retry_at = None, None  # 429 back-off over: try OpenDota again
        if opendota_day_spent(client.remaining_day, keyed):
            if focus_od_spent is None:
                focus_od_spent = today
            elif focus_od_spent != today:
                focus_od_spent, client.remaining_day = None, None  # new UTC day: fresh allowance
        od_ok = budget.left() > args.workers and not opendota_day_spent(client.remaining_day, keyed)
        now = time.time()
        ready = sorted((int(k), v) for k, v in state["waiting"].items() if v["ready_at"] <= now)
        if ready and od_ok:
            batch = ready[: args.workers * 4]
            for match_id, _ in batch:
                del state["waiting"][str(match_id)]
            run_batch([(m, v.get("avg_rank_tier"), v["checks"]) for m, v in batch])
            return None
        if state["queue"]:
            batch, state["queue"] = state["queue"][: args.workers * 4], state["queue"][args.workers * 4:]
            misses = [c for c in batch
                      if c.get("stratz_miss") or not try_stratz(c["match_id"], c["avg_rank_tier"])]
            if misses and od_ok:
                od_fetch(misses)
            else:
                held.extend(c | {"stratz_miss": 1} for c in misses)
            return None
        if stratz is not None:
            hot = state.setdefault("focus_hot", [])
            seeds = state.setdefault("stratz_seeds", [])
            account, _ = pick_focus_account()
            if account is not None:
                try:
                    rows, met, pickers = stratz.hero_matches(account, window["min_start_time"], focus,
                                                             lobby=lobby, mode=mode)
                except (RuntimeError, requests.RequestException) as exc:
                    print(f"STRATZ off for the rest of this run: {exc}", flush=True)
                    stratz = None
                    return None
                focus_run["searches"] += 1
                stats["stratz_searches"] += 1
                mark_searched(account)
                hot.extend(a for a in pickers if a not in seeded)
                seeds.extend(a for a in met - pickers if a not in seeded)
                new = candidate_rows(rows, lobby=lobby, mode=mode, min_rank=min_rank, min_age_seconds=min_age,
                                     skip=skip, min_start_age_seconds=min_start_age, window=window, hero=focus)
                skip.update(c["match_id"] for c in new)
                state["queue"].extend(new)
                return None
        if od_ok and keyed:  # paid key (--paid-daily-cap): OpenDota player histories, like STRATZ's
            account, picker = pick_focus_account()
            if account is not None:
                od_hero_search(account, picker)
                return None
        if state["waiting"] and od_ok:
            time.sleep(30)  # parse requests pending: wait for them rather than walk more pages
            return None
        if od_ok:
            params = {"min_rank": min_rank}
            if state.get("focus_cursor"):
                params["less_than_match_id"] = state["focus_cursor"]
            rows = od_page(params)
            if rows is None:
                return None  # 429: the day is marked spent
            if not isinstance(rows, list):
                return None  # an error body, not a page: keep the cursor, try again next loop
            stats["pages"] += 1
            focus_run["od_pages"] += 1
            ids = [r["match_id"] for r in rows or [] if isinstance(r.get("match_id"), int)]
            starts = [r["start_time"] for r in rows or [] if isinstance(r.get("start_time"), int)]
            new = candidate_rows(rows or [], lobby=lobby, mode=mode, min_rank=min_rank, min_age_seconds=min_age,
                                 skip=skip, min_start_age_seconds=min_start_age, window=window, hero=focus)
            skip.update(c["match_id"] for c in new)
            state["queue"].extend(new)
            # Walk back to the hero's release, then start again from the newest games.
            state["focus_cursor"] = (min(ids) if ids and starts and max(starts) >= window["min_start_time"]
                                     else None)
            return None
        return ("Hero focus: STRATZ's quota (reserve kept) and OpenDota's free day are both used up. "
                "Progress is saved.")

    def focus_status(final: bool = False) -> None:
        hours = max(1e-9, (time.time() - started) / 3600)
        write_focus_status(
            Path(args.focus_status), hero_id=focus, since=window.get("min_start_time_iso"),
            games=len(focus_done), counted_from=state.get("focus_started"),
            note=("games = accepted ranked All Pick games with the hero, collected while focus mode "
                  "was on (from counted_from); games the normal sweep took earlier aren't counted"),
            games_this_run=focus_run["accepted"],
            per_hour_this_run=round(focus_run["accepted"] / hours, 1),
            run_started=datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="seconds"),
            stratz_searches_this_run=focus_run["searches"],
            stratz_calls_this_run=stratz.calls if stratz is not None else None,
            opendota_pages_this_run=focus_run["od_pages"],
            opendota_searches_this_run=focus_run["od_searches"], running=not final)

    started = time.time()
    top: tuple[int, int] | None = None  # (match_id, start_time) of the newest game seen
    sweeps_restarted = 0
    last_report = 0.0
    stopped = None
    try:
        while len(done) < args.target:
            if args.until is not None and time.time() >= args.until:
                stopped = "Stop time reached (a new UTC day: the paid-call count starts again)."
                break
            run_left = None if args.budget is None else args.budget - client.usage.run_requests
            stratz_turn = focus is not None or (
                stratz is not None and not args.stratz_only
                and opendota_day_spent(client.remaining_day, keyed)
                and (run_left is None or run_left > args.workers))
            if budget.left() <= args.workers and not stratz_turn:
                stopped = budget.why_stopped()
                break
            now = time.time()
            ready = sorted((int(k), v) for k, v in state["waiting"].items() if v["ready_at"] <= now)
            if stratz_turn:
                stopped = focus_step() if focus is not None else stratz_step()
                if stopped:
                    break
            elif ready:
                batch = ready[: min(args.workers * 4, max(1, budget.left() - args.workers))]
                for match_id, _ in batch:
                    del state["waiting"][str(match_id)]
                run_batch([(m, v.get("avg_rank_tier"), v["checks"]) for m, v in batch])
            elif state["waiting"] and len(done) + EXPECTED_PARSE_YIELD * len(state["waiting"]) >= args.target:
                # Enough matches are already waiting on parses to reach the
                # target: wait for them instead of buying more candidates.
                wait = min(v["ready_at"] for v in state["waiting"].values()) - time.time()
                if wait > 10:
                    print(f"Enough candidates in flight; waiting {int(wait)}s for "
                          f"{len(state['waiting'])} parse(s)...", flush=True)
                time.sleep(min(max(wait, 1), 60))
            elif state["queue"]:
                take = min(len(state["queue"]), args.workers * 4, max(1, budget.left() - args.workers))
                batch, state["queue"] = state["queue"][:take], state["queue"][take:]
                run_batch([(c["match_id"], c["avg_rank_tier"], 0) for c in batch])
            elif state["cursor"] is None or state["cursor"] > 0:
                params = {"min_rank": min_rank}
                if state["cursor"]:
                    params["less_than_match_id"] = state["cursor"]
                rows = od_page(params)
                if rows is None:
                    continue  # OpenDota refused (429): the next pass is STRATZ's turn
                stats["pages"] += 1
                if not isinstance(rows, list) or not rows:
                    print("No more candidate pages.")
                    state["cursor"] = 0
                    continue
                timed = [(r["match_id"], r["start_time"]) for r in rows
                         if isinstance(r.get("match_id"), int) and isinstance(r.get("start_time"), int)]
                if state["cursor"] is None:
                    top = max(timed)  # newest game: anchor for later jump estimates
                    state["sweep_top"] = top[0]
                    # ID growth from one page underestimates long jumps; aim 25% further back.
                    jump = mature_cursor(rows, scan_back * 1.25)
                    if jump is not None:
                        print(f"Starting the scan at mature matches (below ID {jump}).")
                        state["cursor"] = jump
                        state["sweep_top"] = jump
                        continue
                # Whole page still too young: jump again, using the ID rate between the
                # newest game and this page (paging back one page at a time wastes calls).
                if timed and min_start_age > 0 and time.time() - max(t for _, t in timed) < min_start_age:
                    low_id, low_start = min(timed)
                    if top is None:
                        anchor = od_page({"min_rank": min_rank})
                        if anchor is None:
                            continue
                        stats["pages"] += 1
                        top = max((r["match_id"], r["start_time"]) for r in anchor
                                  if isinstance(r.get("match_id"), int) and isinstance(r.get("start_time"), int))
                    if top[1] > low_start:
                        rate = (top[0] - low_id) / (top[1] - low_start)
                        short = min_start_age - (time.time() - low_start) + 1800
                        state["cursor"] = int(low_id - rate * short)
                        print(f"Page still too young; jumping to ID {state['cursor']}.", flush=True)
                        continue
                if sweep_finished(rows, state["cursor"], state, window):
                    finish_sweep(state)
                    if sweeps_restarted < 1:
                        # Start the next sweep (newest mature games down to this one's top) now,
                        # instead of ending the run and idling an hour. Once per run, so a run
                        # with nothing newly matured can't loop on page calls.
                        sweeps_restarted += 1
                        state["cursor"] = None
                        print("Scan reached the patch start (or the last sweep): starting the next sweep "
                              "from the newest mature games.", flush=True)
                    else:
                        print("Scan reached the patch start (or the last sweep): "
                              "the next run sweeps the games that have matured since.", flush=True)
                    continue
                new = candidate_rows(rows, lobby=lobby, mode=mode, min_rank=min_rank,
                                     min_age_seconds=min_age, skip=skip,
                                     min_start_age_seconds=min_start_age, window=window)
                page_low = min(r["match_id"] for r in rows if isinstance(r.get("match_id"), int))
                next_cursor = page_low
                if args.spread_per_hour and window and timed:
                    counts = state.setdefault("slice_counts", {})
                    patch_start, now_t = window["min_start_time"], time.time() - min_start_age

                    def quota(s: int) -> int:
                        return slice_quota(s, patch_start, now_t, args.spread_per_hour, args.spread_older)

                    new = spread_filter(new, counts, quota)
                    low = min(timed, key=lambda a: a[1])
                    oldest = state.get("anchor_low")
                    if not oldest or low[1] < oldest[1]:
                        state["anchor_low"] = list(low)
                    s = slice_of(low[1])
                    if counts.get(str(s), 0) >= quota(s):  # this hour is full: jump to the next older one
                        guess = estimate_id(s * SLICE_SECONDS - 60,
                                            [tuple(state["anchor_low"]), tuple(top) if top else None, low])
                        if guess is not None and guess < page_low:
                            next_cursor = guess
                            print(f"Spread: hour {datetime.fromtimestamp(s * SLICE_SECONDS, timezone.utc):%m-%d %H}:00 "
                                  f"full ({counts[str(s)]}); jumping to ID {guess}.", flush=True)
                skip.update(c["match_id"] for c in new)
                state["queue"].extend(new)
                state["cursor"] = next_cursor
            elif state["waiting"]:
                wait = min(v["ready_at"] for v in state["waiting"].values()) - time.time()
                print(f"Waiting {max(0, int(wait))}s for {len(state['waiting'])} parse(s)...")
                time.sleep(min(max(wait, 1), 60))
            else:
                stopped = "Ran out of candidate matches."
                break
            if time.time() - last_report > 30:
                last_report = time.time()
                state["free_calls_left_today"] = client.remaining_day
                state["free_calls_checked_at"] = datetime.now(timezone.utc).isoformat()
                save_state(state_path, state)
                rate = stats["accepted"] / max(1e-9, (time.time() - started) / 60)
                print(f"PROGRESS {len(done)}/{args.target} accepted | +{stats['accepted']} this run "
                      + (f"({stats['stratz_accepted']} STRATZ, STRATZ calls {stratz.calls}) "
                         if args.stratz and stratz is not None else "")
                      + f"({rate:.1f}/min) | queue {len(state['queue'])} | waiting on parse "
                      f"{len(state['waiting'])} | calls {client.usage.run_requests}"
                      + ("" if keyed or client.remaining_day is None
                         else f" | free calls left today {client.remaining_day}")
                      + ("" if focus is None else
                         f" | focus hero {focus}: {len(focus_done)} games (+{focus_run['accepted']} this run, "
                         f"{focus_run['searches']} searches)"), flush=True)
                if focus is not None:
                    focus_status()
    except KeyboardInterrupt:
        stopped = "Stopped by user. Progress is saved."
    except (RuntimeError, requests.RequestException) as exc:
        stopped = f"Stopped: {exc}. Progress is saved."
    finally:
        state["queue"] = held + state["queue"]
        if focus is not None:
            focus_status(final=True)
        if client.remaining_day is not None:
            state["free_calls_left_today"] = client.remaining_day
            state["free_calls_checked_at"] = datetime.now(timezone.utc).isoformat()
        save_state(state_path, state)

    minutes = (time.time() - started) / 60
    print(f"\nAccepted {stats['accepted']} new matches in {minutes:.1f} min "
          f"({len(done)}/{args.target} total).")
    if args.stratz:
        print(f"STRATZ: {stats['stratz_accepted']} accepted, {stats['stratz_not_parsed']} not parsed there "
              f"(sent to OpenDota)")
    print(f"Calls this run: {client.usage.run_requests} | pages {stats['pages']} | "
          f"parse requests {stats['parse_requested']} | rejected {stats['rejected']} | "
          f"never parsed {stats['gave_up']}")
    if stats["accepted"]:
        print(f"About {client.usage.run_requests / stats['accepted']:.1f} calls per accepted match.")
    if stopped:
        print(stopped)
    return 0


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("target", nargs="?", type=int, default=5000,
                    help="total accepted matches wanted in data/matches (default 5000)")
    ap.add_argument("--min-rank", type=int, default=None,
                    help="average rank_tier floor (default from config/phase1.json; 62 = Ancient 2)")
    ap.add_argument("--min-start-age-hours", type=float, default=4,
                    help="only take games that started at least this long ago, so long games are "
                         "included too (fixes the newest-games bias; default 4)")
    ap.add_argument("--free-tier", action="store_true",
                    help="ignore OPENDOTA_API_KEY and use only the free daily allowance (no spend)")
    ap.add_argument("--stratz", action="store_true",
                    help="ask STRATZ first (free STRATZ_TOKEN in .env); OpenDota only for games "
                         "STRATZ hasn't parsed")
    ap.add_argument("--stratz-only", action="store_true",
                    help="with --stratz: skip games STRATZ hasn't parsed instead of sending them to "
                         "OpenDota, so OpenDota calls only go on finding games (~10k matches/day free)")
    ap.add_argument("--auto-patch", action="store_true",
                    help="when OpenDota lists a newer patch than config/patch_window.json, collect that "
                         "patch from its release date instead of stopping (24/7 collector)")
    ap.add_argument("--spread-per-hour", type=float, default=0,
                    help="spread the sweep across the patch: take at most this many candidates from the "
                         "newest hour of games (fewer from older hours, see --spread-older), then jump "
                         "to the next older hour. 0 = take every candidate (old behaviour)")
    ap.add_argument("--spread-older", type=float, default=0.4,
                    help="spread: the patch's first hour gets this share of the newest hour's quota")
    ap.add_argument("--opendota-first", type=int, default=None, metavar="RESERVE",
                    help="free + --stratz: while more than RESERVE free OpenDota calls are left today, "
                         "every other new candidate goes to OpenDota first (new-item buys), not STRATZ")
    ap.add_argument("--focus-hero", type=int, default=None, metavar="HERO_ID",
                    help="with --stratz: collect only games with this hero (a new hero's first days), "
                         "found through STRATZ player histories filtered to the hero, OpenDota for the "
                         "rest; the normal sweep's queue waits in collect_state.json until focus is off")
    ap.add_argument("--focus-since", default=None,
                    help="focus: only games that started from this time (ISO or unix seconds), e.g. "
                         "the hero's release; the patch window still applies")
    ap.add_argument("--focus-status", default=str(FOCUS_STATUS),
                    help="focus: where the games-collected count is written (JSON)")
    ap.add_argument("--paid-daily-cap", type=int, default=None, metavar="CALLS",
                    help="focus only: with OPENDOTA_API_KEY, at most CALLS keyed calls per UTC day, counted "
                         "across every process in --paid-dir (25000 = $2.50). Focus without it never uses the key")
    ap.add_argument("--paid-dir", default=str(PAID_DIR), help="where the per-day paid-call counts live")
    ap.add_argument("--until", type=float, default=None, metavar="UNIX_TIME",
                    help="stop the run at this time (pull_until: UTC midnight, so a daily paid cap recounts)")
    ap.add_argument("--stratz-reserve", type=int, default=None,
                    help="STRATZ calls left unspent each day for other users of the token, e.g. the "
                         "site's /me/ relay (default 300)")
    ap.add_argument("--fresh-start", action="store_true",
                    help="start scanning from today's games instead of where the last run stopped")
    ap.add_argument("--add", type=int, default=None,
                    help="collect this many more accepted matches this run (capped by the target)")
    ap.add_argument("--min-age-minutes", type=float, default=120,
                    help="only take matches finished at least this long ago (default 120)")
    ap.add_argument("--per-minute", type=int, default=55,
                    help="calls per minute (default 55: a little under the free tier's 60, "
                         "so bursts never hit 429; a key allows up to 3000)")
    ap.add_argument("--workers", type=int, default=4, help="parallel requests (default 4)")
    ap.add_argument("--budget", type=int, default=None,
                    help="max calls this run (default: no cap with a key; the daily allowance on free)")
    ap.add_argument("--state", default=str(DEFAULT_STATE))
    ap.add_argument("--usage", default=str(DEFAULT_USAGE))
    ap.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    ap.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    return ap.parse_args()


if __name__ == "__main__":
    raise SystemExit(collect(parse_args()))
