import sys

import pandas as pd

from score_wpa import load_actions
from state_rows import main, write_requests


def test_requests_match_full_table_read(tmp_path, monkeypatch):
    columns = ["action_id", "match_id", "match_duration", "candidate_status", "source_path",
               "split", "team", "item", "purchase_time", "start_state_time", "end_state_time"]
    buys = [  # match_id, duration, status, purchase, start, end
        (20, 2000, "accepted", 500, 480, 560),
        (20, 2000, "excluded", 700, 660, 720),
        (3, 900, "accepted", 400, 360, 420),
        (20, 2000, "accepted", 1500, 1440, 1560),
        (3, 900, "excluded", 800, None, None),
        (7, 1800, "excluded", 100, 60, 120),  # no accepted buy: no line
    ]
    actions = tmp_path / "actions.csv"
    pd.DataFrame([[f"a{i}", m, d, s, "x.json", "train", "dire", "blink", p, start, end]
                  for i, (m, d, s, p, start, end) in enumerate(buys)],
                 columns=columns).to_csv(actions, index=False)

    full = load_actions(actions)
    write_requests(full[full["candidate_status"] == "accepted"], tmp_path / "old.txt")
    monkeypatch.setattr(sys, "argv", ["state_rows.py", "--actions", str(actions),
                                      "--output", str(tmp_path / "new.txt")])
    assert main() == 0

    new = (tmp_path / "new.txt").read_bytes()
    assert new == (tmp_path / "old.txt").read_bytes()
    assert [line.split()[0] for line in new.decode().splitlines()] == ["3", "20"]
