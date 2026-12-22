"""The site builder's output guard. tmp_path only: never point it at a real folder."""

import subprocess
from pathlib import Path

import pytest

from out_dir import clear


def test_deletes_a_plain_output_folder(tmp_path):
    out = tmp_path / "repo" / "site" / "dist"
    out.mkdir(parents=True)
    (out / "index.html").write_text("x")
    clear(out, tmp_path / "repo")
    assert not out.exists()


@pytest.mark.parametrize("name", ["checkout", "repo", "parent"])
def test_refuses_checkouts_and_parents_of_the_repo(tmp_path, name):
    repo = tmp_path / "parent" / "repo"
    repo.mkdir(parents=True)
    (tmp_path / "checkout").mkdir()
    (tmp_path / "checkout" / ".git").write_text("gitdir: elsewhere\n")  # a worktree's .git is a file
    out = {"checkout": tmp_path / "checkout", "repo": repo, "parent": tmp_path / "parent"}[name]
    with pytest.raises(SystemExit):
        clear(out, repo)
    assert out.exists()


def test_refuses_the_current_folder(tmp_path, monkeypatch):
    here = tmp_path / "here"
    here.mkdir()
    (here / "keep.txt").write_text("x")
    monkeypatch.chdir(here)
    with pytest.raises(SystemExit):
        clear(Path(""), tmp_path / "repo")
    assert (here / "keep.txt").exists()


def test_refuses_a_repo_folder_with_tracked_files(tmp_path):
    repo = tmp_path / "repo"
    (repo / "site" / "dist").mkdir(parents=True)
    (repo / "site" / "build.py").write_text("x")
    (repo / "site" / "dist" / "index.html").write_text("x")
    for args in (["init", "-q"], ["add", "site/build.py"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    with pytest.raises(SystemExit):
        clear(repo / "site", repo)
    assert (repo / "site" / "build.py").exists()
    clear(repo / "site" / "dist", repo)  # untracked build output is fine
    assert not (repo / "site" / "dist").exists()
