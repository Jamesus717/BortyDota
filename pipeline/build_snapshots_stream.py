"""Low-memory snapshots step: same output as src/build_snapshots.py, streamed.

src/build_snapshots.py keeps every snapshot row (a dict of ~300 columns) in
memory until the end. That is ~1.9 GB per 1,000 games, so 30k games needs
~57 GB and pushes a 32 GB PC deep into the pagefile. This script reuses its
row builder, column list and arguments, but writes each game's rows to the
CSV as soon as they are built, so memory stays flat (one game at a time).

The output CSV and manifest are byte-for-byte what build_snapshots.py writes
(same columns, same row order: games sorted by file name). Kept separate so
the original file is untouched.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import build_snapshots as bs  # noqa: E402


def resolve_ids(args) -> tuple[int, int, int]:
    """Patch, game mode and lobby ids: the same defaults as bs.build()."""
    constants_dir = Path(args.constants_dir)

    def load(name: str):
        return json.loads((constants_dir / name).read_text(encoding="utf-8"))

    if args.patch_id is None:
        patch_id = int(max(load("patch.json"), key=lambda p: int(p["id"]))["id"])
    else:
        patch_id = args.patch_id
    if args.game_mode is None:
        game_mode = next(int(v["id"]) for v in load("game_mode.json").values()
                         if v.get("name") == "game_mode_all_draft")
    else:
        game_mode = args.game_mode
    if args.lobby_type is None:
        lobby_type = next(int(v["id"]) for v in load("lobby_type.json").values()
                          if v.get("name") == "lobby_type_ranked")
    else:
        lobby_type = args.lobby_type
    return patch_id, game_mode, lobby_type


def build_streaming(args) -> int:
    matches_dir = Path(args.matches_dir)
    output = Path(args.output)
    manifest = Path(args.manifest)
    paths = sorted(matches_dir.glob("*.json"))
    if not paths:
        raise FileNotFoundError(f"No match JSON files found in {matches_dir}")
    patch_id, game_mode, lobby_type = resolve_ids(args)

    names = bs.fieldnames()
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    rows_written = 0
    accepted = 0
    # Write to temp files and rename at the end, so a crash never leaves a
    # half-written snapshots.csv that a later step would read as complete.
    tmp_out = output.with_suffix(output.suffix + ".tmp")
    tmp_man = manifest.with_suffix(manifest.suffix + ".tmp")
    with tmp_out.open("w", encoding="utf-8", newline="") as handle, \
            tmp_man.open("w", encoding="utf-8") as man:  # OS newlines, like write_text
        writer = csv.DictWriter(handle, fieldnames=names, extrasaction="ignore")
        writer.writeheader()
        for path in paths:
            try:
                match = bs.read_json(path)
                rows = bs.build_match_rows(
                    match,
                    current_patch=patch_id,
                    ranked_lobby=lobby_type,
                    ranked_game_mode=game_mode,
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                record = {"path": str(path), "accepted": False,
                          "reason": str(exc), "rows": 0}
                man.write(json.dumps(record, ensure_ascii=True) + "\n")
                print(f"{path.name}: rejected: {exc}")
                continue
            for row in rows:
                writer.writerow({name: row.get(name) for name in names})
            rows_written += len(rows)
            accepted += 1
            record = {"path": str(path), "match_id": match.get("match_id"),
                      "accepted": True, "reason": "accepted", "rows": len(rows)}
            man.write(json.dumps(record, ensure_ascii=True) + "\n")
            print(f"{path.name}: {len(rows)} snapshots")
    tmp_out.replace(output)
    tmp_man.replace(manifest)
    print(f"Wrote {rows_written} snapshots from {accepted} matches to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(build_streaming(bs.parse_args()))
