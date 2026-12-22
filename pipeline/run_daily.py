"""One command: pull more matches -> rebuild the model and results -> regenerate the site.

    python pipeline/run_daily.py                 # the daily job (free tier, ~1,000 matches)
    python pipeline/run_daily.py --no-pull       # rebuild + regenerate only
    python pipeline/run_daily.py --pull-only     # just collect
    python pipeline/run_daily.py --keyed --budget 3000   # use the API key, capped (≈ $0.30)
    python pipeline/run_daily.py --dry-run       # print the plan; no network, no files written

Defaults come from pipeline/schedule.json. Each run writes a log to
data/logs/pipeline-YYYY-MM-DD.log and a summary line to data/logs/runs.jsonl.
A lock file stops two runs overlapping. Nothing here deploys the site.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
PY = sys.executable
LOGS = DATA_DIR / "logs"
LOCK = DATA_DIR / "pipeline.lock"
CONFIG = json.loads((ROOT / "pipeline" / "schedule.json").read_text(encoding="utf-8"))


def accepted_count() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from collect_matches import accepted_ids  # noqa: PLC0415
    from match_filters import min_avg_rank_tier  # noqa: PLC0415
    return len(accepted_ids(DATA_DIR / "match_manifest.jsonl", min_avg_rank_tier()))


def pid_alive(pid: int) -> bool:
    """True unless the process is certainly gone. Only asks: nothing is signalled or stopped."""
    if os.name == "nt":  # os.kill(pid, 0) is not a probe on Windows
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() != 87  # invalid parameter: no such process
        code = wintypes.DWORD()
        try:
            return not k32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value == 259
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def lock_is_held() -> bool:
    """Whether another run owns LOCK. Without a readable process id, it does for 12 h."""
    if not LOCK.exists():
        return False
    try:
        pid = int(LOCK.read_text().strip())
    except ValueError:
        pid = 0
    if not 0 < pid < 2**31:
        if time.time() - LOCK.stat().st_mtime >= 12 * 3600:
            return False
        print(f"Another run holds {LOCK} (started under 12 h ago). Not starting.")
        return True
    if pid_alive(pid):
        print(f"Another run (process {pid}) holds {LOCK}. Not starting.")
        return True
    print(f"Process {pid} is no longer running; taking over {LOCK}.")
    return False


def run(step: str, args: list[str], log) -> None:
    started = time.time()
    log.write(f"\n=== {datetime.now():%H:%M:%S} {step}: {' '.join(args)}\n")
    log.flush()
    print(f"[{datetime.now():%H:%M:%S}] {step}...", flush=True)
    code = subprocess.call([PY, "-u", *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    took = (time.time() - started) / 60
    log.write(f"=== {step} finished with code {code} in {took:.1f} min\n")
    log.flush()
    if code != 0:
        raise RuntimeError(f"{step} failed (exit {code}); see the log")


def pull_args(args: argparse.Namespace, target: int) -> list[str]:
    """The collect_matches.py command for this run (free tier unless --keyed)."""
    pull = ["src/collect_matches.py", str(target), "--add", str(args.add), "--fresh-start",
            "--min-start-age-hours", str(CONFIG["min_start_age_hours"])]
    if args.keyed:
        pull += ["--budget", str(args.budget), "--per-minute", "600", "--workers", "16"]
    else:
        pull += ["--free-tier"] + (["--budget", str(args.budget)] if args.budget else [])
    return pull


def rebuild_steps() -> list[tuple[str, list[str]]]:
    """Every step after the pull, in order. The last one writes site/dist."""
    split = CONFIG["split_plan"]
    return [
        ("snapshots", ["src/build_snapshots.py"]),
        ("train", ["src/train_model.py", "--split-plan", split]),
        ("audit model", ["src/audit_model.py", "--split-plan", split]),
        ("extract items", ["src/extract_item_actions.py", "--split-plan", split]),
        ("train item-blind", ["src/train_model.py", "--action-blind", "--split-plan", split]),
        ("cross-fit", ["src/crossfit_wpa.py"]),
        ("aggregate", ["src/aggregate_wpa.py"]),
        ("audit items", ["src/audit_wpa.py"]),
        ("export site data", ["web/scripts/export_data.py"]),
        ("build site", ["site/build_site.py"]),
    ]


def dry_run(args: argparse.Namespace) -> int:
    """Print what a real run would do. Reads the local manifest if there is one;
    makes no API calls and writes no files, so it works offline."""
    before = accepted_count()
    target = CONFIG["target_matches"]
    print(f"Dry run. Matches now: {before:,} (target {target:,}).")
    if not args.no_pull and before < target:
        print("  pull: " + " ".join(pull_args(args, target)))
    else:
        print("  pull: skipped")
    if not args.pull_only:
        gate = "always" if (args.force_build or args.no_pull) else             f"only if {CONFIG['min_new_to_rebuild']}+ new matches arrive"
        print(f"  rebuild ({gate}):")
        for step, cmd in rebuild_steps():
            print(f"    {step}: " + " ".join(cmd))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-pull", action="store_true", help="skip collecting, just rebuild")
    ap.add_argument("--pull-only", action="store_true", help="collect, don't rebuild")
    ap.add_argument("--keyed", action="store_true", help="use OPENDOTA_API_KEY (costs money; needs --budget)")
    ap.add_argument("--budget", type=int, default=None, help="max OpenDota calls this run")
    ap.add_argument("--add", type=int, default=CONFIG["matches_per_run"], help="new matches to collect this run")
    ap.add_argument("--force-build", action="store_true", help="rebuild even if few new matches arrived")
    ap.add_argument("--dry-run", action="store_true", help="print the plan only (offline, writes nothing)")
    args = ap.parse_args(argv)
    if args.keyed and not args.budget:
        ap.error("--keyed needs --budget so spend is always capped")
    if args.dry_run:
        return dry_run(args)

    LOGS.mkdir(parents=True, exist_ok=True)
    if lock_is_held():
        return 1
    LOCK.write_text(str(os.getpid()))
    summary = {"started": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": False}
    log_path = LOGS / f"pipeline-{datetime.now():%Y-%m-%d}.log"
    try:
        with log_path.open("a", encoding="utf-8") as log:
            before = accepted_count()
            summary["matches_before"] = before
            target = CONFIG["target_matches"]
            if not args.no_pull and before < target:
                run("pull", pull_args(args, target), log)
            elif not args.no_pull:
                summary["note"] = (f"Nothing pulled: {before:,} matches is already at the target of "
                                   f"{target:,}. --no-pull or --force-build rebuilds.")
                print(summary["note"])
            after = accepted_count()
            summary["matches_after"] = after
            print(f"Matches: {before:,} -> {after:,} (target {target:,})")

            new = after - before
            if args.pull_only:
                summary["ok"] = True
                return 0
            if new < CONFIG["min_new_to_rebuild"] and not args.force_build and not args.no_pull:
                if "note" not in summary:
                    print(f"Only {new} new matches; skipping the rebuild (use --force-build to override).")
                summary["ok"], summary["rebuilt"] = True, False
                return 0

            for step, cmd in rebuild_steps():
                run(step, cmd, log)
            audit = json.loads((DATA_DIR / "wpa" / "audit.json").read_text())
            summary.update(rebuilt=True, audit_passed=bool(audit.get("passes")))
            if not audit.get("passes"):
                raise RuntimeError("item audit FAILED (data/wpa/audit.json); site/dist was built "
                                   "from this data, do not deploy it")
            summary["ok"] = True
            print(f"Done. Site in site/dist (item audit passed). Log: {log_path}")
            return 0
    except RuntimeError as exc:
        summary["error"] = str(exc)
        print(f"Stopped: {exc}. Log: {log_path}")
        return 1
    finally:
        summary["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with (LOGS / "runs.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(summary) + "\n")
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
