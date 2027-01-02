"""Shared test setup. Tests never touch the network or data/: everything is
built in tmp_path or read from the stats files tracked in git."""

from __future__ import annotations

import os
import re
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for folder in ("src", "pipeline", "site"):
    sys.path.insert(0, str(ROOT / folder))
os.environ["DOTAWPA_FIXTURE"] = "1"  # lets build_site build the made-up stats (make_fixture_stats.py)

import web_images  # noqa: E402


def _no_pictures(*args, **kwargs):
    raise OSError("tests do not download pictures")


web_images.urlopen = _no_pictures  # here, not in a fixture: some site builds happen in module-wide fixtures


# The published stats (web/public/stats) are not in the public repo yet (see its README.md).
# Test files that load them skip cleanly when they are missing; copy them in (or run make_fixture_stats.py, as CI does).
STATS_MISSING = not (ROOT / "web" / "public" / "stats" / "site.json").exists()
NEEDS_STATS = re.compile(r"build_site|full_site|herobuild|public/stats|\"public\" / \"stats\"|test_site_data|site_config")


def pytest_ignore_collect(collection_path, config):
    if STATS_MISSING and collection_path.suffix == ".py" and collection_path.name.startswith("test_"):
        return True if NEEDS_STATS.search(collection_path.read_text(encoding="utf-8")) else None
    return None


def pytest_report_header(config):
    if STATS_MISSING:
        return "web/public/stats missing: tests that need the published stats are skipped"


def _refuse(*args, **kwargs):
    raise AssertionError("tests must not use the network")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """A test that tries to reach an API fails instead of spending calls."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)


@pytest.fixture(autouse=True)
def count_word_is_buys(monkeypatch):
    """The stats in the folder decide if pages say "buys" or "games" (herobuild.data.count_word). Tests with
    made-up rows expect "buys" whatever stats are there; test_count_words.py checks both words."""
    data = sys.modules.get("herobuild.data")
    if data:
        monkeypatch.setattr(data, "_count_words", ("buy", "buys"))


@pytest.fixture(scope="session")
def full_site(tmp_path_factory):
    """One full site build (no share images), shared by every test that only reads it.
    A test that changes the output or the build's inputs must build its own."""
    import build_site as bs

    out = tmp_path_factory.mktemp("full-site")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(socket.socket, "connect", _refuse)
        mp.setattr(bs, "OUT", out)
        mp.setattr(bs, "SHARE_IMAGES", False)
        mp.setattr("sys.argv", ["build_site.py"])
        # An earlier test may have filled a cache while it had the data patched out, which drops pages from this build.
        for cached in vars(bs).values():
            getattr(cached, "cache_clear", lambda: None)()
        bs.main()
    return out
