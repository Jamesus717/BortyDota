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
NEEDS_STATS = re.compile(r"build_site|herobuild|public/stats|\"public\" / \"stats\"|test_site_data|site_config")


def pytest_ignore_collect(collection_path, config):
    if STATS_MISSING and collection_path.suffix == ".py" and collection_path.name.startswith("test_"):
        return True if NEEDS_STATS.search(collection_path.read_text(encoding="utf-8")) else None
    return None


def pytest_report_header(config):
    if STATS_MISSING:
        return "web/public/stats missing: tests that need the published stats are skipped"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """A test that tries to reach an API fails instead of spending calls."""
    def refuse(*args, **kwargs):
        raise AssertionError("tests must not use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
