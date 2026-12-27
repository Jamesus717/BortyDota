"""Patch day: new patch -> pull -> retrain -> rebuild the site. One command.

    python pipeline/patch_day.py                      # the real thing (data/, site/dist)
    python pipeline/patch_day.py --dry-run            # rehearsal in data/_patchday_dryrun
    python pipeline/patch_day.py --no-pull            # rebuild from what's already pulled

Steps (each is a script you can also run by hand, see docs/PATCH-DAY.md):
 1. constants   refresh OpenDota constants (patch list, heroes, items): ~5 free calls
 2. pull        collect_matches.py --free-tier --stratz (OpenDota finds games,
                STRATZ details first, OpenDota for the rest): free
 3. snapshots   build_snapshots.py: only the newest patch's games are used
 4. purchases   extract_all_purchases.py: every core-item buy, with its order
 5. crossfit    crossfit_wpa.py: win % model (hero bag), every buy scored out of sample
 6. first-core  the 1st-item subset for the hero/item pages
 7. aggregate   aggregate_wpa.py on that subset -> results.json
 8. exports     export_data.py (site.json), export_build.py (1st/2nd/3rd items, timing
                curves into site.json), export_draft.py (draft.json), export_matchups.py (matchups.json)
 9. site        site/build_site.py -> static pages (nothing is deployed)

--dry-run copies a sample of already-pulled matches into a sandbox, pulls a
few real new ones (free), and runs every step there, so nothing in data/,
web/public/stats or site/dist changes.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from core_items import item_costs, rerank, rule as core_rule  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
PY = sys.executable
CHUNK_ROWS = 200_000  # rows of the scored table in memory at once
CONSTANTS = DATA_DIR / "constants"


def layout(workspace: Path | None) -> dict[str, Path]:
    data = workspace or DATA_DIR
    paths = {"data": data, "matches": data / "matches", "manifest": data / "match_manifest.jsonl",
             "state": data / "collect_state.json", "snapshots": data / "snapshots.csv",
             "snap_manifest": data / "snapshot_manifest.jsonl", "wpa": data / "wpa", "model": data / "model"}
    if workspace is None:
        return {**paths, "stats": ROOT / "web" / "public" / "stats", "site": ROOT / "site" / "dist",
                "log": data / "logs" / f"patch-day-{datetime.now():%Y-%m-%d}.log"}
    return {**paths, "stats": data / "stats", "site": data / "site_dist", "log": data / "patch-day.log"}


def run(step: str, args: list[str], log, env: dict | None = None) -> float:
    started = time.time()
    print(f"[{datetime.now():%H:%M:%S}] {step}...", flush=True)
    log.write(f"\n=== {datetime.now():%H:%M:%S} {step}: {' '.join(args)}\n")
    log.flush()
    code = subprocess.call([PY, "-u", *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    took = time.time() - started
    log.write(f"=== {step} finished with code {code} in {took / 60:.1f} min\n")
    log.flush()
    if code != 0:
        raise RuntimeError(f"{step} failed (exit {code}); see {log.name}")
    return took


def newest_patch() -> tuple[int, str]:
    patches = json.loads((CONSTANTS / "patch.json").read_text(encoding="utf-8"))
    p = max(patches, key=lambda v: int(v["id"]))
    return int(p["id"]), p["name"]


def site_patch() -> str | None:
    stats = ROOT / "web" / "public" / "stats" / "site.json"
    try:
        return json.loads(stats.read_text(encoding="utf-8"))["scope"]["patch"]
    except (OSError, KeyError, ValueError):
        return None


def seed_sample(paths: dict[str, Path], count: int, seed: int) -> int:
    """Copy `count` already-accepted matches into the sandbox (no API calls)."""
    manifest = DATA_DIR / "match_manifest.jsonl"
    accepted = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("accepted") and (DATA_DIR / "matches" / f"{row['match_id']}.json").exists():
            accepted.append(row)
    random.Random(seed).shuffle(accepted)
    paths["matches"].mkdir(parents=True, exist_ok=True)
    with paths["manifest"].open("a", encoding="utf-8") as fh:
        for row in accepted[:count]:
            shutil.copy(DATA_DIR / "matches" / f"{row['match_id']}.json", paths["matches"])
            fh.write(json.dumps(row) + "\n")
    return min(count, len(accepted))


def first_core_subset(paths: dict[str, Path], costs: dict | None = None) -> int:
    """Each player's first core item under config/core_items.json (2,000+ gold). Old-rule first
    items too cheap to be core are kept too: their item pages still use those numbers."""
    costs = item_costs(CONSTANTS / "items.json") if costs is None else costs
    order = pd.read_csv(paths["wpa"] / "actions.csv", dtype={"action_id": str},
                        usecols=["action_id", "match_id", "player_slot", "item_key",
                                 "purchase_time", "core_order"]).dropna(subset=["core_order"])
    new = rerank(order, costs, core_rule())
    keep = pd.Index(order.loc[(new == 1) | (new.isna() & (order["core_order"] == 1)), "action_id"])
    del order, new

    # The scored table goes through in chunks: whole, it does not fit in RAM with every buy.
    def chunks(dtype):
        return pd.read_csv(paths["wpa"] / "scored_actions.csv", dtype=dtype, chunksize=CHUNK_ROWS)

    # First pass: each column's type over the whole file, so every chunk is written the same way.
    seen: dict[str, set] = {}
    for chunk in chunks({"action_id": str}):
        for column, kind in chunk.dtypes.items():
            seen.setdefault(column, set()).add(kind)
    types = {column: np.result_type(*kinds) if all(isinstance(k, np.dtype) for k in kinds) else str
             for column, kinds in seen.items()}
    count = 0
    with (paths["wpa"] / "scored_first_core.csv").open("w", encoding="utf-8", newline="") as out:
        for i, chunk in enumerate(chunks(types)):
            first = chunk[keep.get_indexer(chunk["action_id"]) >= 0]  # one hash table for all chunks
            first.to_csv(out, index=False, header=i == 0)
            count += len(first)
    return count


def built_matches(data: Path) -> int:
    """Matches the model and exports were built on (a pull may still be adding raw files)."""
    path = data / "wpa" / "minute_wp.csv"
    if not path.exists():
        return 0
    return int(pd.read_csv(path, usecols=["match_id"])["match_id"].nunique())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="rehearse in a sandbox; real data untouched")
    ap.add_argument("--workspace", help="sandbox folder for --dry-run (default data/_patchday_dryrun)")
    ap.add_argument("--seed-matches", type=int, default=300, help="dry run: existing matches to copy in")
    ap.add_argument("--pull", type=int, default=2000, help="new matches to pull this run (dry run default 20)")
    ap.add_argument("--min-start-age-hours", type=float, default=3,
                    help="game age for the pull. Patch day: ~3 h (STRATZ parses fewer fresh games, "
                         "OpenDota picks up the rest). Later pulls: 24 h for STRATZ's best parse rate")
    ap.add_argument("--no-pull", action="store_true")
    ap.add_argument("--skip-constants", action="store_true", help="don't refresh OpenDota constants")
    ap.add_argument("--trees", type=int, default=300, help="trees per cross-fit model (dry run: 100)")
    ap.add_argument("--resume-at", choices=("snapshots", "purchases", "crossfit"), default="snapshots",
                    help="skip the steps before this one and reuse their outputs (after a failed run)")
    args = ap.parse_args()
    order = ("snapshots", "purchases", "crossfit")
    runs = lambda step: order.index(step) >= order.index(args.resume_at)  # noqa: E731

    workspace = None
    if args.dry_run:
        workspace = Path(args.workspace) if args.workspace else DATA_DIR / "_patchday_dryrun"
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True)
        if args.pull == ap.get_default("pull"):
            args.pull = 20
        if args.trees == ap.get_default("trees"):
            args.trees = 100
    paths = layout(workspace)
    for key in ("wpa", "model", "stats"):
        paths[key].mkdir(parents=True, exist_ok=True)
    paths["log"].parent.mkdir(parents=True, exist_ok=True)
    timings: dict[str, float] = {}

    with paths["log"].open("a", encoding="utf-8") as log:
        try:
            if not args.skip_constants:
                timings["constants"] = run("constants", ["-c", (
                    "import sys; sys.path.insert(0, 'src');"
                    "from pathlib import Path; from fetch_matches import API, OpenDotaClient, fetch_constants;"
                    "import os; os.environ.pop('OPENDOTA_API_KEY', None);"
                    "fetch_constants(OpenDotaClient(API, max_requests=50), Path(os.environ.get('DATA_DIR') or '../BortyDota-private/data') / 'constants', refresh=True)")], log)
            patch_id, patch_name = newest_patch()
            live = site_patch()
            print(f"Newest patch {patch_name} (id {patch_id}); the site currently shows {live}."
                  + ("  NEW PATCH." if live and live != patch_name else ""))

            if workspace is not None:
                n = seed_sample(paths, args.seed_matches, seed=7)
                print(f"Dry run in {workspace}: copied {n} existing matches.")

            if not args.no_pull and args.pull > 0:
                timings["pull"] = run("pull", [
                    "src/collect_matches.py", "999999", "--add", str(args.pull), "--free-tier", "--stratz",
                    "--min-start-age-hours", str(args.min_start_age_hours), "--fresh-start",
                    "--matches-dir", str(paths["matches"]), "--manifest", str(paths["manifest"]),
                    "--state", str(paths["state"])], log)

            for step, out in (("snapshots", paths["snapshots"]), ("purchases", paths["wpa"] / "actions.csv")):
                if not runs(step):
                    if not out.exists():
                        raise RuntimeError(f"--resume-at {args.resume_at}: {out} is missing; run {step} first")
                    print(f"Skipping {step}: reusing {out}")
            if runs("snapshots"):
                timings["snapshots"] = run("snapshots", [
                    "pipeline/build_snapshots_stream.py", "--matches-dir", str(paths["matches"]),
                    "--output", str(paths["snapshots"]), "--manifest", str(paths["snap_manifest"])], log)
            if runs("purchases"):
                timings["purchases"] = run("purchases", [
                    "src/extract_all_purchases.py", "--matches-dir", str(paths["matches"]),
                    "--output", str(paths["wpa"] / "actions.csv"),
                    "--diagnostics", str(paths["wpa"] / "diagnostics.json")], log)
            timings["crossfit"] = run("crossfit", [
                "src/crossfit_wpa.py", "--trees", str(args.trees),
                "--snapshots", str(paths["snapshots"]), "--actions", str(paths["wpa"] / "actions.csv"),
                "--matches-dir", str(paths["matches"]), "--output", str(paths["wpa"] / "scored_actions.csv"),
                "--diagnostics", str(paths["wpa"] / "scoring_diagnostics.json"),
                "--metrics", str(paths["model"] / "crossfit_metrics.json"),
                "--minute-output", str(paths["wpa"] / "minute_wp.csv")], log)
            first = first_core_subset(paths)
            print(f"First-core subset: {first:,} buys")
            min_actions = "100" if workspace is None else "20"
            timings["aggregate"] = run("aggregate", [
                "src/aggregate_wpa.py", "--input", str(paths["wpa"] / "scored_first_core.csv"),
                "--output", str(paths["wpa"] / "results.json"),
                "--diagnostics", str(paths["wpa"] / "aggregation_diagnostics.json"),
                "--min-actions", min_actions], log)
            env = {"DOTAWPA_DATA": str(paths["data"]), "DOTAWPA_SITE_STATS": str(paths["stats"] / "site.json"),
                   "DOTAWPA_DRAFT": str(paths["stats"] / "draft.json"),
                   "DOTAWPA_MATCHUPS": str(paths["stats"] / "matchups.json"), "DOTAWPA_SITE_OUT": str(paths["site"])}
            timings["export site"] = run("export site data", ["web/scripts/export_data.py"], log, env)
            timings["export build"] = run("export build data", [
                "src/export_build.py", "--scored", str(paths["wpa"] / "scored_actions.csv"),
                "--actions", str(paths["wpa"] / "actions.csv"), "--site-stats", str(paths["stats"] / "site.json")], log)
            timings["export draft"] = run("export draft data", [
                "src/export_draft.py", "--scored", str(paths["wpa"] / "scored_actions.csv"),
                "--snapshots", str(paths["snapshots"]), "--site-stats", str(paths["stats"] / "site.json"),
                "--output", str(paths["stats"] / "draft.json")], log)
            timings["export matchups"] = run("export matchup data", [
                "src/export_matchups.py", "--snapshots", str(paths["snapshots"]),
                "--site-stats", str(paths["stats"] / "site.json"),
                "--output", str(paths["stats"] / "matchups.json")], log)
            if (ROOT / "config" / "patch_window.json").exists():
                window = json.loads((ROOT / "config" / "patch_window.json").read_text(encoding="utf-8"))
                folder = str(window["name"]).replace(".", "")
                timings["export v2"] = run("export contract data (v2)", [
                    "src/export_v2.py", "--data", str(paths["data"]),
                    "--out", str(paths["stats"] / folder / "all")], log)
            timings["site"] = run("build site", ["site/build_site.py"], log, env)
        except RuntimeError as exc:
            print(f"Stopped: {exc}")
            return 1

    matches = built_matches(paths["data"]) or len(list(paths["matches"].glob("*.json")))
    print(f"\nDone: {matches:,} matches, site in {paths['site']} (not deployed). Log: {paths['log']}")
    print("Step times: " + ", ".join(f"{k} {v / 60:.1f} min" for k, v in timings.items()))
    (paths["data"] / "patch_day_last_run.json").write_text(json.dumps(
        {"finished": datetime.now().isoformat(timespec="seconds"), "dry_run": bool(workspace),
         "patch": patch_name, "matches": matches, "minutes": {k: round(v / 60, 2) for k, v in timings.items()}},
        indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
