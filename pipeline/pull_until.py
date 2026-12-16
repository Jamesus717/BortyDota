"""Keep the free pull going until the target, across daily limits and restarts.

    python pipeline/pull_until.py 20000                 # foreground
    pipeline/start_pull.ps1                             # detached, survives closing Claude

Runs collect_matches.py --free-tier --stratz --stratz-only --min-start-age-hours 24
over and over. Each run stops when a free allowance runs low (STRATZ 15,000/day,
OpenDota 3,000/day) or candidates run out; this waits an hour and tries again.
Nothing here uses the OpenDota key, so nothing is spent.

--hybrid (paid, needs Borty's OK): drops --free-tier and --stratz-only, so
STRATZ still gives details first but OpenDota with OPENDOTA_API_KEY fetches
the games STRATZ hasn't parsed. --max-paid-calls is a hard cap on OpenDota
calls for the whole hybrid pull (counted from data/api_usage.json against a
baseline saved in data/logs/hybrid_baseline.json on the first hybrid run), so
restarts never reset it. 1 call = $0.0001 (60,000 = $6).

--paid-daily-cap N (paid, Borty's OK 2026-12-10: max ~GBP 2/day, focus games only): with
--focus-hero and OPENDOTA_API_KEY set, runs use the key for up to N OpenDota calls per UTC day
(counted in data/logs/opendota_paid/<date>.json, which survives restarts). Each run stops at
UTC midnight so the next day starts a fresh count. Without the key, or once the day's N are
spent, runs are free as before. 25,000 calls = $2.50.

Progress: data/logs/pull.log (collector output) and data/logs/pull_status.json
(one line summary, rewritten after every run). A lock file (data/pull.lock)
stops two copies running at once. The collector saves its place in
data/collect_state.json, so after a restart the same command carries on.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
LOGS = DATA_DIR / "logs"
LOCK = DATA_DIR / "pull.lock"
STATUS = LOGS / "pull_status.json"
WAIT_SECONDS = 3600
USAGE = DATA_DIR / "api_usage.json"
BASELINE = LOGS / "hybrid_baseline.json"
DOLLARS_PER_CALL = 0.0001
PAID_DIR = LOGS / "opendota_paid"   # one usage ledger per UTC day for --paid-daily-cap
PAID_MIN_LEFT = 50                  # fewer calls than this left today: run free instead


def usage_requests() -> int:
    try:
        return int(json.loads(USAGE.read_text(encoding="utf-8")).get("requests", 0))
    except (OSError, ValueError):
        return 0


def paid_calls_so_far() -> int:
    """OpenDota calls since the hybrid pull first started (survives restarts and month change)."""
    if not BASELINE.exists():
        BASELINE.write_text(json.dumps({"started": datetime.now().isoformat(timespec="seconds"),
                                        "month": _usage_month(), "requests": usage_requests(), "carried": 0}),
                            encoding="utf-8")
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    if base.get("month") != _usage_month():  # monthly ledger reset: carry what was spent
        base = {**base, "carried": base.get("carried", 0) + max(0, base.get("last_seen", 0) - base["requests"]),
                "month": _usage_month(), "requests": 0}
    base["last_seen"] = usage_requests()
    BASELINE.write_text(json.dumps(base), encoding="utf-8")
    return base.get("carried", 0) + max(0, base["last_seen"] - base["requests"])


def _usage_month() -> str:
    try:
        return str(json.loads(USAGE.read_text(encoding="utf-8")).get("month"))
    except (OSError, ValueError):
        return ""


def paid_ledger(now: float | None = None) -> Path:
    """Today's (UTC) paid-call count: the collector adds each keyed call to it, under a lock."""
    day = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).date().isoformat()
    return PAID_DIR / f"{day}.json"


def paid_spent_today(now: float | None = None) -> int:
    path = paid_ledger(now)
    if not path.exists():
        return 0
    try:
        return int(json.loads(path.read_text(encoding="utf-8")).get("requests", 0))
    except (OSError, ValueError, AttributeError):
        return 10**9  # unreadable: count the day as spent (fail closed: free runs)


def next_utc_midnight(now: float | None = None) -> int:
    t = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc)
    return int(datetime(t.year, t.month, t.day, tzinfo=timezone.utc).timestamp()) + 86400


def paid_plan(args, now: float | None = None) -> dict | None:
    """--paid-daily-cap: this run's paid allowance, or None when the run is free (no cap set,
    no key, or today's calls spent)."""
    cap = getattr(args, "paid_daily_cap", None)
    if not cap or getattr(args, "focus_hero", None) is None or not os.getenv("OPENDOTA_API_KEY"):
        return None
    left = cap - paid_spent_today(now)
    if left < PAID_MIN_LEFT:
        return None
    ledger = paid_ledger(now)
    return {"left": left, "usage": str(ledger.with_name(ledger.stem + ".usage.json")),
            "until": next_utc_midnight(now)}


CONTINUOUS_CHUNK = 10_000   # continuous: each collector run aims this many past the current count
MAX_LOG_BYTES = 50_000_000  # rotate pull.log past this (a 24/7 Pi would fill its disk otherwise)


def collector_args(args, budget_left: int | None, target: int | None = None,
                   paid: dict | None = None) -> list[str]:
    cmd = ["src/collect_matches.py", str(target or args.target), "--stratz",
           "--min-start-age-hours", str(args.min_start_age_hours)]
    if getattr(args, "continuous", False):
        cmd += ["--auto-patch"]
    if getattr(args, "paid_daily_cap", None) and getattr(args, "focus_hero", None) is not None:
        cmd += ["--until", str(paid["until"] if paid else next_utc_midnight())]  # new day: recount
    if paid:  # keyed focus run: the collector checks every keyed call against today's count
        cmd += ["--per-minute", str(args.paid_per_minute), "--paid-daily-cap", str(args.paid_daily_cap),
                "--paid-dir", str(PAID_DIR), "--usage", paid["usage"]]
    elif args.hybrid:
        cmd += ["--per-minute", str(args.per_minute), "--budget", str(budget_left)]
    else:  # free: the collector drops OPENDOTA_API_KEY, so nothing is ever spent
        cmd += ["--free-tier"] + ([] if getattr(args, "opendota_fallback", False) else ["--stratz-only"])
        if getattr(args, "opendota_fallback", False) and getattr(args, "opendota_first", None) is not None:
            cmd += ["--opendota-first", str(args.opendota_first)]
    if getattr(args, "spread_per_hour", 0) and getattr(args, "focus_hero", None) is None:
        cmd += ["--spread-per-hour", str(args.spread_per_hour)]
    if getattr(args, "focus_hero", None) is not None:
        cmd += ["--focus-hero", str(args.focus_hero)]
        if getattr(args, "focus_since", None):
            cmd += ["--focus-since", str(args.focus_since)]
    if getattr(args, "stratz_reserve", None) is not None:
        cmd += ["--stratz-reserve", str(args.stratz_reserve)]
    return cmd


def accepted() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from collect_matches import accepted_ids  # noqa: PLC0415
    from match_filters import min_avg_rank_tier  # noqa: PLC0415
    return len(accepted_ids(DATA_DIR / "match_manifest.jsonl", min_avg_rank_tier()))


def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def load_env_file(path: Path) -> list[str]:
    """Put KEY=VALUE lines from another checkout's .env into os.environ (values
    already set win). Returns the key names only, so nothing secret is printed."""
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        os.environ.setdefault(key, value.strip().strip('"').strip("'"))
        names.append(key)
    return names


def write_status(**fields) -> None:
    STATUS.write_text(json.dumps({"updated": datetime.now().isoformat(timespec="seconds"), **fields},
                                 indent=1), encoding="utf-8")


def last_progress(log_path: Path, tail_bytes: int = 16384) -> str | None:
    """The collector's latest PROGRESS or wait line, read from the end of the log."""
    if not log_path.exists():
        return None
    with log_path.open("rb") as fh:
        fh.seek(max(0, log_path.stat().st_size - tail_bytes))
        lines = fh.read().decode("utf-8", "replace").splitlines()
    for line in reversed(lines):
        if line.startswith("PROGRESS") or "waiting" in line:
            return line.strip()
    return None


def rotate_log(log_path: Path, max_bytes: int = MAX_LOG_BYTES) -> bool:
    """Keep one old copy (pull.log.1) once the log passes max_bytes."""
    if log_path.exists() and log_path.stat().st_size > max_bytes:
        log_path.replace(log_path.with_name(log_path.name + ".1"))
        return True
    return False


def run_collector(cmd: list[str], log_path: Path, status: dict, every: float = 60) -> int:
    """Run one collector pass, refreshing pull_status.json every `every` seconds
    with the latest progress line, so a long run never shows a stale status.
    New progress lines are also printed, so `journalctl -u dotawpa-collector` shows them."""
    rotate_log(log_path)
    shown = None
    with log_path.open("a", encoding="utf-8") as log:
        target = status["target"]  # "continuous" on the Pi: a word, not a number
        aim = f"/{target:,}" if isinstance(target, int) else f" ({target})"
        log.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} run: {status['accepted']:,}{aim}\n")
        log.flush()
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        while True:
            try:
                return proc.wait(timeout=every)
            except subprocess.TimeoutExpired:
                line = last_progress(log_path)
                count = re.match(r"PROGRESS (\d+)/", line or "")
                if count:  # the run's own count, so the status isn't stuck at the run start's
                    status["accepted"] = int(count.group(1))
                write_status(**status, last_line=line)
                if line and line != shown:
                    print(line, flush=True)
                    shown = line


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("target", type=int, nargs="?", default=20000)
    ap.add_argument("--min-start-age-hours", type=float, default=24)
    ap.add_argument("--wait-minutes", type=float, default=WAIT_SECONDS / 60,
                    help="pause between runs when a free limit or the candidates run out (default 60)")
    ap.add_argument("--env-file", type=Path, default=None,
                    help="read STRATZ_TOKEN etc. from this .env (e.g. the main checkout's) instead of "
                         "copying keys into a worktree")
    ap.add_argument("--once", action="store_true", help="one collector run, then stop (test pulls)")
    ap.add_argument("--hybrid", action="store_true",
                    help="PAID: OpenDota key fetches games STRATZ hasn't parsed. Needs --max-paid-calls")
    ap.add_argument("--max-paid-calls", type=int, default=None,
                    help="hard cap on OpenDota calls for the whole hybrid pull (60000 = $6)")
    ap.add_argument("--per-minute", type=int, default=150, help="hybrid: OpenDota calls per minute")
    ap.add_argument("--spread-per-hour", type=float, default=0,
                    help="spread the pull across the whole patch, newer hours weighted more "
                         "(candidates from the newest hour; older hours get down to 40%% of it)")
    ap.add_argument("--continuous", action="store_true",
                    help="24/7 collector (Pi): never stop at a target, keep collecting the current patch "
                         "and move to a new numbered patch on its own (--auto-patch). Free only")
    ap.add_argument("--opendota-fallback", action="store_true",
                    help="free: OpenDota's free daily calls fetch games STRATZ hasn't parsed and carry on "
                         "after STRATZ's daily quota (about +2k matches/day, still $0)")
    ap.add_argument("--opendota-first", type=int, default=None, metavar="RESERVE",
                    help="with --opendota-fallback: spend OpenDota's free calls from the start of the day "
                         "(half the new games) until RESERVE are left for finding games; OpenDota games "
                         "are the only ones with the 7.42 new items' buys")
    ap.add_argument("--focus-hero", type=int, default=None, metavar="HERO_ID",
                    help="collect only games with this hero (collect_matches.py --focus-hero)")
    ap.add_argument("--focus-since", default=None, help="focus: games started from this time (ISO)")
    ap.add_argument("--stratz-reserve", type=int, default=None,
                    help="STRATZ calls left unspent each day for the site's /me/ relay (default 300)")
    ap.add_argument("--paid-daily-cap", type=int, default=None, metavar="CALLS",
                    help="PAID, focus only: with OPENDOTA_API_KEY, up to CALLS keyed OpenDota calls per UTC "
                         "day (25000 = $2.50/day); free once they're spent or without the key")
    ap.add_argument("--paid-per-minute", type=int, default=120,
                    help="--paid-daily-cap: OpenDota calls per minute on the key (it allows 3000)")
    args = ap.parse_args()
    if args.paid_daily_cap is not None and args.focus_hero is None:
        ap.error("--paid-daily-cap is only for focus games: it needs --focus-hero")
    if args.paid_daily_cap is not None and args.hybrid:
        ap.error("--paid-daily-cap and --hybrid are two different spend modes: pick one")
    if args.hybrid and not args.max_paid_calls:
        ap.error("--hybrid needs --max-paid-calls (the spend cap)")
    if args.continuous and args.hybrid:
        ap.error("--continuous is free only: it can't be combined with --hybrid")
    if args.env_file:
        print(f"Loaded {', '.join(load_env_file(args.env_file)) or 'nothing'} from {args.env_file}")

    LOGS.mkdir(parents=True, exist_ok=True)
    if LOCK.exists():
        try:
            other = int(LOCK.read_text().strip())
        except ValueError:
            other = -1
        if other > 0 and other != os.getpid() and pid_alive(other):
            print(f"Pull already running (pid {other}). Not starting another.")
            return 1
    LOCK.write_text(str(os.getpid()))
    log_path = LOGS / "pull.log"
    if args.paid_daily_cap is not None:
        print(f"Paid focus calls: up to {args.paid_daily_cap:,}/day "
              f"(${args.paid_daily_cap * DOLLARS_PER_CALL:.2f}); "
              + ("key found" if os.getenv("OPENDOTA_API_KEY") else "no OPENDOTA_API_KEY yet, so free"),
              flush=True)
    try:
        while True:
            have = accepted()
            run_target = have + CONTINUOUS_CHUNK if args.continuous else args.target
            if not args.continuous and have >= args.target:
                write_status(state="done", accepted=have, target=args.target)
                print(f"Target reached: {have:,} matches.")
                return 0
            budget_left = None
            if args.hybrid:
                spent = paid_calls_so_far()
                budget_left = args.max_paid_calls - spent
                if budget_left <= 50:
                    write_status(state="cap_reached", accepted=have, target=args.target, paid_calls=spent,
                                 dollars=round(spent * DOLLARS_PER_CALL, 2))
                    print(f"Paid-call cap reached: {spent:,} calls (${spent * DOLLARS_PER_CALL:.2f}).")
                    return 0
            status = dict(state="pulling", accepted=have, target="continuous" if args.continuous else args.target,
                          **({"paid_calls": args.max_paid_calls - budget_left,
                              "dollars": round((args.max_paid_calls - budget_left) * DOLLARS_PER_CALL, 2),
                              "cap_calls": args.max_paid_calls} if args.hybrid else {}))
            paid = paid_plan(args)
            if args.paid_daily_cap is not None:
                spent_today = paid_spent_today()
                status.update(paid_calls_today=spent_today, paid_dollars_today=round(spent_today * DOLLARS_PER_CALL, 2),
                              paid_cap_calls=args.paid_daily_cap, paid_this_run=bool(paid))
            write_status(**status)
            if paid:
                PAID_DIR.mkdir(parents=True, exist_ok=True)
            run_collector([sys.executable, "-u", *collector_args(args, budget_left, run_target, paid)],
                          log_path, status)
            after = accepted()
            print(f"{datetime.now():%Y-%m-%d %H:%M} run finished: +{after - have:,} matches "
                  f"({after:,} total)", flush=True)
            if args.once:
                write_status(state="stopped", accepted=after, target=args.target, gained_last_run=after - have)
                return 0
            if after >= run_target:
                continue
            write_status(state="waiting", accepted=after, target=status["target"], gained_last_run=after - have,
                         next_try=datetime.fromtimestamp(time.time() + args.wait_minutes * 60)
                         .isoformat(timespec="seconds"))
            time.sleep(args.wait_minutes * 60)
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
