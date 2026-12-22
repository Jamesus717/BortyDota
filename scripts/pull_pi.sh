#!/usr/bin/env bash
# Resumable READ-ONLY pull of all accepted match JSON from the Pi into
# zstd-compressed tar chunks. Nothing is written on the Pi.
#   scripts/pull_pi.sh [OUT_DIR] [CHUNK_GAMES]
# Run detached:  systemd-run --user --unit=dota-pull --nice=15 \
#   --property=CPUQuota=100% scripts/pull_pi.sh
# Chunks already present (chunk-NNN.tar.zst) are skipped, so a restart resumes.
# The game list is frozen once in OUT_DIR/list.txt (manifest order, accepted
# games whose file exists on the Pi); delete it to re-snapshot.
set -euo pipefail
OUT=${1:-/srv/immich/borty-work/dota-data/full}
N=${2:-10000}
HOST=${PI_HOST:-bortypi}
PIDIR=/srv/dotawpa/data
mkdir -p "$OUT"
cd "$OUT"
if [ ! -s list.txt ]; then
  ssh "$HOST" "nice -n 19 ionice -c3 cat $PIDIR/match_manifest.jsonl" > manifest.jsonl
  ssh "$HOST" "nice -n 19 ionice -c3 ls $PIDIR/matches" > pi_files.txt
  python3 -I - <<'PY' > list.tmp
import json
have = {f for f in open("pi_files.txt").read().split() if f.endswith(".json")}
seen = set()
for line in open("manifest.jsonl"):
    try:
        d = json.loads(line)
    except ValueError:
        continue
    name = f"{d.get('match_id')}.json"
    if d.get("accepted") and name in have and name not in seen:
        seen.add(name)
        print(name)
PY
  mv list.tmp list.txt
fi
total=$(wc -l < list.txt)
chunks=$(( (total + N - 1) / N ))
echo "$total games, $chunks chunks of $N"
for ((i = 0; i < chunks; i++)); do
  name=$(printf 'chunk-%03d.tar.zst' "$i")
  [ -s "$name" ] && continue
  sed -n "$((i * N + 1)),$(( (i + 1) * N ))p" list.txt \
    | ssh "$HOST" "cd $PIDIR/matches && nice -n 19 ionice -c3 tar cf - -T -" \
    | nice -n 10 zstd -10 -T1 -q -o "$name.tmp" -f
  mv "$name.tmp" "$name"
  echo "$(date -Is) done $name $(stat -c %s "$name")"
done
echo ALL DONE
