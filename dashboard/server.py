"""Local dashboard for the DotaWPA pipeline.

Runs the original prototype's pipeline scripts (unchanged) as subprocesses and serves their
outputs to a browser UI with charts. Standard library only.

    python dashboard/server.py            # http://127.0.0.1:8050
    python dashboard/server.py --port 9000

Binds to 127.0.0.1 only. The OpenDota key is never handled here: the pull
step reads it from .env exactly as it does from the command line.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
SRC = ROOT / "src"
DATA = DATA_DIR
STATIC = Path(__file__).resolve().parent / "static"

# Output files the UI may read, by short name. Nothing outside this list is served.
JSON_FILES = {
    "metrics": DATA / "model" / "metrics.json",
    "model_audit": DATA / "model" / "audit.json",
    "wpa_metrics": DATA / "model" / "wpa_metrics.json",
    "crossfit_metrics": DATA / "model" / "crossfit_metrics.json",
    "results": DATA / "wpa" / "results.json",
    "action_diagnostics": DATA / "wpa" / "diagnostics.json",
    "scoring_diagnostics": DATA / "wpa" / "scoring_diagnostics.json",
    "aggregation_diagnostics": DATA / "wpa" / "aggregation_diagnostics.json",
    "wpa_audit": DATA / "wpa" / "audit.json",
    "api_usage": DATA / "api_usage.json",
}
ARTIFACTS = {
    "matches": DATA / "matches",
    "snapshots": DATA / "snapshots.csv",
    "model": DATA / "model" / "win_probability.joblib",
    "model_audit": DATA / "model" / "audit.json",
    "actions": DATA / "wpa" / "actions.csv",
    "wpa_model": DATA / "model" / "wpa_win_probability.joblib",
    "scored": DATA / "wpa" / "scored_actions.csv",
    "crossfit": DATA / "model" / "crossfit_metrics.json",
    "results": DATA / "wpa" / "results.json",
    "wpa_audit": DATA / "wpa" / "audit.json",
}


def _int(params: dict, name: str, default: int, lo: int, hi: int) -> str:
    """Validated integer option, returned as a CLI string."""
    try:
        value = int(params.get(name, default))
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number") from None
    if not lo <= value <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return str(value)


def _choice(params: dict, name: str, default: str, options: tuple[str, ...]) -> str:
    value = str(params.get(name, default))
    if value not in options:
        raise ValueError(f"{name} must be one of {', '.join(options)}")
    return value


# Each step maps validated UI options to the exact CLI the README documents.
STEPS = {
    "pull": lambda p: ["collect_matches.py", _int(p, "matches", 5000, 1, 100_000),
                       "--min-rank", _int(p, "min_rank", 62, 10, 80),
                       "--per-minute", _int(p, "per_minute", 60, 1, 3000),
                       "--workers", _int(p, "workers", 4, 1, 32),
                       "--min-age-minutes", _int(p, "min_age", 120, 0, 10_000)]
                      + (["--budget", _int(p, "budget", 0, 1, 1_000_000)] if p.get("budget") else []),
    "snapshots": lambda p: ["build_snapshots.py"],
    "train": lambda p: ["train_model.py", "--trees", _int(p, "trees", 300, 10, 5000)],
    "audit_model": lambda p: ["audit_model.py",
                              "--shuffle-repeats", _int(p, "shuffle_repeats", 3, 1, 50)],
    "extract": lambda p: ["extract_item_actions.py"],
    "train_wpa": lambda p: ["train_model.py", "--action-blind",
                            "--trees", _int(p, "trees", 300, 10, 5000)],
    "crossfit": lambda p: ["crossfit_wpa.py", "--folds", _int(p, "folds", 5, 2, 20),
                           "--trees", _int(p, "trees", 300, 10, 5000)],
    "score": lambda p: ["score_wpa.py",
                        "--split", _choice(p, "split", "test", ("test", "calibration", "train", "all"))],
    "aggregate": lambda p: ["aggregate_wpa.py",
                            "--min-actions", _int(p, "min_actions", 100, 1, 100_000),
                            "--bootstrap-repetitions", _int(p, "bootstrap", 500, 10, 10_000)],
    "audit_wpa": lambda p: ["audit_wpa.py",
                            "--shuffle-repetitions", _int(p, "shuffle_repetitions", 100, 1, 1000)],
}
# Steps that read the frozen train/test split; --split-plan is passed to them.
SPLIT_STEPS = {"train", "audit_model", "extract", "train_wpa"}
SPLIT_PLAN: str | None = None

SEQUENCES = {
    "model_all": ["snapshots", "train", "audit_model"],
    "wpa_all": ["extract", "train_wpa", "crossfit", "aggregate", "audit_wpa"],
}


class Job:
    """One pipeline run at a time; its output is kept for the UI to poll."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.id = 0
        self.steps: list[str] = []
        self.current: str | None = None
        self.lines: list[str] = []
        self.dropped = 0  # lines trimmed off the front
        self.status = "idle"  # idle | running | done | failed | stopped
        self.progress: int | None = None
        self.started = self.finished = None
        self.process: subprocess.Popen | None = None

    def start(self, steps: list[str], params: dict) -> int:
        commands = [(name, STEPS[name](params)) for name in steps]  # validate first
        if SPLIT_PLAN:
            commands = [(n, a + ["--split-plan", SPLIT_PLAN] if n in SPLIT_STEPS else a)
                        for n, a in commands]
        with self.lock:
            if self.status == "running":
                raise RuntimeError("A step is already running")
            job_id = self.id + 1
            self.reset()
            self.id, self.steps, self.status = job_id, steps, "running"
            self.started = time.time()
        threading.Thread(target=self._run, args=(commands,), daemon=True).start()
        return job_id

    def _run(self, commands: list[tuple[str, list[str]]]) -> None:
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        for name, argv in commands:
            with self.lock:
                if self.status != "running":
                    break
                self.current, self.progress = name, None
                self.lines.append(f"$ python src/{' '.join(argv)}")
            proc = subprocess.Popen(
                [sys.executable, str(SRC / argv[0]), *argv[1:]], cwd=ROOT, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace")
            with self.lock:
                self.process = proc
            for line in proc.stdout:
                line = line.rstrip()
                match = re.search(r"TRAIN_PROGRESS\s+(\d+)", line)
                pulled = re.search(r"^PROGRESS (\d+)/(\d+)", line)
                with self.lock:
                    if match:
                        self.progress = int(match.group(1))
                    elif pulled:
                        self.progress = min(100, 100 * int(pulled.group(1)) // max(1, int(pulled.group(2))))
                    self.lines.append(line)
                    extra = max(0, len(self.lines) - 4000)  # keep memory bounded on long pulls
                    del self.lines[:extra]
                    self.dropped += extra
            code = proc.wait()
            with self.lock:
                if self.status == "stopped":
                    break
                if code != 0:
                    self.status = "failed"
                    self.lines.append(f"Step '{name}' exited with code {code}")
                    break
        with self.lock:
            if self.status == "running":
                self.status = "done"
            self.finished, self.process, self.current = time.time(), None, None

    def stop(self) -> None:
        with self.lock:
            if self.process and self.status == "running":
                self.status = "stopped"
                self.lines.append("Stopped by user")
                self.process.terminate()

    def snapshot(self, since: int) -> dict:
        with self.lock:
            return {"id": self.id, "steps": self.steps, "current": self.current,
                    "status": self.status, "progress": self.progress,
                    "started": self.started, "finished": self.finished,
                    "line_count": self.dropped + len(self.lines),
                    "lines": self.lines[max(0, since - self.dropped):]}


JOB = Job()


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def overview() -> dict:
    """Counts and file status for the Pipeline tab. Cheap: no big file reads."""
    artifacts = {}
    for name, path in ARTIFACTS.items():
        if path.is_dir():
            files = list(path.glob("*.json"))
            artifacts[name] = {"exists": bool(files), "count": len(files),
                               "modified": max((f.stat().st_mtime for f in files), default=None)}
        else:
            artifacts[name] = {"exists": path.exists(),
                               "modified": path.stat().st_mtime if path.exists() else None,
                               "bytes": path.stat().st_size if path.exists() else None}
    reasons: dict[str, int] = {}
    manifest = DATA / "match_manifest.jsonl"
    if manifest.exists():
        latest: dict = {}
        with manifest.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                latest[row.get("match_id")] = row  # last record per match wins
        for row in latest.values():
            key = "accepted" if row.get("accepted") else row.get("reason", "unknown")
            reasons[key] = reasons.get(key, 0) + 1
    snapshot_rows = None
    snap_manifest = DATA / "snapshot_manifest.jsonl"
    if snap_manifest.exists():
        snapshot_rows = 0
        with snap_manifest.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    snapshot_rows += int(json.loads(line).get("rows") or 0)
                except (ValueError, TypeError, AttributeError):
                    pass
    collect_state = read_json(DATA / "collect_state.json") or {}
    return {"artifacts": artifacts, "manifest_reasons": reasons,
            "snapshot_rows": snapshot_rows,
            "api_usage": read_json(JSON_FILES["api_usage"]),
            "free_calls_left_today": collect_state.get("free_calls_left_today"),
            "free_calls_checked_at": collect_state.get("free_calls_checked_at"),
            "has_api_key": bool(os.getenv("OPENDOTA_API_KEY")) or _env_has_key()}


def _env_has_key() -> bool:
    """True if .env sets a non-empty OPENDOTA_API_KEY. Never returns the value."""
    env = ROOT / ".env"
    if not env.exists():
        return False
    for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "OPENDOTA_API_KEY" and value.strip():
            return True
    return False


SCORED_COLUMNS = ("match_id", "hero_id", "item_key", "item_name", "purchase_time",
                  "end_reason", "p_team_start", "p_team_end", "delta_w",
                  "delta_w_5m", "delta_w_10m")


def scored_actions() -> dict:
    """The per-purchase scored rows, trimmed to what the charts need, plus
    buyer_win (did the buyer's team win) for the calibration chart."""
    path = ARTIFACTS["scored"]
    if not path.exists():
        return {"rows": []}
    rows = []
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            out = {c: row.get(c) for c in SCORED_COLUMNS}
            radiant_win = str(row.get("radiant_win")).strip().lower() in ("1", "true")
            out["buyer_win"] = int(radiant_win == (row.get("team") == "radiant"))
            rows.append(out)
    return {"rows": rows}


def calibrator_slopes() -> dict:
    """Slope of each sigmoid calibrator in the saved models. A slope <= 0 means
    that calibrator flips predictions (high raw win % becomes low). Needs the
    project's ML packages, so it degrades to an error message without them."""
    try:
        import joblib  # noqa: PLC0415 - optional, only for this check
    except ImportError:
        return {"error": "joblib not installed in this Python"}
    out = {}
    for name in ("model", "wpa_model"):
        path = ARTIFACTS[name]
        if not path.exists():
            continue
        try:
            artifact = joblib.load(path)
            slopes = {"global": float(artifact["calibrator"].coef_[0][0])}
            buckets = artifact.get("time_bucket_calibrators") or {}
            seconds = artifact.get("time_bucket_seconds") or 600
            for key, cal in sorted(buckets.items()):
                start = int(key) * seconds // 60
                slopes[f"{start}-{start + seconds // 60} min"] = float(cal.coef_[0][0])
            out[name] = slopes
        except Exception as e:  # report, don't crash the dashboard
            out[name] = {"error": f"{type(e).__name__}: {e}"}
    return out


def hero_names() -> dict:
    data = read_json(DATA / "constants" / "heroes.json") or {}
    return {str(h["id"]): h.get("localized_name") for h in data.values()
            if isinstance(h, dict) and "id" in h}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def log_message(self, fmt, *args):  # keep the console quiet; jobs have their own log
        pass

    def send_json(self, value, status=HTTPStatus.OK) -> None:
        body = json.dumps(value, allow_nan=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/api/overview":
            return self.send_json(overview())
        if url.path == "/api/job":
            since = int((query.get("since") or ["0"])[0] or 0)
            return self.send_json(JOB.snapshot(since))
        if url.path.startswith("/api/json/"):
            name = url.path.rsplit("/", 1)[-1]
            if name not in JSON_FILES:
                return self.send_json({"error": "unknown file"}, HTTPStatus.NOT_FOUND)
            return self.send_json({"data": read_json(JSON_FILES[name])})
        if url.path == "/api/scored":
            return self.send_json(scored_actions())
        if url.path == "/api/calibrators":
            return self.send_json(calibrator_slopes())
        if url.path == "/api/heroes":
            return self.send_json(hero_names())
        if url.path == "/api/config":
            return self.send_json(read_json(ROOT / "config" / "phase1.json") or {})
        if url.path.startswith("/api/"):
            return self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        return super().do_GET()

    def do_POST(self) -> None:
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self.send_json({"error": "bad JSON"}, HTTPStatus.BAD_REQUEST)
        if url.path == "/api/run":
            step = body.get("step")
            steps = SEQUENCES.get(step) or ([step] if step in STEPS else None)
            if not steps:
                return self.send_json({"error": "unknown step"}, HTTPStatus.BAD_REQUEST)
            try:
                job_id = JOB.start(steps, body.get("params") or {})
            except (ValueError, RuntimeError) as e:
                return self.send_json({"error": str(e)}, HTTPStatus.CONFLICT)
            return self.send_json({"id": job_id})
        if url.path == "/api/stop":
            JOB.stop()
            return self.send_json({"ok": True})
        return self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)


def main() -> None:
    ap = argparse.ArgumentParser(description="DotaWPA local dashboard")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--split-plan", help="use this split file instead of evaluation_split.json "
                    "(for experiments that must not move the frozen test cutoff)")
    args = ap.parse_args()
    global SPLIT_PLAN
    SPLIT_PLAN = str(Path(args.split_plan).resolve()) if args.split_plan else None
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"DotaWPA dashboard on http://127.0.0.1:{args.port}  (Ctrl+C to stop)")
    if SPLIT_PLAN:
        print(f"Using split plan {SPLIT_PLAN}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        JOB.stop()


if __name__ == "__main__":
    main()
