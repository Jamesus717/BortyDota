"""Raw STRATZ responses are stored gzipped and still re-convert."""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import gzip_stratz_raw as gz  # noqa: E402
import stratz_source as ss  # noqa: E402


class NoCalls:
    def match(self, match_id):
        raise AssertionError("should read the cached raw file, not call STRATZ")


def test_write_raw_is_gzip_and_read_raw_reads_both_formats(tmp_path):
    raw = {"id": 1, "players": [{"heroId": 8}]}
    path = ss.write_raw(tmp_path, 1, raw)
    assert path.name == "1.json.gz" and json.loads(gzip.decompress(path.read_bytes())) == raw
    assert ss.read_raw(tmp_path, 1) == raw
    (tmp_path / "2.json").write_text(json.dumps(raw), encoding="utf-8")   # older pulls: plain JSON
    assert ss.read_raw(tmp_path, 2) == raw
    assert ss.read_raw(tmp_path, 3) is None


def test_gzip_file_round_trips_and_removes_the_plain_copy(tmp_path):
    plain = tmp_path / "5.json"
    plain.write_text(json.dumps({"id": 5, "x": "y" * 500}), encoding="utf-8")
    before, after = gz.gzip_file(plain)
    assert not plain.exists() and (tmp_path / "5.json.gz").exists()
    assert after < before
    assert ss.read_raw(tmp_path, 5) == {"id": 5, "x": "y" * 500}


def test_fetch_and_convert_uses_the_gzipped_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(ss, "convert_match", lambda raw: {"match_id": raw["id"], "converted": True})
    ss.write_raw(tmp_path / "raw", 9, {"id": 9})
    match = ss.fetch_and_convert(NoCalls(), 9, tmp_path / "raw", tmp_path / "out")
    assert match == {"match_id": 9, "converted": True}
    assert json.loads((tmp_path / "out" / "9.json").read_text(encoding="utf-8")) == match
