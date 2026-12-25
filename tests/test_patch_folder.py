"""The stats folder follows config/patch_window.json: run temp copies of the two readers."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for rel in ("site/herobuild/data.py", "site/tools/make_item_tips.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "patch_window.json").write_text('{"name": "7.99b"}', encoding="utf-8")
    (tmp_path / "site" / "static").mkdir()
    (tmp_path / "dc.json").write_text('{"blink": {"dname": "Blink", "cost": 1}}', encoding="utf-8")
    return tmp_path


def export(repo: Path, patch: str, item: str) -> Path:
    folder = repo / "web" / "public" / "stats" / patch / "all"
    folder.mkdir(parents=True)
    (folder / "meta.json").write_text("{}", encoding="utf-8")
    (folder / "constants.json").write_text(json.dumps({"items": {item: {}}}), encoding="utf-8")
    return folder


def run(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=repo, capture_output=True, text=True)


def stats_dir(repo: Path) -> subprocess.CompletedProcess:
    code = "import sys; sys.path.insert(0, 'site'); from herobuild import data; print(data.stats_dir())"
    return run(repo, "-c", code)


def test_both_read_the_configured_patch(repo: Path):
    export(repo, "742a", "old")
    new = export(repo, "799b", "blink")
    assert stats_dir(repo).stdout.strip() == str(new)
    tips = run(repo, "site/tools/make_item_tips.py", "dc.json")
    assert tips.returncode == 0, tips.stderr
    assert list(json.loads((repo / "site/static/item-tips.json").read_text(encoding="utf-8"))) == ["blink"]


def test_missing_patch_folder_is_an_error_not_old_data(repo: Path):
    export(repo, "742a", "blink")
    for r in (stats_dir(repo), run(repo, "site/tools/make_item_tips.py", "dc.json")):
        assert r.returncode != 0 and "799b" in r.stderr and "patch 7.99b" in r.stderr
    assert not (repo / "site/static/item-tips.json").exists()


def test_no_stats_at_all_is_still_none(repo: Path):
    assert stats_dir(repo).stdout.strip() == "None"
