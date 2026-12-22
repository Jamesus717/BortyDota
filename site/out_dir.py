"""build_site.py deletes its output folder before building: refuse the folders that must never be deleted."""

import shutil
from pathlib import Path


def clear(out: Path, root: Path) -> None:
    """Delete `out` if it exists, unless it holds `.git` or is the repo `root` or one of its parents."""
    full, repo = out.resolve(), root.resolve()
    if (full / ".git").exists() or full == repo or full in repo.parents:
        raise SystemExit(f"refusing to delete {full}: it is a git checkout or holds this repo (check DOTAWPA_SITE_OUT)")
    if out.exists():
        shutil.rmtree(out)
