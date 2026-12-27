#!/bin/bash
# The RUNBOOK.md stages as one resumable command (borty-server).
#   scripts/full_run.sh --slice N               all stages on the first N games of chunk-000 (N <= 3000)
#   scripts/full_run.sh --full                  all games, data preparation only: stops before the cross-fit
#   scripts/full_run.sh --full --hq-retrain     HQ only, after judging the win model: cross-fit to output check
# Re-run the same command after a stop or a kill: finished steps are skipped.
set -euo pipefail

die() { echo "STOP: $*" >&2; exit 1; }
MODE= N=0 HQ=
while [ $# -gt 0 ]; do
  case $1 in
    --slice) MODE=slice N=${2:-0}; shift ;;
    --full) MODE=full ;;
    --hq-retrain) HQ=1 ;;
    *) die "unknown argument $1" ;;
  esac
  shift
done
[ -n "$MODE" ] || die "use --slice N or --full [--hq-retrain]"
[ "$MODE" = full ] || [[ $N =~ ^[0-9]+$ && $N -gt 0 && $N -le 3000 ]] || die "--slice needs a game count from 1 to 3000"

REPO=$(cd "$(dirname "$0")/.." && pwd)
DATA=${DATA:-/srv/immich/borty-work/dota-data}
PY=${PY:-/srv/immich/borty-work/j3a-venv/bin/python}
if [ "$MODE" = full ]; then RUN=$DATA/run CHUNKS=$DATA/full CAP="-p MemoryMax=5G -p CPUQuota=300%"
else RUN=$DATA/run-slice$N CHUNKS=$RUN/chunks CAP="-p MemoryMax=3G -p CPUQuota=200%"; fi
# A scope's default OOMPolicy ends every process in it, so a killed step would leave no STOP line.
CAP="$CAP -p OOMPolicy=continue"

if [ -z "${FULL_RUN_WRAPPED:-}" ]; then
  # A slice just waits its turn (heavy does that); the full run must not queue for hours unnoticed.
  [ "$MODE" = slice ] || flock -n "$HOME/overnight/heavy.lock" true || die "another heavy job holds ~/overnight/heavy.lock"
  # shellcheck disable=SC2086
  FULL_RUN_WRAPPED=1 exec "$HOME/overnight/bin/heavy" systemd-run --user --scope -q $CAP bash "$REPO/scripts/full_run.sh" \
    $([ "$MODE" = full ] && echo --full || echo "--slice $N") ${HQ:+--hq-retrain}
fi

source "$HOME/overnight/env.sh"
cd "$REPO"
export DATA_DIR=$RUN
mkdir -p "$RUN"/{done,wpa,model,constants}
exec > >(tee -a "$RUN/run.log") 2>&1
echo "== $(date '+%F %T') $MODE ${HQ:+hq-retrain }run in $RUN, commit $(git rev-parse --short HEAD)"

# ---- checks ----
[ -z "$(git status --porcelain --untracked-files=no -- rust src config site scripts)" ] || die "uncommitted changes in rust/ src/ config/ site/ scripts/"
ID=$(git rev-parse HEAD:rust HEAD:src HEAD:config HEAD:scripts/full_run.sh | sha256sum | cut -c1-16)
[ ! -f "$RUN/code.id" ] || [ "$(cat "$RUN/code.id")" = "$ID" ] ||
  die "$RUN was started with other code (rust/, src/, config/ or this script changed). Move or delete it to start again."
[ -x "$PY" ] || die "no Python at $PY"
[ -s "$DATA/slice3k/constants/items.json" ] || die "no constants in $DATA/slice3k/constants"
[ -s "$DATA/full/list.txt" ] && [ -s "$DATA/full/chunk-000.tar.zst" ] || die "no list.txt / chunks in $DATA/full"
if [ "$MODE" = full ]; then
  games=$(wc -l < "$DATA/full/list.txt")
  [ "$games" -ge 228000 ] || die "list.txt has $games games, expected at least 228000"
  for c in "$DATA"/full/chunk-*.tar.zst; do [ -s "$c" ] || die "empty chunk $c"; done
  # Disk in tenths of a GiB: most the run folder holds at one moment (not the sum of all files) plus 3 GiB margin.
  # All core buys (8.4M). Matrix measured at full size, the rest estimated from the first-buy run and 3k slices.
  #   --full:       matrix 3.4 + actions 1.5 + requests 0.1 + state rows 3.3 + other 0.1 = 8.4
  #   --hq-retrain: end of the cross-fit: the 8.4 + sorted part files 3.5 + scored 3.5 + minute 0.2 + margin of
  #                 rounding 0.1 = 15.7. Higher than the end of the run (15.3: state rows gone; tables, tar, export).
  # Part files come only with the low-RAM cross-fit (PR #278). Without it this asks too much, which is safe.
  disk=114 mode=--full; [ -z "$HQ" ] || disk=187 mode="--full --hq-retrain"
  need_kb=$((disk * 1024 * 1024 / 10))
  free_kb=$(df --output=avail -k "$RUN" | tail -1)
  used_kb=$(du -sk "$RUN" | cut -f1)
  gib() { awk -v kb="$1" 'BEGIN {printf "%.1f", kb / 1048576}'; }
  [ $((free_kb + used_kb)) -ge "$need_kb" ] || die "$mode needs $(gib "$need_kb") GB of disk for $RUN, free $(gib "$free_kb") GB" \
    "(plus $(gib "$used_kb") GB already used by it), missing $(gib $((need_kb - free_kb - used_kb))) GB"
  need=3; [ -z "$HQ" ] || need=5
  avail=$(awk '/^MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo)
  [ "$avail" -ge "$need" ] || die "need $need GB available RAM, have $avail GB (free -m)"
  if [ -n "$HQ" ]; then
    swap=$(awk '/^SwapFree/ {print int($2 / 1048576)}' /proc/meminfo)
    [ "$swap" -ge 3 ] || die "the export needs 3 GB free swap, have $swap GB"
  fi
  echo "checks passed: $games games"
fi
echo "$ID" > "$RUN/code.id"

# step <name> <command...>: skipped when already done; logs wall time and peak RSS.
step() {
  local name=$1; shift
  if [ -f "$RUN/done/$name" ]; then echo "-- $name: done earlier, skipped"; return; fi
  echo "-- $name: start $(date '+%T')"
  /usr/bin/time -o "$RUN/done/$name.time" -f "%e %M" "$@" || die "step $name failed (see $RUN/run.log); the same command restarts at step $name"
  read -r secs kb < "$RUN/done/$name.time"
  echo "-- $name: ${secs} s, peak RSS $((kb / 1024)) MB" | tee -a "$RUN/timing.txt"
  mv "$RUN/done/$name.time" "$RUN/done/$name"
}
export -f die

# Always run: cargo does nothing if the binaries already match the (clean, committed) source.
cargo build --release -j 2 --manifest-path rust/Cargo.toml || die "cargo build failed"
BIN=$REPO/rust/target/release
cp "$DATA"/slice3k/constants/*.json "$RUN/constants/"

# ---- stages (RUNBOOK.md) ----
if [ "$MODE" = slice ]; then
  step slice_chunk bash -c 'set -eu -o pipefail
    n=$1 src=$2 out=$3
    rm -rf "$out"; mkdir -p "$out/tmp"
    tar -I zstd -tf "$src" | awk -v n="$n" "/[.]json\$/ && ++c <= n" > "$out/list.txt"
    [ "$(wc -l < "$out/list.txt")" -eq "$n" ] || die "chunk-000 has fewer than $n games"
    tar -I zstd -xf "$src" -C "$out/tmp" -T "$out/list.txt"
    tar -C "$out/tmp" -I zstd -cf "$out/chunk-000.tar.zst" -T "$out/list.txt"
    rm -rf "$out/tmp"' _ "$N" "$DATA/full/chunk-000.tar.zst" "$CHUNKS"
fi
C=(--constants-dir "$RUN/constants")
rm_and() { rm -rf "$1"; shift; "$@"; }
export -f rm_and
# The snapshot rows (15 GB at full size) go through a pipe into the matrix and are never on disk.
# So a stopped "matrix" step builds both again. The calibration check needs the file (see the end message).
step matrix bash -c 'set -o pipefail
  matrix=$1 snap2mat=$2; shift 2
  rm -rf "$matrix"
  "$@" --output /dev/fd/3 3>&1 >&2 | "$snap2mat" --snapshots /dev/stdin --out "$matrix"' _ "$RUN/matrix" "$BIN/snap2mat" \
  "$BIN/snapshots" --chunks-dir "$CHUNKS" "${C[@]}" --manifest "$RUN/snapshot_manifest.jsonl" --threads 2
step actions "$BIN/actions" --all --chunks-dir "$CHUNKS" "${C[@]}" --output "$RUN/wpa/actions.csv" \
  --diagnostics "$RUN/wpa/diagnostics.json"
step state_requests "$PY" src/state_rows.py --output "$RUN/state_requests.txt"
if [ ! -f "$RUN/done/crossfit" ]; then
  step state_rows bash -c 'rm_and "$@"' _ "$RUN/state_rows" "$BIN/snapshots" --requests "$RUN/state_requests.txt" \
    --chunks-dir "$CHUNKS" "${C[@]}" --output "$RUN/state_rows" --compress --threads 2
fi

if [ "$MODE" = full ] && [ -z "$HQ" ]; then
  echo "PREPARED, STOPPING HERE. HQ only from this point: judge the better win model (RUNBOOK section 6 and"
  echo "pipeline/holdout_check.py), then run the retrain that ships: scripts/full_run.sh --full --hq-retrain"
  exit 0
fi

step crossfit "$PY" src/crossfit_wpa.py --folds 5 --trees 300 --jobs 3 --fit-minute-step 2 --matrix "$RUN/matrix" \
  --fast-scoring --state-rows "$RUN/state_rows" "${C[@]}" --minute-output "$RUN/wpa/minute_wp.csv"
[ "$MODE" = slice ] || rm -rf "$RUN/state_rows"
step aggregate "$PY" src/aggregate_wpa.py
step flatten "$BIN/flatten" --chunks-dir "$CHUNKS" "${C[@]}" --wp "$RUN/wpa/minute_wp.csv" --out "$RUN/tables"
step pack tar -C "$RUN" -cf "$RUN/kirbyon-export-inputs.tar" constants tables wpa/minute_wp.csv \
  wpa/scored_actions.csv model/crossfit_metrics.json
# ~6-6.5 GB at 228k (estimate): over the 5 GB cap, so it swaps. If it fails, export on Kirbyon from the tar.
# No rm first: export_v2 builds beside the old export and swaps it in only when complete.
step export "$PY" src/export_v2.py --out "$RUN/export" --data "$RUN" --tables "$RUN/tables"

# ---- output check (always run) ----
"$PY" site/contract_check.py "$RUN/export" || die "contract_check failed on $RUN/export"
"$PY" scripts/check_output.py "$RUN/export" || die "output check failed"
echo "FINISHED: stats in $RUN/export. Nothing was published. HQ: run RUNBOOK section 6 before shipping."
[ "$MODE" = slice ] || echo "Calibration check needs snapshots.csv again: run RUNBOOK stage 1 with DATA_DIR=$RUN"
