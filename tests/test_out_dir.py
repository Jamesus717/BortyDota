"""The site builder's output guard. tmp_path only: never point it at a real folder."""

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
