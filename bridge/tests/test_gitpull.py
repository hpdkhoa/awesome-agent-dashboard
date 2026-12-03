"""Restart and Update pull origin/main first (the owner, 2026-12-03: "restart do git fetch and if update then do git
pull"; "Skip pull, restart, show why"; "main only"). Real git repos: a bare origin, a pusher clone, the box clone."""

import subprocess

from agent_bridge.gitpull import pull


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, name, text="x"):
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", name)


def setup(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(origin)], check=True, capture_output=True)
    dev = tmp_path / "dev"
    subprocess.run(["git", "clone", str(origin), str(dev)], check=True, capture_output=True)
    git(dev, "checkout", "-b", "main")
    commit(dev, "a.txt")
    git(dev, "push", "origin", "main")
    box = tmp_path / "box"
    subprocess.run(["git", "clone", str(origin), str(box)], check=True, capture_output=True)
    return dev, box


def test_up_to_date_pulls_nothing(tmp_path):
    _, box = setup(tmp_path)
    r = pull(box)
    assert not r["pulled"] and r["line"] == "up to date with origin/main"


def test_behind_on_clean_main_pulls(tmp_path):
    dev, box = setup(tmp_path)
    commit(dev, "b.txt"); commit(dev, "c.txt")
    git(dev, "push", "origin", "main")
    r = pull(box)
    assert r["pulled"] and r["line"].startswith("pulled 2 commit(s)")
    assert git(box, "rev-parse", "HEAD") == git(dev, "rev-parse", "HEAD")


def test_other_branch_skips(tmp_path):
    dev, box = setup(tmp_path)
    commit(dev, "b.txt"); git(dev, "push", "origin", "main")
    git(box, "checkout", "-b", "beside-steps")
    head = git(box, "rev-parse", "HEAD")
    r = pull(box)
    assert not r["pulled"] and r["line"] == "not pulled: on branch beside-steps, not main"
    assert git(box, "rev-parse", "HEAD") == head


def test_uncommitted_change_skips(tmp_path):
    dev, box = setup(tmp_path)
    commit(dev, "b.txt"); git(dev, "push", "origin", "main")
    (box / "a.txt").write_text("edited")
    head = git(box, "rev-parse", "HEAD")
    r = pull(box)
    assert not r["pulled"] and r["line"] == "not pulled: 1 uncommitted change(s)"
    assert git(box, "rev-parse", "HEAD") == head and (box / "a.txt").read_text() == "edited"


def test_own_commits_skip(tmp_path):
    dev, box = setup(tmp_path)
    commit(dev, "b.txt"); git(dev, "push", "origin", "main")
    commit(box, "mine.txt")
    head = git(box, "rev-parse", "HEAD")
    r = pull(box)
    assert not r["pulled"] and r["line"] == "not pulled: 1 own commit(s) not on origin/main, 1 behind"
    assert git(box, "rev-parse", "HEAD") == head


def test_not_a_repo_and_fetch_failure_never_raise(tmp_path):
    (tmp_path / "plain").mkdir()
    assert pull(tmp_path / "plain")["line"].startswith("not pulled: not a git repo")
    dev, box = setup(tmp_path)
    git(box, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    assert pull(box)["line"].startswith("not pulled: fetch failed")
