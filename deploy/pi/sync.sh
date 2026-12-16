#!/usr/bin/env bash
# Nightly tidy before the PC picks up new data (run by dotawpa-sync.timer).
# Syncthing itself syncs continuously; this makes sure what it sends is small and complete:
#   1. gzip any raw STRATZ files still plain (new pulls already write .json.gz)
#   2. warn in the journal if the data disk is over 85% full
#   3. ask Syncthing to rescan the data folder now (if SYNCTHING_API_KEY is set in .env)
set -uo pipefail
cd /opt/dotawpa

.venv/bin/python pipeline/gzip_stratz_raw.py --min-age-minutes 30 --sample 20 || echo "gzip step reported a problem"

used=$(df --output=pcent /srv/dotawpa | tail -1 | tr -dc '0-9')
echo "data disk ${used}% used"
if (( used > 85 )); then echo "WARNING: data disk over 85% full: archive an old patch to the PC"; fi

key=$(grep -s '^SYNCTHING_API_KEY=' .env | cut -d= -f2- | tr -d '"'"'"' ')
folder=$(grep -s '^SYNCTHING_FOLDER_ID=' .env | cut -d= -f2- | tr -d '"'"'"' ')
if [[ -n "${key}" && -n "${folder}" ]]; then
    curl -fsS -X POST -H "X-API-Key: ${key}" "http://127.0.0.1:8384/rest/db/scan?folder=${folder}" \
        && echo "Syncthing rescan requested"
fi
exit 0
