"""Copy the Pi's hero-focus count into the site: web/public/stats/new_hero.json.

The Pi collector writes data/logs/focus_status.json (see collect_matches.py --focus-hero).
Syncthing mirrors it to the PC (data_742a/logs/focus_status.json). This script turns it into
the small file the site reads, {"hero_id": 150, "games": n, "updated": "<ISO time>"}.

The site is static, so the number only changes once the file is on BortyBranch and Cloudflare
deploys it. With --commit the script commits the file and pushes it to BortyBranch. It only
does this when the checkout is on BortyBranch and the count has changed. Run it every few hours
from a scheduler.

    python pipeline/publish_new_hero.py --status $DATA_DIR/data_742a/logs/focus_status.json --commit
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "public" / "stats" / "new_hero.json"
BRANCH = "BortyBranch"


def site_payload(status: dict) -> dict:
    """The site's shape. Raises ValueError when the status file isn't a focus count."""
    hero, games = status.get("hero_id"), status.get("games")
    if not isinstance(hero, int) or not isinstance(games, int) or games < 0:
        raise ValueError("status file has no hero_id/games count")
    return {"hero_id": hero, "games": games, "updated": status.get("updated")}


def write_if_changed(payload: dict, out: Path = OUT) -> bool:
    """Write the file; False (and no write) when hero and count are unchanged."""
    try:
        old = json.loads(out.read_text(encoding="utf-8"))
        if old.get("hero_id") == payload["hero_id"] and old.get("games") == payload["games"]:
            return False
    except (OSError, ValueError):
        pass
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    return True


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def sync_branch() -> None:
    """Before writing: be on BortyBranch and up to date, so the pull can't trip on our file."""
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != BRANCH:
        raise RuntimeError(f"checkout is on {branch}, not {BRANCH}")
    git("pull", "--ff-only", "origin", BRANCH)


def commit_and_push(out: Path, games: int) -> None:
    git("add", str(out))
    git("commit", "-m", f"Site: new hero count {games} games", "--", str(out))
    git("push", "origin", BRANCH)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--status", required=True, help="focus_status.json from the Pi (synced copy)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--commit", action="store_true", help=f"commit and push to {BRANCH} if changed")
    args = ap.parse_args(argv)
    try:
        payload = site_payload(json.loads(Path(args.status).read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        print(f"No count to publish: {exc}")
        return 0
    out = Path(args.out)
    try:
        if args.commit:
            sync_branch()
        if not write_if_changed(payload, out):
            print(f"Unchanged: hero {payload['hero_id']}, {payload['games']} games")
            return 0
        print(f"Wrote {out}: hero {payload['hero_id']}, {payload['games']} games")
        if args.commit:
            commit_and_push(out, payload["games"])
            print(f"Pushed to {BRANCH}")
    except subprocess.CalledProcessError as exc:
        print(f"git failed: {' '.join(exc.cmd[3:])}: {(exc.stderr or '').strip()}")
        return 1
    except RuntimeError as exc:
        print(f"Not committing: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
