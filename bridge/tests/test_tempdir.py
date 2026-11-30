"""TEMP_DIR (the owner, 2026-11-30: "make the rule and code to use K: to store temp files")."""
import os
import subprocess
import sys
import tempfile

import pytest

from agent_bridge import cli, config


@pytest.fixture(autouse=True)
def restored(monkeypatch):
    for n in ("TEMP", "TMP", "TMPDIR", "TEMP_DIR"):  # set first, so monkeypatch puts back what was there
        monkeypatch.setenv(n, os.environ.get(n, ""))
    monkeypatch.delenv("TEMP_DIR")
    old = tempfile.tempdir
    yield
    tempfile.tempdir = old


def repo_with(tmp_path, line):
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / ".env").write_text(line + "\n", encoding="utf-8")
    return tmp_path / "repo"


def test_this_process_and_the_ones_it_starts_use_it(tmp_path):
    want = str(tmp_path / "new" / "temp")  # made when missing
    assert config.use_temp_dir(repo_with(tmp_path, f"TEMP_DIR={want}")) == ""
    assert tempfile.gettempdir() == want
    out = subprocess.run([sys.executable, "-c", "import tempfile; print(tempfile.gettempdir())"], capture_output=True, text=True)
    assert out.stdout.strip() == want


def test_not_set_changes_nothing(tmp_path):
    before = tempfile.gettempdir()
    assert config.use_temp_dir(repo_with(tmp_path, "OTHER=1")) == "" and tempfile.gettempdir() == before


@pytest.mark.parametrize("bad", ["file", "relative"])
def test_a_folder_that_cannot_be_used_is_named_and_the_start_goes_on(tmp_path, bad):
    (tmp_path / "file").write_text("x")
    before = tempfile.gettempdir()
    said = config.use_temp_dir(repo_with(tmp_path, f"TEMP_DIR={tmp_path / 'file' if bad == 'file' else 'some/temp'}"))
    assert "can't be used" in said and tempfile.gettempdir() == before


def test_a_worktree_reads_the_main_checkouts_env(tmp_path):
    want = str(tmp_path / "temp")
    main = repo_with(tmp_path, f"TEMP_DIR={want}")
    (main / ".git" / "worktrees" / "b").mkdir(parents=True)
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / ".git").write_text(f"gitdir: {main.as_posix()}/.git/worktrees/b\n", encoding="utf-8")
    assert config.use_temp_dir(tree) == "" and tempfile.gettempdir() == want


def test_the_bridges_start_uses_it(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "move_old_data", lambda: [])
    monkeypatch.setenv("TEMP_DIR", str(tmp_path / "t"))
    with pytest.raises(SystemExit):
        cli.main(["watch", "--help"])
    assert tempfile.gettempdir() == str(tmp_path / "t")
