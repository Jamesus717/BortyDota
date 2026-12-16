"""Collect parsed ranked All Pick matches and OpenDota GC metadata."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import errno
import json
import math
import os
import time
from collections import Counter, deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from threading import Lock, get_ident, local
from typing import Any, Iterator

import requests
from dotenv import load_dotenv

if os.name == "nt":
    import msvcrt
else:
    import fcntl


API = "https://api.opendota.com/api"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
DEFAULT_MATCHES_DIR = DATA_DIR / "matches"
DEFAULT_CONSTANTS_DIR = DATA_DIR / "constants"
DEFAULT_MANIFEST = DATA_DIR / "match_manifest.jsonl"
DEFAULT_USAGE = DATA_DIR / "api_usage.json"
DEFAULT_STATE = DATA_DIR / "collector_state.json"
DEFAULT_REQUEST_LIMIT = 60
DEFAULT_WINDOW_SECONDS = 60.0
DEFAULT_MONTHLY_LIMIT = 50_000
DEFAULT_SOURCE = "public"
DEFAULT_MIN_MATCH_AGE_MINUTES = 120.0
TEMPORARY_FAILURE_RETRY_SECONDS = 2 * 60 * 60
PARSE_POLL_INTERVAL_SECONDS = 60.0
PARSE_MAX_WAIT_SECONDS = 5 * 60
DEFAULT_RATE_LIMIT_STATE_NAME = "api_rate_limit.json"
USAGE_REPLACE_ATTEMPTS = 8
USAGE_REPLACE_DELAY_SECONDS = 0.1
RETRYABLE_CACHE_REASONS = frozenset(
    {
        "not_parsed",
        "missing_gcdata",
        "missing_result",
        "not_completed",
        "missing_players",
        "invalid_player",
        "incomplete_metadata_players",
        "metadata_slot_mismatch",
        "missing_inventory_snapshot",
        "missing_ability_upgrades",
        "missing_level_up_times",
    }
)

load_dotenv(ROOT / ".env")


@contextmanager
def usage_file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (
                        errno.EACCES,
                        errno.EAGAIN,
                        errno.EDEADLK,
                    ):
                        raise
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def replace_usage_file(temporary: Path, target: Path) -> None:
    for attempt in range(USAGE_REPLACE_ATTEMPTS):
        try:
            temporary.replace(target)
            return
        except PermissionError:
            if attempt + 1 == USAGE_REPLACE_ATTEMPTS:
                raise
            time.sleep(USAGE_REPLACE_DELAY_SECONDS * 2**attempt)


class RequestRateLimiter:
    def __init__(
        self,
        max_requests: int = DEFAULT_REQUEST_LIMIT,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        state_path: Path | None = None,
    ) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be positive")
        if window_seconds <= 0:
            raise ValueError(
                "window_seconds must be positive"
            )
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.request_times: deque[float] = deque()
        self.blocked_until = 0.0
        self.lock = Lock()
        self.state_path = Path(state_path) if state_path is not None else None
        self.lock_path = (
            self.state_path.with_name(f"{self.state_path.name}.lock")
            if self.state_path is not None
            else None
        )

    @contextmanager
    def _state_lock(self) -> Iterator[None]:
        if self.lock_path is None:
            yield
            return
        with usage_file_lock(self.lock_path):
            yield

    def _load_state(self) -> tuple[list[float], float]:
        if self.state_path is None:
            return list(self.request_times), self.blocked_until
        if not self.state_path.exists():
            return [], 0.0

        value = json.loads(self.state_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError(
                f"Invalid API rate-limit state: {self.state_path}"
            )
        raw_times = value.get("request_times", [])
        blocked_until = value.get("blocked_until", 0.0)
        if not isinstance(raw_times, list):
            raise ValueError(
                f"Invalid API rate-limit timestamps: {self.state_path}"
            )
        if (
            not isinstance(blocked_until, (int, float))
            or isinstance(blocked_until, bool)
            or not math.isfinite(blocked_until)
        ):
            raise ValueError(
                f"Invalid API rate-limit backoff: {self.state_path}"
            )

        request_times: list[float] = []
        for timestamp in raw_times:
            if (
                not isinstance(timestamp, (int, float))
                or isinstance(timestamp, bool)
                or not math.isfinite(timestamp)
            ):
                raise ValueError(
                    f"Invalid API rate-limit timestamp: {self.state_path}"
                )
            request_times.append(float(timestamp))
        return request_times, float(blocked_until)

    def _save_state(
        self,
        request_times: list[float],
        blocked_until: float,
    ) -> None:
        if self.state_path is None:
            self.request_times = deque(request_times)
            self.blocked_until = blocked_until
            return

        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_name(
            f".{self.state_path.name}.{os.getpid()}."
            f"{get_ident()}.tmp"
        )
        try:
            temporary.write_text(
                json.dumps(
                    {
                        "request_times": request_times,
                        "blocked_until": blocked_until,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            replace_usage_file(temporary, self.state_path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def wait(self) -> None:
        while True:
            with self.lock, self._state_lock():
                now = time.time()
                request_times, blocked_until = self._load_state()
                cutoff = now - self.window_seconds
                request_times = [
                    timestamp
                    for timestamp in request_times
                    if timestamp > cutoff
                ]
                if now < blocked_until:
                    sleep_for = blocked_until - now
                elif len(request_times) < self.max_requests:
                    request_times.append(now)
                    self._save_state(request_times, blocked_until)
                    return
                else:
                    sleep_for = (
                        min(request_times) + self.window_seconds - now
                    )
                self._save_state(request_times, blocked_until)
            sleep_for = max(0.01, sleep_for)
            time.sleep(sleep_for)

    def defer(self, seconds: float) -> None:
        with self.lock, self._state_lock():
            request_times, blocked_until = self._load_state()
            blocked_until = max(
                blocked_until, time.time() + max(0.0, seconds)
            )
            self._save_state(request_times, blocked_until)


class MonthlyUsage:
    def __init__(
        self,
        path: Path,
        limit: int,
        run_limit: int | None = None,
    ) -> None:
        if limit <= 0:
            raise ValueError("monthly_limit must be positive")
        if limit > DEFAULT_MONTHLY_LIMIT:
            raise ValueError(
                f"monthly_limit cannot exceed the free-tier guard of "
                f"{DEFAULT_MONTHLY_LIMIT} calls"
            )
        if run_limit is not None and run_limit <= 0:
            raise ValueError("request_limit must be positive")
        self.path = path
        self.limit = limit
        self.run_limit = run_limit
        self.month = datetime.now(timezone.utc).strftime("%Y-%m")
        self.requests = 0
        self.run_requests = 0
        self.lock = Lock()
        self.lock_path = self.path.with_suffix(
            f"{self.path.suffix}.lock"
        )
        with usage_file_lock(self.lock_path):
            self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        value = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError(f"Invalid API usage ledger: {self.path}")
        if value.get("month") == self.month:
            requests = value.get("requests")
            if not isinstance(requests, int) or requests < 0:
                raise ValueError(f"Invalid API usage count: {self.path}")
            self.requests = requests

    def reserve(self) -> None:
        with self.lock:
            with usage_file_lock(self.lock_path):
                self._load()
                if self.requests >= self.limit:
                    raise RuntimeError(
                        f"OpenDota monthly request guard reached "
                        f"{self.limit} calls"
                    )
                if (
                    self.run_limit is not None
                    and self.run_requests >= self.run_limit
                ):
                    raise RuntimeError(
                        f"OpenDota request limit for this run reached "
                        f"{self.run_limit} calls"
                    )
                self.requests += 1
                self.run_requests += 1
                temporary = self.path.with_name(
                    f".{self.path.name}.{os.getpid()}."
                    f"{get_ident()}.tmp"
                )
                try:
                    temporary.write_text(
                        json.dumps(
                            {
                                "month": self.month,
                                "requests": self.requests,
                                "limit": self.limit,
                            },
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    replace_usage_file(temporary, self.path)
                finally:
                    if temporary.exists():
                        temporary.unlink()


class OpenDotaClient:
    def __init__(
        self,
        base_url: str = API,
        timeout: float = 30.0,
        max_requests: int = DEFAULT_REQUEST_LIMIT,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        usage_path: Path = DEFAULT_USAGE,
        monthly_limit: int = DEFAULT_MONTHLY_LIMIT,
        request_limit: int | None = None,
        rate_limit_state_path: Path | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        if max_requests > DEFAULT_REQUEST_LIMIT and not os.getenv(
            "OPENDOTA_API_KEY"
        ):
            raise ValueError(
                "Requests above the free-tier limit require OPENDOTA_API_KEY"
            )
        self.usage = MonthlyUsage(
            usage_path,
            monthly_limit,
            run_limit=request_limit,
        )
        if rate_limit_state_path is None:
            rate_limit_state_path = self.usage.path.with_name(
                DEFAULT_RATE_LIMIT_STATE_NAME
            )
        self.rate_limiter = RequestRateLimiter(
            max_requests,
            window_seconds,
            state_path=rate_limit_state_path,
        )
        self._thread_local = local()
        self._session_headers = {
            "User-Agent": "DotaWPA/0.1",
            "Accept": "application/json",
        }
        api_key = os.getenv("OPENDOTA_API_KEY")
        if api_key:
            self._session_headers["Authorization"] = api_key

    def _new_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update(self._session_headers)
        return session

    @property
    def session(self) -> requests.Session:
        session = getattr(self._thread_local, "session", None)
        if session is None:
            session = self._new_session()
            self._thread_local.session = session
        return session

    def _request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> requests.Response:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        for attempt in range(4):
            self.rate_limiter.wait()
            self.usage.reserve()
            try:
                response = self.session.request(
                    method,
                    url,
                    params=params,
                    timeout=self.timeout,
                )
            except (requests.Timeout, requests.ConnectionError):
                if attempt == 3:
                    raise
                self.rate_limiter.defer(2**attempt)
                continue

            if response.status_code == 429:
                if attempt == 3:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                self.rate_limiter.defer(
                    parse_retry_after(retry_after)
                )
                continue
            if 500 <= response.status_code <= 599:
                if attempt == 3:
                    response.raise_for_status()
                self.rate_limiter.defer(2**attempt)
                continue

            response.raise_for_status()
            return response

        raise RuntimeError(f"OpenDota request failed after retries: {url}")

    def get_json(
        self, endpoint: str, params: dict[str, Any] | None = None
    ) -> Any:
        return self._request("GET", endpoint, params).json()

    def request_parse(self, match_id: int) -> None:
        self._request("POST", f"request/{match_id}")


def parse_retry_after(value: str | None) -> float:
    if value is None:
        return 60.0
    try:
        return max(1.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return 60.0
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(
            1.0,
            (retry_at - datetime.now(timezone.utc)).total_seconds(),
        )


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=True, separators=(",", ":")),
        encoding="utf-8",
    )


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_constants(
    client: OpenDotaClient,
    output_dir: Path,
    *,
    refresh: bool,
) -> dict[str, Any]:
    constants: dict[str, Any] = {}
    for resource in (
        "heroes",
        "items",
        "patch",
        "game_mode",
        "lobby_type",
    ):
        path = output_dir / f"{resource}.json"
        # Patch IDs change independently of the other, mostly static
        # constants. Refreshing this small resource prevents a stale patch
        # cache from rejecting an otherwise usable current-patch dataset.
        refresh_resource = refresh or resource == "patch"
        if path.exists() and not refresh_resource:
            value = read_json(path)
        else:
            value = client.get_json(f"constants/{resource}")
            write_json(path, value)
        constants[resource] = value
    return constants


def resolve_current_patch(patches: list[dict[str, Any]]) -> dict[str, Any]:
    if not patches:
        raise ValueError("OpenDota returned no patch constants")
    return max(patches, key=lambda patch: int(patch["id"]))


def resolve_constant_id(
    values: dict[str, dict[str, Any]], name: str
) -> int:
    for value in values.values():
        if value.get("name") == name:
            return int(value["id"])
    raise ValueError(f"OpenDota constant {name!r} was not found")


def metadata_players(match: dict[str, Any]) -> dict[int, dict[str, Any]]:
    metadata = match.get("metadata")
    data = metadata.get("data") if isinstance(metadata, dict) else None
    inner = data.get("metadata") if isinstance(data, dict) else None
    teams = inner.get("teams") if isinstance(inner, dict) else None
    if not isinstance(teams, list):
        return {}

    players: dict[int, dict[str, Any]] = {}
    for team in teams:
        if not isinstance(team, dict):
            continue
        for player in team.get("players", []):
            if not isinstance(player, dict):
                continue
            slot = player.get("player_slot")
            if isinstance(slot, int):
                players[slot] = player
    return players


def validate_match(
    match: dict[str, Any],
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
) -> tuple[bool, str]:
    od_data = match.get("od_data")
    if not isinstance(od_data, dict) or not od_data.get("has_parsed"):
        return False, "not_parsed"
    if not od_data.get("has_gcdata"):
        return False, "missing_gcdata"
    if match.get("patch") != current_patch:
        return False, "wrong_patch"
    if match.get("lobby_type") != ranked_lobby:
        return False, "wrong_lobby"
    if match.get("game_mode") != ranked_game_mode:
        return False, "wrong_game_mode"
    if match.get("human_players") != 10:
        return False, "not_ten_human_players"
    if not isinstance(match.get("duration"), (int, float)) or match["duration"] <= 0:
        return False, "not_completed"
    if not isinstance(match.get("radiant_win"), bool):
        return False, "missing_result"

    players = match.get("players")
    if not isinstance(players, list) or len(players) != 10:
        return False, "missing_players"

    metadata_by_slot = metadata_players(match)
    if len(metadata_by_slot) != 10:
        return False, "incomplete_metadata_players"
    for player in players:
        if not isinstance(player, dict):
            return False, "invalid_player"
        slot = player.get("player_slot")
        metadata_player = metadata_by_slot.get(slot)
        if not isinstance(metadata_player, dict):
            return False, "metadata_slot_mismatch"
        if not isinstance(metadata_player.get("inventory_snapshot"), list):
            return False, "missing_inventory_snapshot"
        if not isinstance(metadata_player.get("ability_upgrades"), list):
            return False, "missing_ability_upgrades"
        if not isinstance(metadata_player.get("level_up_times"), list):
            return False, "missing_level_up_times"

    return True, "accepted"


def append_manifest(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=True) + "\n")


def load_cursor(path: Path, source: str, reset: bool) -> int | None:
    if reset or not path.exists():
        return None
    state = read_json(path)
    if not isinstance(state, dict) or state.get("source") != source:
        return None
    cursor = state.get("next_cursor")
    return int(cursor) if isinstance(cursor, int) else None


def load_pending_candidates(
    path: Path,
    source: str,
    reset: bool,
) -> dict[int, float]:
    if reset or not path.exists():
        return {}
    state = read_json(path)
    if not isinstance(state, dict) or state.get("source") != source:
        return {}
    value = state.get("pending_candidates", [])
    if not isinstance(value, list):
        raise ValueError(f"Invalid pending candidate state: {path}")

    pending: dict[int, float] = {}
    for item in value:
        if not isinstance(item, dict):
            raise ValueError(f"Invalid pending candidate: {path}")
        match_id = item.get("match_id")
        ready_at = item.get("ready_at")
        if (
            not isinstance(match_id, int)
            or isinstance(match_id, bool)
            or not isinstance(ready_at, (int, float))
            or isinstance(ready_at, bool)
        ):
            raise ValueError(f"Invalid pending candidate: {path}")
        pending[match_id] = float(ready_at)
    return pending


def save_cursor(
    path: Path,
    source: str,
    cursor: int | None,
    pending_candidates: dict[int, float] | None = None,
) -> None:
    pending = pending_candidates or {}
    write_json(
        path,
        {
            "source": source,
            "next_cursor": cursor,
            "pending_candidates": [
                {"match_id": match_id, "ready_at": ready_at}
                for match_id, ready_at in sorted(pending.items())
            ],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def candidate_page(
    client: OpenDotaClient,
    source: str,
    cursor: int | None,
    ranked_lobby: int,
    ranked_game_mode: int,
    minimum_age_seconds: float = 0.0,
) -> tuple[list[int], int | None, list[tuple[int, float]]]:
    params: dict[str, Any] = {}
    if cursor is not None:
        params["less_than_match_id"] = cursor

    endpoint = "publicMatches" if source == "public" else "parsedMatches"
    try:
        rows = client.get_json(endpoint, params=params)
    except requests.HTTPError as exc:
        response = exc.response
        if cursor is None or response is None or response.status_code != 400:
            raise
        print(
            f"OpenDota rejected cursor {cursor}; "
            "retrying the candidate scan from the newest page"
        )
        rows = client.get_json(endpoint)

    if not isinstance(rows, list):
        raise ValueError(f"OpenDota {endpoint} response is not a list")

    candidates: list[int] = []
    deferred: list[tuple[int, float]] = []
    ids: list[int] = []
    now = time.time()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"OpenDota {endpoint} row is not an object")
        match_id = row.get("match_id")
        if not isinstance(match_id, int) or isinstance(match_id, bool):
            raise ValueError(f"OpenDota {endpoint} row has no valid match_id")
        ids.append(match_id)

        if source == "public" and (
            not isinstance(row.get("duration"), (int, float))
            or row["duration"] <= 0
            or row.get("lobby_type") != ranked_lobby
            or row.get("game_mode") != ranked_game_mode
            or not isinstance(row.get("radiant_win"), bool)
        ):
            continue
        if source == "public" and minimum_age_seconds > 0:
            start_time = row.get("start_time")
            duration = row.get("duration")
            if (
                isinstance(start_time, (int, float))
                and not isinstance(start_time, bool)
                and isinstance(duration, (int, float))
                and not isinstance(duration, bool)
            ):
                ready_at = start_time + duration + minimum_age_seconds
                if now < ready_at:
                    deferred.append((match_id, ready_at))
                    continue
        candidates.append(match_id)

    if not ids:
        return candidates, None, deferred
    return candidates, min(ids), deferred


def cached_match_ids(matches_dir: Path) -> set[int]:
    return {
        int(path.stem)
        for path in matches_dir.glob("*.json")
        if path.stem.isdecimal()
    }


def cached_match_retry_reason(
    path: Path,
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
    retry_after_seconds: float = TEMPORARY_FAILURE_RETRY_SECONDS,
) -> bool:
    try:
        match = read_json(path)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "invalid_cache"
    if not isinstance(match, dict):
        return "invalid_cache"

    valid, reason = validate_match(
        match,
        current_patch=current_patch,
        ranked_lobby=ranked_lobby,
        ranked_game_mode=ranked_game_mode,
    )
    if valid or reason not in RETRYABLE_CACHE_REASONS:
        return None
    try:
        cached_at = path.stat().st_mtime
    except OSError:
        return reason
    if time.time() - cached_at < retry_after_seconds:
        return None
    return reason


def cached_match_requires_refetch(
    path: Path,
    *,
    current_patch: int,
    ranked_lobby: int,
    ranked_game_mode: int,
    retry_after_seconds: float = TEMPORARY_FAILURE_RETRY_SECONDS,
) -> bool:
    return (
        cached_match_retry_reason(
            path,
            current_patch=current_patch,
            ranked_lobby=ranked_lobby,
            ranked_game_mode=ranked_game_mode,
            retry_after_seconds=retry_after_seconds,
        )
        is not None
    )


def fetch_parsed_match(
    client: OpenDotaClient,
    match_id: int,
) -> tuple[dict[str, Any], str | None]:
    print(f"{match_id}: requesting OpenDota parsing")
    client.request_parse(match_id)
    deadline = time.monotonic() + PARSE_MAX_WAIT_SECONDS
    print(
        f"{match_id}: polling for parsed data for up to "
        f"{int(PARSE_MAX_WAIT_SECONDS)} seconds"
    )
    while True:
        match = client.get_json(
            f"matches/{match_id}",
            params={"meta": 1},
        )
        if not isinstance(match, dict):
            raise ValueError("match response is not an object")
        od_data = match.get("od_data")
        if isinstance(od_data, dict) and od_data.get("has_parsed"):
            return match, None

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return (
                match,
                f"OpenDota did not parse match {match_id} "
                f"within {int(PARSE_MAX_WAIT_SECONDS)} seconds",
            )
        print(
            f"{match_id}: still unparsed; checking again in "
            f"{int(PARSE_POLL_INTERVAL_SECONDS)} seconds"
        )
        time.sleep(min(PARSE_POLL_INTERVAL_SECONDS, remaining))


def fetch_match_detail(
    client: OpenDotaClient,
    match_id: int,
    path: Path,
    refresh: bool,
    request_parse: bool = False,
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        if path.exists() and not refresh and not request_parse:
            match = read_json(path)
            error = None
        else:
            if request_parse:
                match, error = fetch_parsed_match(client, match_id)
            else:
                match = client.get_json(
                    f"matches/{match_id}", params={"meta": 1}
                )
                error = None
                if not isinstance(match, dict):
                    raise ValueError("match response is not an object")
                od_data = match.get("od_data")
                if (
                    not isinstance(od_data, dict)
                    or not od_data.get("has_parsed")
                ):
                    match, error = fetch_parsed_match(client, match_id)
        if not isinstance(match, dict):
            raise ValueError("match response is not an object")
        return match, error
    except (
        OSError,
        requests.RequestException,
        json.JSONDecodeError,
        ValueError,
    ) as exc:
        return None, str(exc)


def collect(args: argparse.Namespace) -> int:
    if args.limit <= 0:
        raise ValueError("limit must be positive")
    if args.max_pages <= 0:
        raise ValueError("max_pages must be positive")
    if args.workers <= 0:
        raise ValueError("workers must be positive")
    min_age_minutes = float(
        getattr(args, "min_age_minutes", DEFAULT_MIN_MATCH_AGE_MINUTES)
    )
    if not math.isfinite(min_age_minutes) or min_age_minutes < 0:
        raise ValueError("min_age_minutes must be a finite non-negative number")
    minimum_age_seconds = min_age_minutes * 60.0
    client = OpenDotaClient(
        args.api,
        max_requests=args.max_requests,
        window_seconds=DEFAULT_WINDOW_SECONDS,
        usage_path=Path(args.usage),
        monthly_limit=args.monthly_limit,
        request_limit=args.request_limit,
        rate_limit_state_path=getattr(args, "rate_limit_state", None),
    )
    matches_dir = Path(args.matches_dir)
    constants_dir = Path(args.constants_dir)
    manifest_path = Path(args.manifest)
    state_path = Path(args.state)
    matches_dir.mkdir(parents=True, exist_ok=True)
    cached_ids = cached_match_ids(matches_dir)
    if cached_ids and not args.refresh:
        print(f"Cached match files available: {len(cached_ids)}")
    pending_candidates = load_pending_candidates(
        state_path,
        args.source,
        args.reset_cursor,
    )
    pending_ready_ids: list[int] = []
    if args.refresh:
        pending_ready_ids = sorted(pending_candidates)
        pending_candidates = {}
    else:
        now = time.time()
        pending_ready_ids = sorted(
            match_id
            for match_id, ready_at in pending_candidates.items()
            if ready_at <= now
        )
        for match_id in pending_ready_ids:
            pending_candidates.pop(match_id, None)

    constants = fetch_constants(
        client,
        constants_dir,
        refresh=args.refresh_constants,
    )
    current_patch = resolve_current_patch(constants["patch"])
    game_modes = constants["game_mode"]
    lobby_types = constants["lobby_type"]
    # OpenDota's current ranked matchmaking rows use game_mode_all_draft
    # (22); game_mode_all_pick (1) is used by bot/public rows in the feed.
    ranked_game_mode = resolve_constant_id(game_modes, "game_mode_all_draft")
    ranked_lobby = resolve_constant_id(lobby_types, "lobby_type_ranked")

    print(
        f"Target patch {current_patch['name']} ({current_patch['id']}), "
        f"game_mode={ranked_game_mode}, lobby_type={ranked_lobby}"
    )

    accepted = 0
    pages = 0
    rejected: Counter[str] = Counter()
    cursor = load_cursor(state_path, args.source, args.reset_cursor)
    seen: set[int] = set()

    while accepted < args.limit and pages < args.max_pages:
        processing_pending = bool(pending_ready_ids)
        if processing_pending:
            candidate_ids = pending_ready_ids
            pending_ready_ids = []
            next_cursor = cursor
            deferred_candidates: list[tuple[int, float]] = []
        else:
            pages += 1
            try:
                (
                    candidate_ids,
                    next_cursor,
                    deferred_candidates,
                ) = candidate_page(
                    client,
                    args.source,
                    cursor,
                    ranked_lobby,
                    ranked_game_mode,
                    minimum_age_seconds,
                )
            except requests.RequestException as exc:
                raise RuntimeError(
                    f"Failed to fetch candidate page {pages}"
                ) from exc

        for match_id, ready_at in deferred_candidates:
            pending_candidates[match_id] = max(
                ready_at,
                pending_candidates.get(match_id, ready_at),
            )
        for match_id in candidate_ids:
            pending_candidates.pop(match_id, None)

        if not candidate_ids:
            if deferred_candidates:
                print(
                    f"Deferred {len(deferred_candidates)} fresh "
                    "candidate match(es)"
                )
            else:
                print("No more candidate matches were returned")
            if processing_pending:
                save_cursor(
                    state_path,
                    args.source,
                    cursor,
                    pending_candidates,
                )
                continue
            if next_cursor is None:
                save_cursor(
                    state_path,
                    args.source,
                    None,
                    pending_candidates,
                )
                break
            if cursor == next_cursor:
                raise RuntimeError(
                    "Candidate pagination cursor did not advance"
                )
            cursor = next_cursor
            save_cursor(
                state_path,
                args.source,
                cursor,
                pending_candidates,
            )
            continue

        page_ids: list[int] = []
        for match_id in candidate_ids:
            if match_id not in seen and match_id not in page_ids:
                page_ids.append(match_id)
        retry_cached_ids: set[int] = set()
        parse_request_ids: set[int] = set()
        request_ids: list[int] = []
        for match_id in page_ids:
            if args.refresh or match_id not in cached_ids:
                request_ids.append(match_id)
                continue
            retry_reason = cached_match_retry_reason(
                matches_dir / f"{match_id}.json",
                current_patch=int(current_patch["id"]),
                ranked_lobby=ranked_lobby,
                ranked_game_mode=ranked_game_mode,
            )
            if retry_reason is not None:
                request_ids.append(match_id)
                retry_cached_ids.add(match_id)
                if retry_reason == "not_parsed":
                    parse_request_ids.add(match_id)

        skipped_ids = len(page_ids) - len(request_ids)
        if skipped_ids:
            print(f"Skipped {skipped_ids} cached match(s)")
        if retry_cached_ids:
            print(
                f"Retrying {len(retry_cached_ids)} cached "
                "incomplete match(es)"
            )
        if parse_request_ids:
            print(
                f"Requesting OpenDota parsing for "
                f"{len(parse_request_ids)} unparsed match(es); "
                f"polling for up to {int(PARSE_MAX_WAIT_SECONDS)} seconds"
            )

        completed_ids = {
            match_id
            for match_id in page_ids
            if match_id not in request_ids
        }
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            for start in range(0, len(request_ids), args.workers):
                batch = request_ids[start : start + args.workers]
                futures = {
                    executor.submit(
                        fetch_match_detail,
                        client,
                        match_id,
                        matches_dir / f"{match_id}.json",
                        args.refresh or match_id in retry_cached_ids,
                        match_id in parse_request_ids,
                    ): match_id
                    for match_id in batch
                }
                for future in as_completed(futures):
                    match_id = futures[future]
                    completed_ids.add(match_id)
                    path = matches_dir / f"{match_id}.json"
                    fetched_at = datetime.now(timezone.utc).isoformat()
                    match, error = future.result()
                    if match is None:
                        rejected["fetch_error"] += 1
                        record = {
                            "match_id": match_id,
                            "accepted": False,
                            "reason": "fetch_error",
                            "source": args.source,
                            "error": error,
                            "fetched_at": fetched_at,
                        }
                        append_manifest(manifest_path, record)
                        print(f"{match_id}: fetch_error: {error}")
                        continue

                    if error is not None:
                        print(f"{match_id}: detail warning: {error}")
                    write_json(path, match)
                    cached_ids.add(match_id)
                    valid, reason = validate_match(
                        match,
                        current_patch=int(current_patch["id"]),
                        ranked_lobby=ranked_lobby,
                        ranked_game_mode=ranked_game_mode,
                    )
                    od_data = match.get("od_data")
                    record = {
                        "match_id": match_id,
                        "accepted": valid,
                        "reason": reason,
                        "source": args.source,
                        "patch": match.get("patch"),
                        "game_mode": match.get("game_mode"),
                        "lobby_type": match.get("lobby_type"),
                        "duration": match.get("duration"),
                        "has_parsed": (
                            od_data.get("has_parsed")
                            if isinstance(od_data, dict)
                            else None
                        ),
                        "has_gcdata": (
                            od_data.get("has_gcdata")
                            if isinstance(od_data, dict)
                            else None
                        ),
                        "fetched_at": fetched_at,
                    }
                    if error is not None:
                        record["error"] = error
                    append_manifest(manifest_path, record)

                    if valid:
                        accepted += 1
                        print(
                            f"{match_id}: accepted "
                            f"{match.get('duration', 0) // 60}m"
                        )
                    else:
                        rejected[reason] += 1
                        print(f"{match_id}: rejected: {reason}")

                if accepted >= args.limit:
                    break

        seen.update(completed_ids)
        if processing_pending:
            save_cursor(
                state_path,
                args.source,
                cursor,
                pending_candidates,
            )
            if accepted >= args.limit:
                break
            continue

        # Candidate pages are ordered newest to oldest. If the target was
        # reached partway through a page, resume below the last completed
        # candidate rather than jumping past the unprocessed tail. Cached
        # candidates count as completed without making a detail request.
        if accepted >= args.limit and len(completed_ids) < len(page_ids):
            completed_prefix = 0
            while (
                completed_prefix < len(page_ids)
                and page_ids[completed_prefix] in completed_ids
            ):
                completed_prefix += 1
            if completed_prefix == 0:
                raise RuntimeError(
                    "Candidate page completed out of order"
                )
            resume_cursor = page_ids[completed_prefix - 1]
        else:
            resume_cursor = next_cursor
        save_cursor(
            state_path,
            args.source,
            resume_cursor,
            pending_candidates,
        )
        if accepted >= args.limit or next_cursor is None:
            break
        if cursor == resume_cursor:
            raise RuntimeError("Candidate pagination cursor did not advance")
        cursor = resume_cursor

    print(f"Collected {accepted} accepted matches across {pages} page(s)")
    print(f"API attempts this run: {client.usage.run_requests}")
    if rejected:
        summary = ", ".join(
            f"{reason}={count}"
            for reason, count in sorted(rejected.items())
        )
        print(f"Rejected detail responses: {summary}")
    if accepted < args.limit:
        print(
            f"Warning: requested {args.limit} matches but only "
            f"{accepted} passed the filters"
        )
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect parsed current-patch ranked All Pick matches"
    )
    parser.add_argument(
        "limit",
        nargs="?",
        type=int,
        default=10,
        help="Number of accepted matches to collect",
    )
    parser.add_argument(
        "--source",
        choices=("parsed", "public"),
        default=DEFAULT_SOURCE,
        help=(
            "Candidate endpoint to page; public prefilters completed "
            "mode/lobby rows before detail requests"
        ),
    )
    parser.add_argument("--max-pages", type=int, default=20)
    parser.add_argument(
        "--min-age-minutes",
        type=float,
        default=DEFAULT_MIN_MATCH_AGE_MINUTES,
        help=(
            "Defer public matches until this many minutes after completion "
            "(default: 120; use 0 to disable)"
        ),
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Concurrent match-detail workers (default: 4)",
    )
    parser.add_argument(
        "--monthly-limit",
        type=int,
        default=DEFAULT_MONTHLY_LIMIT,
        help="Local monthly request guard (default: 50000)",
    )
    parser.add_argument(
        "--max-requests",
        type=int,
        default=DEFAULT_REQUEST_LIMIT,
        help="Maximum request attempts per 60-second window",
    )
    parser.add_argument(
        "--request-limit",
        type=int,
        default=None,
        help="Maximum API attempts allowed for this run",
    )
    parser.add_argument("--usage", default=str(DEFAULT_USAGE))
    parser.add_argument(
        "--rate-limit-state",
        default=None,
        help=(
            "Shared rolling rate-limit state file "
            "(defaults beside the usage ledger)"
        ),
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Refetch existing match files instead of using the local cache",
    )
    parser.add_argument("--refresh-constants", action="store_true")
    parser.add_argument("--state", default=str(DEFAULT_STATE))
    parser.add_argument("--reset-cursor", action="store_true")
    parser.add_argument("--api", default=API)
    parser.add_argument("--matches-dir", default=str(DEFAULT_MATCHES_DIR))
    parser.add_argument("--constants-dir", default=str(DEFAULT_CONSTANTS_DIR))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(collect(parse_args()))
