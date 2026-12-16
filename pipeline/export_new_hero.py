"""Early item numbers for a brand-new hero: web/public/stats/new_hero_items.json.

A new hero (Bex & Bogg, id 150, released 2026-12-09) has no games in the 7.42a build, so its
per-minute win chance (minute_wp.csv) doesn't exist yet. This script makes it with the same
method, then hands everything to the 7.42a exporter (src/export_v2.py) unchanged:

1. Model: one action-blind win % model, trained with crossfit_wpa.train_fold (same features,
   trees, calibration) on a snapshots table that has no games of the hero (default: the 30k
   7.42a production snapshots). Saved once with joblib; later runs reuse it. Every game of the
   new hero is therefore scored out of sample.
2. Snapshots for the hero's games (build_snapshots.build_match_rows), scored with
   score_wpa.calibrated_probabilities -> <data>/wpa/minute_wp.csv. Games already scored are
   kept, so a rerun only scores the new files.
3. export_v2.Data + export_v2.hero_block on <data>: buys, median buy minute, dW (win chance added
   in the 5 min after the buy) with the match-clustered 95% range, first core items, skill max
   order. Verdicts use the site's rule (site/herobuild/data.verdict, 100+ buys).

<data> is a normal data folder (gitignored), laid out like data_742a:

    <data>/matches/*.json       the hero's games (copy from the Pi, see pipeline/README.md)
    <data>/constants/           copied from --constants-from on the first run
    <data>/wpa/minute_wp.csv    written here
    <data>/model/               the saved model and a small metrics file

    python pipeline/export_new_hero.py --hero 150 --data data/new_hero_150 \\
        --constants-from $DATA_DIR/data_742a/constants \\
        --train-snapshots $DATA_DIR/data_742a/snapshots.csv --refresh-abilities

The output is marked "early": true with the sample size. No match ids or player data go out.

Scheduled refresh (a scheduled task running publish_new_hero.py, every 3 hours):

    python pipeline/export_new_hero.py --hero 150 --data $DATA_DIR/new_hero_150 \\
        --pull-from $PI_USER@$PI_HOST:/srv/dotawpa/data --commit

--pull-from copies the hero's new games from the Pi (read-only: the manifest's focus_hero lines,
then one tar stream). --commit commits the file and pushes it to BortyBranch, only when the
numbers changed, as publish_new_hero.py does for the count.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
for folder in ("src", "site", "pipeline"):
    if str(ROOT / folder) not in sys.path:
        sys.path.insert(0, str(ROOT / folder))

import export_v2 as ev  # noqa: E402
import publish_new_hero as pub  # noqa: E402
from herobuild.data import SOLID, VERDICT_LABEL, verdict  # noqa: E402

OUT = ROOT / "web" / "public" / "stats" / "new_hero_items.json"
CONFIG = ROOT / "config"
MODEL_NAME = "new_hero_wp.joblib"
MODEL_INFO = "new_hero_wp.json"
ABILITY_RESOURCES = ("ability_ids", "abilities", "hero_abilities")
OPENDOTA = "https://api.opendota.com/api/constants/"
FIRST_CORE_MIN = 10   # a first core item is listed from this many games (verdict still needs SOLID)
ITEM_FIELDS = ("key", "n", "matches", "buy_rate", "median_min", "avg_min", "wr", "dw5", "lo", "hi", "tier")


# --- 1. the model ------------------------------------------------------------------------------

def train(snapshots: Path, out: Path, *, exclude_hero: int, trees: int = 300, jobs: int = -1,
          fit_minute_step: int = 1) -> dict:
    """Fit one model as the cross-fit does for each fold, on every game without the hero."""
    import joblib
    from crossfit_wpa import TARGET, load_snapshots, train_fold
    from hero_encoding import HERO_SLOTS

    frame = load_snapshots(snapshots)
    frame[TARGET] = frame[TARGET].astype(int)
    has_hero = frame[HERO_SLOTS].eq(exclude_hero).any(axis=1)
    bad = set(frame.loc[has_hero, "match_id"])
    rows = ~frame["match_id"].isin(bad).to_numpy()
    artifact = train_fold(frame, trees, jobs, "bag", fit_minute_step=fit_minute_step, rows=rows)
    info = {"trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "snapshots": str(snapshots), "matches": int(frame.loc[rows, "match_id"].nunique()),
            "dropped_matches_with_hero": len(bad), "trees": trees, "fit_minute_step": fit_minute_step,
            "method": "crossfit_wpa.train_fold: action-blind, symmetric, calibrated, hero bag"}
    out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, out)
    (out.parent / MODEL_INFO).write_text(json.dumps(info, indent=2), encoding="utf-8")
    return info


# --- 2. per-minute win chance for the hero's games ---------------------------------------------

def snapshot_frame(paths: list[Path], constants: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    """Snapshot rows for these games, read back through CSV so dtypes match training."""
    import build_snapshots as bs
    from build_snapshots_stream import resolve_ids

    ids = argparse.Namespace(constants_dir=str(constants), patch_id=None, game_mode=None, lobby_type=None)
    patch, mode, lobby = resolve_ids(ids)
    names = bs.fieldnames()
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=names, extrasaction="ignore")
    writer.writeheader()
    rejected: dict[str, str] = {}
    for path in paths:
        try:
            rows = bs.build_match_rows(bs.read_json(path), current_patch=patch, ranked_lobby=lobby,
                                       ranked_game_mode=mode)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:   # one bad file: skip it
            rejected[path.stem] = str(exc) if isinstance(exc, (OSError, ValueError)) else f"malformed: {exc!r}"
            continue
        for row in rows:
            writer.writerow({n: row.get(n) for n in names})
    buf.seek(0)
    return pd.read_csv(buf, low_memory=False), rejected


def score_minutes(frame: pd.DataFrame, artifact: dict) -> pd.DataFrame:
    from score_wpa import calibrated_probabilities

    if frame.empty:
        return pd.DataFrame(columns=["match_id", "snapshot_time", "p_radiant"])
    p = calibrated_probabilities(frame, artifact)
    out = frame[["match_id", "snapshot_time"]].assign(p_radiant=np.round(p, 5))
    return out.sort_values(["match_id", "snapshot_time"]).reset_index(drop=True)


def update_minute_wp(data: Path, artifact: dict | None) -> tuple[int, int, dict[str, str]]:
    """Score games not yet in minute_wp.csv. Returns (new games scored, total games, rejects)."""
    path = data / "wpa" / "minute_wp.csv"
    old = pd.read_csv(path) if path.exists() and path.stat().st_size else pd.DataFrame(columns=["match_id", "snapshot_time", "p_radiant"])
    seen = set(old["match_id"].astype("int64"))
    todo = [p for p in sorted((data / "matches").glob("*.json")) if p.stem.isdigit() and int(p.stem) not in seen]
    rejected: dict[str, str] = {}
    if todo:
        if artifact is None:
            raise SystemExit(f"{len(todo)} games need scoring but there is no model (use --train-snapshots)")
        frame, rejected = snapshot_frame(todo, data / "constants")
        new = score_minutes(frame, artifact)
        merged = pd.concat([old, new], ignore_index=True) if len(old) else new
        path.parent.mkdir(parents=True, exist_ok=True)
        merged.to_csv(path, index=False, lineterminator="\n")
        old = merged
        n_new = int(new["match_id"].nunique()) if len(new) else 0
    else:
        n_new = 0
    return n_new, int(old["match_id"].nunique()), rejected


# --- 3. the export -----------------------------------------------------------------------------

def item_row(r: dict) -> dict:
    v = verdict(r)
    return {**{k: r.get(k) for k in ITEM_FIELDS}, "verdict": v, "verdict_label": VERDICT_LABEL[v]}


def first_core_rows(buys: pd.DataFrame, games: int, min_games: int = FIRST_CORE_MIN) -> list[dict]:
    """Most-bought first core items (core rule config/core_items.json), with their dW."""
    first = buys[buys["core_order"] == 1]
    out = []
    for key, g in first.groupby("key"):
        if len(g) < min_games:
            continue
        s = ev.buy_stats(g)
        out.append(item_row({"key": key, "buy_rate": ev.r1(g["pid"].nunique() / games * 100), **s}))
    out.sort(key=lambda r: (-r["n"], r["key"]))
    return out


def payload(d: ev.Data, hero_id: int, *, model_info: dict | None = None) -> dict:
    """The new-hero file from an export_v2.Data built on the hero's games."""
    pg = d.pg[d.pg["hero"] == hero_id]
    if pg.empty:
        raise SystemExit(f"no games with hero {hero_id} in the data")
    buys = d.buys[d.buys["hero"] == hero_id]
    block = ev.hero_block(d, hero_id, pg, buys, len(d.matches))
    games = len(pg)
    hero = d.heroes.get(str(hero_id), {})
    starts = [m.get("start_time") for m in d.matches if isinstance(m.get("start_time"), (int, float))]
    names = {k: (d.items.get(k) or {}).get("dname") or k for k in set(buys["key"])}
    items = [item_row(r) for r in block["items"]]
    for r in items:
        r["name"] = names.get(r["key"], r["key"])
    skills = block["skill_builds"]
    max_order = skills.get("max_order") or []
    return {
        "hero_id": hero_id,
        "hero": hero.get("localized_name"),
        "early": True,
        "games": games,
        "sample": {"games": games, "wins": int(pg["won"].sum()), **ev.wr_fields(int(pg["won"].sum()), games),
                   "first_game": ev.iso(min(starts)) if starts else None,
                   "last_game": ev.iso(max(starts)) if starts else None},
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": (f"Early numbers from {games:,} games since release. dW is the win chance added in the 5 minutes "
                 f"after a buy, with a 95% range. Verdicts need {SOLID}+ buys; items under {ev.ITEM_ROW_MIN} buys "
                 "are left out."),
        "rules": {"window": "5 min", "verdict_min_buys": SOLID, "item_min_buys": ev.ITEM_ROW_MIN,
                  "first_core_min_games": FIRST_CORE_MIN, "range": "95%, match-clustered",
                  "core_rule": d.core_cfg["min_cost"]},
        "model": model_info,
        "items": items,
        "first_core": first_core_rows(buys, games),
        "core_builds": block["core_builds"][:6],
        "early_items": [item_row(r) for r in block["early"]],
        "boots": [item_row(r) for r in block["boots"]],
        "skills": {"max_order": max_order, "orders": skills.get("orders") or [],
                   "note": None if max_order else "Skill order not in the data yet (ability ids unknown)."},
    }


def write(obj: dict, out: Path) -> int:
    return ev.write_json(out, obj)


def same_numbers(obj: dict, out: Path) -> bool:
    """True when the file on disk already has these numbers (only "updated" differs)."""
    try:
        old = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    strip = {"updated"}
    return {k: v for k, v in old.items() if k not in strip} == json.loads(json.dumps(
        {k: v for k, v in obj.items() if k not in strip}))


# --- games from the Pi (read-only) -------------------------------------------------------------

GAME_FILE = re.compile(r"^\d+\.json$")
SSH = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15")


def manifest_ids(lines, hero: int) -> set[int]:
    """Accepted games the collector tagged with focus_hero == hero."""
    ids = set()
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("focus_hero") == hero and row.get("accepted") and isinstance(row.get("match_id"), int):
            ids.add(row["match_id"])
    return ids


def extract_games(stream, dest: Path) -> int:
    """Unpack a tar stream into dest, keeping only plain <match_id>.json files (no paths)."""
    n = 0
    with tarfile.open(fileobj=stream, mode="r|") as tar:
        for m in tar:
            name = m.name.rsplit("/", 1)[-1]
            if not m.isfile() or not GAME_FILE.match(name) or m.name not in (name, "./" + name):
                continue
            (dest / name).write_bytes(tar.extractfile(m).read())
            n += 1
    return n


def pull_games(remote: str, hero: int, data: Path) -> int:
    """Copy the hero's games the Pi has and we don't. remote = user@host:/path/to/data."""
    host, path = remote.split(":", 1)
    q = shlex.quote(path)
    listing = subprocess.run([*SSH, host, f"grep -h focus_hero {q}/match_manifest.jsonl"],
                             capture_output=True, text=True, timeout=300)
    if listing.returncode not in (0, 1):   # grep: 1 = no lines
        raise RuntimeError(f"ssh {host} failed: {listing.stderr.strip()}")
    dest = data / "matches"
    have = {int(p.stem) for p in dest.glob("*.json") if p.stem.isdigit()}
    todo = sorted(manifest_ids(listing.stdout.splitlines(), hero) - have)
    if not todo:
        return 0
    names = "".join(f"{i}.json\n" for i in todo).encode()
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen([*SSH, host, f"cd {q}/matches && tar cf - --ignore-failed-read -T -"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
        try:
            proc.stdin.write(names)
            proc.stdin.close()
            n = extract_games(proc.stdout, dest)
            code = proc.wait(timeout=600)
        finally:
            if proc.poll() is None:
                proc.kill()
        if code != 0:
            err.seek(0)
            tail = err.read().decode(errors="replace").strip()[-300:]
            print(f"Warning: copy from {host} ended with code {code} after {n} games: {tail}", flush=True)
    return n


# --- setup helpers -----------------------------------------------------------------------------

def ensure_constants(data: Path, source: Path | None) -> None:
    dst = data / "constants"
    if (dst / "heroes.json").exists():
        return
    if source is None:
        raise SystemExit(f"{dst} is empty: pass --constants-from")
    shutil.copytree(source, dst, dirs_exist_ok=True)


def refresh_abilities(data: Path) -> None:
    """New heroes' ability ids aren't in older constants: take OpenDota's current ones (free, no key)."""
    import requests

    for name in ABILITY_RESOURCES:
        r = requests.get(OPENDOTA + name, timeout=60)
        r.raise_for_status()
        (data / "constants" / f"{name}.json").write_text(json.dumps(r.json()), encoding="utf-8")


def ensure_metrics(data: Path) -> None:
    """export_v2.Data reads model/crossfit_metrics.json; the hero file doesn't use it."""
    path = data / "model" / "crossfit_metrics.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"metrics": {}, "note": "new-hero export: single model, see new_hero_wp.json"}),
                        encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hero", type=int, default=150)
    ap.add_argument("--data", required=True, help="data folder with matches/ of the hero's games")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--constants-from", help="copy constants from here on the first run (e.g. data_742a/constants)")
    ap.add_argument("--refresh-abilities", action="store_true", help="fetch ability constants from OpenDota")
    ap.add_argument("--model", help=f"saved model (default <data>/model/{MODEL_NAME})")
    ap.add_argument("--train-snapshots", help="train the model on this snapshots.csv if it's missing")
    ap.add_argument("--retrain", action="store_true", help="train even if the model exists")
    ap.add_argument("--trees", type=int, default=300)
    ap.add_argument("--jobs", type=int, default=-1)
    ap.add_argument("--fit-minute-step", type=int, default=1)
    ap.add_argument("--pull-from", help="copy new games of the hero from user@host:/data (the Pi) first")
    ap.add_argument("--commit", action="store_true", help=f"commit and push the file to {pub.BRANCH} if it changed")
    args = ap.parse_args(argv)

    data = Path(args.data)
    if not (data / "matches").is_dir():
        raise SystemExit(f"{data / 'matches'} not found")
    ensure_constants(data, Path(args.constants_from) if args.constants_from else None)
    if args.refresh_abilities:
        refresh_abilities(data)
    ensure_metrics(data)
    if args.pull_from:
        try:
            print(f"Copied {pull_games(args.pull_from, args.hero, data)} new games from {args.pull_from}", flush=True)
        except (RuntimeError, OSError, subprocess.SubprocessError, tarfile.TarError) as exc:
            print(f"Warning: no new games copied ({exc}); exporting what is here", flush=True)
    out = Path(args.out)
    if args.commit:
        if not out.resolve().is_relative_to(ROOT.resolve()):
            print(f"Not committing: {out} is outside the checkout {ROOT}")
            return 1
        try:
            pub.sync_branch()
        except (subprocess.CalledProcessError, RuntimeError) as exc:
            print(f"Not committing: {getattr(exc, 'stderr', None) or exc}")
            return 1

    model = Path(args.model) if args.model else data / "model" / MODEL_NAME
    if args.train_snapshots and (args.retrain or not model.exists()):
        print(f"Training on {args.train_snapshots} (games with hero {args.hero} left out) ...", flush=True)
        print(json.dumps(train(Path(args.train_snapshots), model, exclude_hero=args.hero, trees=args.trees,
                               jobs=args.jobs, fit_minute_step=args.fit_minute_step)), flush=True)
    artifact = None
    if model.exists():
        import joblib
        artifact = joblib.load(model)
    new, total, rejected = update_minute_wp(data, artifact)
    print(f"Scored {new} new games; {total} in minute_wp.csv; {len(rejected)} files rejected", flush=True)
    if rejected:
        reasons: dict[str, int] = {}
        for why in rejected.values():
            reasons[why] = reasons.get(why, 0) + 1
        print("  rejected: " + ", ".join(f"{k} ({v})" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])))

    info_path = model.parent / MODEL_INFO
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else None
    if info:
        info = {k: info.get(k) for k in ("method", "matches", "trained_at")}
    d = ev.Data(data, Path(args.config))
    obj = payload(d, args.hero, model_info=info)
    if args.commit and same_numbers(obj, out):
        print(f"Unchanged: hero {args.hero}, {obj['games']} games")
        try:   # a commit an earlier run couldn't push goes out now
            if pub.git("rev-list", "--count", f"origin/{pub.BRANCH}..HEAD") not in ("", "0"):
                pub.git("push", "origin", pub.BRANCH)
                print(f"Pushed earlier commits to {pub.BRANCH}")
        except subprocess.CalledProcessError as exc:
            print(f"git failed: {' '.join(exc.cmd[3:])}: {(exc.stderr or '').strip()}")
            return 1
        return 0
    size = write(obj, out)
    print(f"Wrote {out}: hero {args.hero}, {obj['games']} games, {len(obj['items'])} items, {size / 1024:.1f} KB")
    if args.commit:
        try:
            pub.git("add", str(out))
            pub.git("commit", "-m", f"Site: {obj.get('hero') or 'new hero'} early items, {obj['games']} games", "--", str(out))
            pub.git("push", "origin", pub.BRANCH)
        except subprocess.CalledProcessError as exc:
            print(f"git failed: {' '.join(exc.cmd[3:])}: {(exc.stderr or '').strip()}")
            return 1
        print(f"Pushed to {pub.BRANCH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
