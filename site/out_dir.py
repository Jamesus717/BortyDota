"""build_site.py deletes its output folder before building: refuse the folders that must never be deleted."""

import shutil
import subprocess
from pathlib import Path


def _holds_tracked_files(folder: Path, repo: Path) -> bool:
    """True if git tracks anything in `folder` (a subfolder of `repo`), e.g. site/ or web/public/."""
    listed = subprocess.run(["git", "-C", str(repo), "ls-files", "--", str(folder)], capture_output=True, text=True)
    return bool(listed.stdout.strip())


def clear(out: Path, root: Path) -> None:
    """Delete `out` if it exists, unless it is a checkout, holds the repo `root` or the current folder,
    or is a part of the repo with tracked files in it."""
    full, repo, cwd = out.resolve(), root.resolve(), Path.cwd()
    if ((full / ".git").exists() or full in (repo, *repo.parents, cwd, *cwd.parents)
            or (repo in full.parents and _holds_tracked_files(full, repo))):
        raise SystemExit(f"refusing to delete {full}: it is a git checkout, holds this repo or the current folder, "
                         "or has tracked files in it (check DOTAWPA_SITE_OUT)")
    if out.exists():
        shutil.rmtree(out)
