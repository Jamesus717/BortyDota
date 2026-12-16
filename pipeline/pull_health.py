"""Is the collector alive? For a timer on the Pi (deploy/pi/dotawpa-health.timer).

    python pipeline/pull_health.py                # prints one line, exit 0 = healthy, 1 = not
    python pipeline/pull_health.py --max-age 150  # minutes before the status counts as stale

pull_until rewrites data/logs/pull_status.json every minute while collecting and before each
wait (default 60 min), so a status older than --max-age minutes means it is stuck or dead.
If NTFY_TOPIC is set (in the .env or the environment), a stale status also sends a phone
notification through ntfy.sh (free, no account). Only the counts are sent, nothing personal.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
STATUS = DATA_DIR / "logs" / "pull_status.json"


def check(status_path: Path, max_age_minutes: float, now: datetime | None = None) -> tuple[bool, str]:
    if not status_path.exists():
        return False, "no pull_status.json yet (collector never ran?)"
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
        updated = datetime.fromisoformat(status["updated"])
    except (ValueError, KeyError):
        return False, "pull_status.json unreadable"
    age = ((now or datetime.now()) - updated).total_seconds() / 60
    summary = (f"{status.get('state')} | {status.get('accepted', 0):,} matches | "
               f"status {age:.0f} min old")
    if status.get("state") == "cap_reached":
        return False, "paid cap reached (should never happen on the Pi: it runs free only) | " + summary
    return age <= max_age_minutes, summary


def notify(topic: str, text: str) -> None:
    import requests  # noqa: PLC0415
    requests.post(f"https://ntfy.sh/{topic}", data=text.encode("utf-8"),
                  headers={"Title": "Dota WPA collector"}, timeout=20)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max-age", type=float, default=150, help="minutes (default 150)")
    ap.add_argument("--status", type=Path, default=STATUS)
    ap.add_argument("--env-file", type=Path, default=ROOT / ".env")
    args = ap.parse_args()
    ok, summary = check(args.status, args.max_age)
    print(("OK   " if ok else "STALE ") + summary, flush=True)
    if not ok:
        topic = os.getenv("NTFY_TOPIC")
        if not topic and args.env_file.exists():
            for line in args.env_file.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("NTFY_TOPIC="):
                    topic = line.split("=", 1)[1].strip().strip('"').strip("'")
        if topic:
            try:
                notify(topic, "Collector looks stuck: " + summary)
            except Exception as exc:  # noqa: BLE001 - a failed alert must not crash the timer
                print(f"ntfy failed: {exc}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
