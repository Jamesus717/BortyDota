#!/bin/bash
# Everything between HQ's retrain and the swap, as one resumable command (RUNBOOK.md section 6).
#   scripts/after_retrain.sh --out NEW_FOLDER [--run RUN_FOLDER] [--published STATS_FOLDER] [--dry-run]
# Writes only inside --out. The run folder and the published stats are read, never changed.
# Re-run the same command after a stop: finished steps are skipped.
set -euo pipefail

die() { echo "STOP: $*" >&2; exit 1; }
REPO=$(cd "$(dirname "$0")/.." && pwd)
DATA=${DATA:-/srv/immich/borty-work/dota-data}
PY=${PY:-/srv/immich/borty-work/j3a-venv/bin/python}
RUN=$DATA/run OUT= PUB=$REPO/web/public/stats DRY=
while [ $# -gt 0 ]; do
  case $1 in
    --out) OUT=${2:-}; shift ;;
    --run) RUN=${2:-}; shift ;;
    --published) PUB=${2:-}; shift ;;
    --dry-run) DRY=1 ;;
    *) die "unknown argument $1" ;;
  esac
  shift
done

STEPS="keep_old:keep a copy of the published stats (for DOTAWPA_PREVIOUS)
first_core:wpa/scored_first_core.csv
aggregate:wpa/results.json from the first-core buys
site_data:site.json
build_data:build data into site.json
slim:slim snapshots from the matrix
draft:draft.json
matchups:matchups.json
proof:proof.json
contract:742a export copied in
same_data:same game count and date range in every file
build_site:build the site in a copy of the checkout
seo_audit:seo_audit on the built site
pytest:pytest on the new stats
node_tests:node tests"

if [ -n "$DRY" ]; then
  echo "always: retrain outputs in $RUN are there and newer than the run; disk and RAM"
  n=0; while IFS=: read -r name what; do n=$((n + 1)); echo "$n. $name: $what"; done <<< "$STEPS"
  exit 0
fi

[ -n "$OUT" ] || die "use --out NEW_FOLDER (see the top of this script)"
OUT=$(realpath -m "$OUT") RUN=$(realpath -m "$RUN") PUB=$(realpath -m "$PUB")
for d in "$RUN" "$PUB"; do
  [[ $OUT/ != "$d"/* && $d/ != "$OUT"/* ]] || die "--out must be its own folder, apart from $d"
done

# Heavy job: wait for the one slot and cap it. AFTER_WRAPPED=1 = the caller has done that (tests).
if [ -z "${AFTER_WRAPPED:-}" ]; then
  AFTER_WRAPPED=1 exec "$HOME/overnight/bin/heavy" systemd-run --user --scope -q -p MemoryMax=5G -p CPUQuota=300% \
    -p OOMPolicy=continue bash "$REPO/scripts/after_retrain.sh" --out "$OUT" --run "$RUN" --published "$PUB"
fi
[ ! -f "$HOME/overnight/env.sh" ] || source "$HOME/overnight/env.sh"

# ---- checks (every time) ----
for m in matrix crossfit export; do
  [ -f "$RUN/done/$m" ] || die "the retrain is not finished: $RUN/done/$m is missing"
done
for f in matrix/matrix.json wpa/actions.csv wpa/scored_actions.csv wpa/minute_wp.csv model/crossfit_metrics.json \
    constants/items.json export/meta.json; do
  [ -s "$RUN/$f" ] || die "retrain output $RUN/$f is missing or empty"
done
for f in wpa/scored_actions.csv wpa/minute_wp.csv model/crossfit_metrics.json export/meta.json; do
  [ "$RUN/$f" -nt "$RUN/done/matrix" ] || die "$RUN/$f is older than this run (done/matrix): it is from an earlier one"
done
# scripts/full_run.sh extracts only each player's first core item. Without every core buy (as the published
# stats have, src/extract_all_purchases.py) the 2nd/3rd item and draft item numbers would be empty or thin.
head -n 1 "$RUN/wpa/actions.csv" | tr -d '\r' | grep -qE '(^|,)core_order(,|$)' ||
  die "$RUN/wpa/actions.csv has no core_order: it holds first core items only, the site needs every core buy (RUNBOOK section 6)"
for f in site.json draft.json matchups.json proof.json; do
  [ -s "$PUB/$f" ] || die "no published $f in $PUB; name the published stats folder with --published"
done
[ -d "$REPO/web/node_modules" ] || die "no web/node_modules; run: npm ci --prefix web"
[ -x "$PY" ] || die "no Python at $PY"
mkdir -p "$OUT/done"
# Estimates for 228k games (reports dota-snapfree-94: slim ~0.65 GB, proof ~2.8 GB RAM; newstats-94):
# 5 GB free disk and 3 GB available RAM.
disk=${MIN_DISK_GB:-5} ram=${MIN_RAM_GB:-3}
free=$(($(df --output=avail -k "$OUT" | tail -1) / 1048576))
[ "$free" -ge "$disk" ] || die "need $disk GB free disk for $OUT, have $free GB (df -h)"
avail=$(awk '/^MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo)
[ "$avail" -ge "$ram" ] || die "need $ram GB available RAM, have $avail GB (free -m)"

WORK=$OUT/work NEW=$OUT/stats PREV=$OUT/previous CHECK=$OUT/work/check
mkdir -p "$WORK"/{wpa,model,tmp}
for f in wpa/actions.csv wpa/scored_actions.csv wpa/minute_wp.csv model/crossfit_metrics.json constants; do
  ln -sfn "$RUN/$f" "$WORK/$f"
done
export DATA_DIR=$WORK REPO RUN PUB PY OUT WORK NEW PREV CHECK
cd "$REPO"
FOLDER=$("$PY" -c 'import json; print(str(json.load(open("config/patch_window.json"))["name"]).replace(".", ""))')
export FOLDER

# ---- steps (each runs in its own bash with set -e) ----
keep_old() {
  rm -rf "$PREV" "$NEW"
  cp -r "$PUB" "$PREV"
  cp -r "$PUB" "$NEW"  # keeps what no step here makes (README, new_hero*.json, proof.json's STRATZ block)
  rm -rf "$NEW/site.json" "$NEW/draft.json" "$NEW/matchups.json" "${NEW:?}/$FOLDER"
}
first_core() {
  "$PY" -c 'import sys; sys.path[:0] = ["pipeline", "src"]
from pathlib import Path
from patch_day import first_core_subset
n = first_core_subset({"wpa": Path(sys.argv[1])})
print(f"First-core subset: {n:,} buys")' "$WORK/wpa"
}
aggregate() {
  "$PY" src/aggregate_wpa.py --input "$WORK/wpa/scored_first_core.csv" --output "$WORK/wpa/results.json" \
    --diagnostics "$WORK/wpa/aggregation_diagnostics.json"
}
site_data() { DOTAWPA_DATA=$WORK DOTAWPA_SITE_STATS=$NEW/site.json "$PY" web/scripts/export_data.py; }
build_data() {
  "$PY" src/export_build.py --scored "$WORK/wpa/scored_actions.csv" --actions "$WORK/wpa/actions.csv" \
    --site-stats "$NEW/site.json"
}
slim() { "$PY" pipeline/slim_snapshots.py --run "$RUN" --out "$WORK/slim"; }
draft() {
  "$PY" src/export_draft.py --snapshots "$WORK/slim/drafts.csv" --site-stats "$NEW/site.json" --output "$NEW/draft.json"
}
matchups() {
  "$PY" src/export_matchups.py --snapshots "$WORK/slim/drafts.csv" --site-stats "$NEW/site.json" \
    --output "$NEW/matchups.json"
}
proof() { "$PY" src/proof_pack.py --data "$WORK/slim" --out "$NEW/proof.json"; }
contract() {
  "$PY" site/contract_check.py "$RUN/export"
  rm -rf "${NEW:?}/$FOLDER/all"
  mkdir -p "$NEW/$FOLDER"
  cp -r "$RUN/export" "$NEW/$FOLDER/all"
}
same_data() { "$PY" scripts/check_same_data.py "$NEW" "$FOLDER"; }
# The tests read web/public/stats, so they run in a copy of the checkout that holds the new stats.
build_site() {
  rm -rf "$CHECK"
  mkdir -p "$CHECK"
  git -C "$REPO" archive HEAD | tar -x -C "$CHECK"
  cp -r "$NEW/." "$CHECK/web/public/stats/"
  cp -r "$REPO/web/node_modules" "$CHECK/web/"
  cd "$CHECK"
  env -u DATA_DIR DOTAWPA_PREVIOUS="$PREV" "$PY" site/build_site.py
}
seo_audit() {
  cd "$CHECK"
  env -u DATA_DIR "$PY" site/seo_audit.py site/dist
  # The report itself always exits 0.
  env -u DATA_DIR "$PY" -c 'import sys; sys.path.insert(0, "site")
from pathlib import Path
from seo_audit import problems
sys.exit(1 if any(problems(Path("site/dist")).values()) else 0)'
}
pytest() {
  cd "$CHECK"
  env -u DATA_DIR TMPDIR="$WORK/tmp" "$PY" -m pytest -q -p no:cacheprovider --ignore=tests/test_gui_settings.py
  rm -rf "${WORK:?}/tmp"/pytest-of-*
}
node_tests() {
  cd "$CHECK"
  local cap=()
  if systemd-run --user --scope -q true 2>/dev/null; then
    cap=(systemd-run --user --scope -q -p MemoryMax=1G -p MemorySwapMax=0)
  fi
  "${cap[@]}" timeout 600 node --test tests/*.test.mjs
}
export -f keep_old first_core aggregate site_data build_data slim draft matchups proof contract same_data \
  build_site seo_audit pytest node_tests

timer=()
[ ! -x /usr/bin/time ] || timer=(/usr/bin/time -o "$OUT/done/last.time" -f "%e s, peak RSS %M KB")
while IFS=: read -r name what <&3; do
  if [ -f "$OUT/done/$name" ]; then echo "-- $name: done earlier, skipped"; continue; fi
  echo "-- $name: $what"
  rm -f "$OUT/done/last.time"
  "${timer[@]}" bash -c 'set -euo pipefail; "$1"' _ "$name" 2>&1 | tee "$OUT/$name.log" ||
    die "step $name failed (see $OUT/$name.log); the same command restarts at step $name"
  [ ! -f "$OUT/done/last.time" ] || echo "-- $name: $(cat "$OUT/done/last.time")" | tee -a "$OUT/timing.txt"
  touch "$OUT/done/$name"
done 3<<< "$STEPS"

echo "FINISHED: new stats in $NEW (old ones kept in $PREV). Nothing was swapped. HQ swaps with:"
echo "mv '$PUB' '$PUB.old-$(date +%Y%m%d-%H%M)' && cp -r '$NEW' '$PUB'"
