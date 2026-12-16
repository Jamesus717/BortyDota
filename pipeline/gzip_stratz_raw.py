"""Gzip the raw STRATZ responses that have already been converted (Borty, 2026-11-26).

    python pipeline/gzip_stratz_raw.py            # gzip data/stratz/raw/*.json, report the saving
    python pipeline/gzip_stratz_raw.py --dry-run  # measure only

Raw files are only kept so a converter fix can re-convert without a 2-day re-pull, so they
don't need to stay plain JSON. Each file is checked byte-for-byte after compressing before the
plain copy is removed. A sample is re-converted from the .gz and compared with data/matches.
Files younger than --min-age-minutes are left alone (a running pull may still be writing them).
New pulls already write .json.gz (stratz_source.write_raw).
"""

from __future__ import annotations

import os
import argparse
import gzip
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT.parent / "BortyDota-private" / "data")  # derived data lives in the private companion repo
sys.path.insert(0, str(ROOT / "src"))
from stratz_source import DEFAULT_RAW_DIR, convert_match, read_raw  # noqa: E402


def gzip_file(path: Path) -> tuple[int, int]:
    """Compress <id>.json to <id>.json.gz, verify, remove the original. Returns (before, after) bytes."""
    data = path.read_bytes()
    gz = path.with_name(path.name + ".gz")
    tmp = gz.with_suffix(".gz.tmp")
    tmp.write_bytes(gzip.compress(data, compresslevel=6))
    if gzip.decompress(tmp.read_bytes()) != data:
        tmp.unlink()
        raise RuntimeError(f"round-trip mismatch: {path.name}")
    tmp.replace(gz)
    path.unlink()
    return len(data), gz.stat().st_size


def check_sample(raw_dir: Path, matches_dir: Path, ids: list[int]) -> tuple[int, int]:
    """Re-convert from the .gz and compare with the converted match on disk: (same, compared)."""
    same = compared = 0
    for match_id in ids:
        stored = matches_dir / f"{match_id}.json"
        raw = read_raw(raw_dir, match_id)
        if raw is None or not stored.exists():
            continue
        compared += 1
        same += convert_match(raw) == json.loads(stored.read_text(encoding="utf-8"))
    return same, compared


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    ap.add_argument("--matches-dir", type=Path, default=DATA_DIR / "matches")
    ap.add_argument("--min-age-minutes", type=float, default=10)
    ap.add_argument("--sample", type=int, default=200, help="re-convert this many and compare")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cutoff = time.time() - args.min_age_minutes * 60
    plain = [p for p in args.raw_dir.glob("*.json") if p.stat().st_mtime < cutoff]
    print(f"{len(plain):,} plain raw files to gzip in {args.raw_dir}")
    if args.dry_run:
        total = sum(p.stat().st_size for p in plain)
        probe = plain[:200]
        ratio = (sum(len(gzip.compress(p.read_bytes(), 6)) for p in probe) / max(1, sum(p.stat().st_size for p in probe)))
        print(f"{total / 1e9:.2f} GB now, about {total * ratio / 1e9:.2f} GB gzipped ({(1 - ratio) * 100:.0f}% smaller)")
        return 0
    before = after = 0
    done_ids = []
    for n, path in enumerate(plain, 1):
        b, a = gzip_file(path)
        before += b
        after += a
        if path.stem.isdecimal():
            done_ids.append(int(path.stem))
        if n % 2000 == 0:
            print(f"  {n:,}/{len(plain):,}", flush=True)
    sample = random.Random(7).sample(done_ids, min(args.sample, len(done_ids)))
    same, compared = check_sample(args.raw_dir, args.matches_dir, sample)
    saved = (1 - after / before) * 100 if before else 0.0
    print(f"Gzipped {len(plain):,} files: {before / 1e9:.2f} GB -> {after / 1e9:.2f} GB ({saved:.0f}% smaller)")
    print(f"Re-convert check: {same}/{compared} sampled matches identical to data/matches")
    return 0 if same == compared else 1


if __name__ == "__main__":
    raise SystemExit(main())
