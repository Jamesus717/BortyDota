"""State rows at the times the purchases need, built in Rust instead of Python.

    python src/state_rows.py --output requests.txt          # 1. ask (from actions.csv)
    rust/target/release/snapshots --requests requests.txt --matches-dir DIR \
        --constants-dir DIR --output ROWS_DIR               # 2. build
    python src/crossfit_wpa.py --fast-scoring --state-rows ROWS_DIR ...   # 3. score

The CSV cells are Python repr, read back with a round-trip float parser, so the
values are exactly the ones build_match_rows would have made (no float32).
"""

from __future__ import annotations

import argparse
import io
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from score_wpa import DEFAULT_ACTIONS, action_state_times, as_int

# Before pandas 3.1 the exact converter is opt-in; from 3.1 it is the only one
# and the argument is deprecated.
EXACT_FLOATS = ({} if tuple(map(int, pd.__version__.split(".")[:2])) >= (3, 1)
                else {"float_precision": "round_trip"})


def write_requests(actions: pd.DataFrame, output: Path) -> int:
    """One `match_id t1 t2 ...` line per match; returns the number of matches."""
    groups = actions.groupby("match_id")
    with output.open("w", encoding="utf-8") as handle:
        for match_id, group in groups:
            times = " ".join(map(str, sorted(action_state_times(group))))
            handle.write(f"{int(match_id)} {times}\n")
    return groups.ngroups


def read_request_actions(path: Path) -> pd.DataFrame:
    """Accepted actions, only the columns write_requests uses: all buys fit in memory."""
    frame = pd.read_csv(path, dtype={"candidate_status": "category"}, usecols=[
        "match_id", "match_duration", "candidate_status",
        "start_state_time", "end_state_time", "purchase_time"])
    return frame[frame["candidate_status"] == "accepted"].drop(columns="candidate_status")


ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


class StateRows:
    """Reader for the directory `snapshots --requests` writes."""

    def __init__(self, directory: str | Path):
        directory = Path(directory)
        self._rows = (directory / "rows.csv").open("rb")
        self._header = self._rows.readline()
        self._index: dict[int, tuple[int, int, str]] = {}
        with (directory / "index.csv").open(encoding="utf-8") as handle:
            for line in handle:
                match_id, offset, length, times = line.rstrip("\n").split(",")
                self._index[int(match_id)] = (int(offset), int(length), times)

    def check(self, actions: pd.DataFrame) -> None:
        """Every match must have rows at exactly the times its actions need."""
        for match_id, group in actions.groupby("match_id", sort=False):
            duration = as_int(group["match_duration"].iloc[0], "match_duration")
            needed = [t for t in sorted(action_state_times(group)) if 0 <= t < duration]
            entry = self._index.get(int(match_id))
            if entry is None:
                raise ValueError(f"state rows are missing for match {match_id} "
                                 "(absent or rejected: see the snapshots --requests log)")
            if entry[2] != " ".join(map(str, needed)):
                raise ValueError(f"state rows for match {match_id} are at other times than the "
                                 "actions table needs: rebuild the requests and the rows")

    def read(self, match_id: int) -> tuple[list[int], bytes]:
        offset, length, times = self._index[int(match_id)]
        self._rows.seek(offset)
        chunk = self._rows.read(length)
        if len(chunk) != length:
            raise ValueError(f"state rows file is truncated at match {match_id}")
        return [int(t) for t in times.split()], chunk

    def frame(self, chunks: list[bytes], times: list[int]) -> pd.DataFrame:
        data = b"".join(chunks)
        if data.startswith(ZSTD_MAGIC):  # snapshots --compress: one frame per match
            data = subprocess.run(["zstd", "-dcq"], input=data, stdout=subprocess.PIPE, check=True).stdout
        frame = pd.read_csv(io.BytesIO(self._header + data),
                            low_memory=False, **EXACT_FLOATS)
        if not np.array_equal(frame["snapshot_time"].to_numpy(), times):
            raise ValueError("state rows do not match their index: rebuild them")
        return frame


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the state-row requests for the Rust builder")
    parser.add_argument("--actions", default=str(DEFAULT_ACTIONS))
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    matches = write_requests(read_request_actions(Path(args.actions)), Path(args.output))
    print(f"Wrote requests for {matches} matches to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
