import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import publish_new_hero as pnh  # noqa: E402


def test_payload_shape():
    p = pnh.site_payload({"hero_id": 150, "games": 14, "updated": "2026-12-10T18:25:46+00:00", "x": 1})
    assert p == {"hero_id": 150, "games": 14, "updated": "2026-12-10T18:25:46+00:00"}


def test_bad_status_is_rejected():
    with pytest.raises(ValueError):
        pnh.site_payload({"games": 3})


def test_writes_only_when_count_changes(tmp_path):
    out = tmp_path / "stats" / "new_hero.json"
    assert pnh.write_if_changed({"hero_id": 150, "games": 5, "updated": "a"}, out)
    assert not pnh.write_if_changed({"hero_id": 150, "games": 5, "updated": "b"}, out)
    assert pnh.write_if_changed({"hero_id": 150, "games": 6, "updated": "c"}, out)
    assert json.loads(out.read_text())["games"] == 6


def test_missing_status_file_publishes_nothing(tmp_path):
    out = tmp_path / "new_hero.json"
    assert pnh.main(["--status", str(tmp_path / "nope.json"), "--out", str(out)]) == 0
    assert not out.exists()
